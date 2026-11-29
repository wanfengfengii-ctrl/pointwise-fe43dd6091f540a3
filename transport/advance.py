from dataclasses import replace
from fractions import Fraction

from rehearsal_http import BusinessError, transaction
from screen.display import DisplayStore
from screen.journal import JournalStore
from screen.session_view import get_session_view
from transport.boundaries import build_plan, due_boundaries
from transport.clock import ClockState, encode_tick, media_at, validate_rate
from transport.read_speed import fire_due_commitments
from transport.run_store import RunStore


def _commit_boundaries(db, store, run, through):
    display, journal = DisplayStore(db), JournalStore(db)
    due = due_boundaries(store.pending(run), through)
    events = []
    for edge in due:
        event = journal.append(run.session_id, edge)
        display.apply_boundary(run.session_id, event)
        events.append(event)
    clock = replace(run.clock, walk=through)
    store.save_progress(run.session_id, clock, run.next_boundary + len(due))
    return clock, events


def mount_run(db, session_id, revision_id, cues, initial_rate):
    rate = validate_rate(initial_rate)
    zero = Fraction(0)
    with transaction(db, write=True):
        store = RunStore(db)
        run = store.load(session_id)
        if run is None:
            clock = ClockState(zero, zero, zero, rate)
            run = store.mount(session_id, revision_id, cues, clock, build_plan(cues, clock))
            _commit_boundaries(db, store, run, zero)
        elif (run.revision_id, run.initial_rate, run.cues) != (revision_id, rate, cues):
            raise BusinessError(409, 'session_conflict')
        return get_session_view(db, session_id)


def advance_run(db, session_id, through):
    with transaction(db, write=True):
        store = RunStore(db)
        run = store.load(session_id)
        if run is None:
            raise BusinessError(404, 'unknown_session')
        if through < run.clock.walk:
            raise BusinessError(409, 'walk_reversal')
        if through == run.clock.walk:
            clock, events = run.clock, []
        else:
            run = fire_due_commitments(db, run, through)
            clock, events = _commit_boundaries(db, store, run, through)
        return {
            'session_id': session_id, 'walk': encode_tick(clock.walk),
            'media': encode_tick(media_at(clock, clock.walk)), 'rate': clock.rate,
            'events': [event.as_dict() for event in events],
        }
