"""Execution-side guard commitments for the 保读提速 (/read-speed) feature.

A accepted order is persisted here, at the playback service, so that advances
honour it even while the desk is disconnected or either process restarts.

Fixed priority rule published to the team: when both modes are feasible, the
deferred cut (延后切速) is chosen; the immediate cut with display extension is
only used when deferring cannot guarantee the reading time.
"""
from dataclasses import dataclass, replace
from fractions import Fraction

from rehearsal_http import BusinessError, transaction
from screen.display import DisplayStore
from screen.journal import JournalStore
from transport.clock import ClockState, RateCut, decode_tick, encode_tick, media_at
from transport.run_store import RunStore


@dataclass(frozen=True)
class ReadSpeedPlan:
    session_id: str
    request_id: str
    mode: str
    cut_walk: Fraction
    end_walk: Fraction
    fired: bool

    def receipt(self):
        return {
            'mode': self.mode,
            'cut_walk': encode_tick(self.cut_walk),
            'end_walk': encode_tick(self.end_walk),
        }


class ReadSpeedPlanStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS read_speed_plans (
                session_id TEXT NOT NULL REFERENCES runs(session_id),
                request_id TEXT NOT NULL,
                mode TEXT NOT NULL CHECK (mode IN ('deferred', 'immediate')),
                cut_walk TEXT NOT NULL,
                end_walk TEXT NOT NULL,
                fired INTEGER NOT NULL CHECK (fired IN (0, 1)),
                PRIMARY KEY (session_id, request_id)
            )
        ''')

    def insert(self, plan):
        self.db.execute('''
            INSERT INTO read_speed_plans (session_id, request_id, mode, cut_walk, end_walk, fired)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (plan.session_id, plan.request_id, plan.mode, str(plan.cut_walk),
              str(plan.end_walk), 1 if plan.fired else 0))

    def get(self, session_id, request_id):
        row = self.db.execute('''
            SELECT mode, cut_walk, end_walk, fired FROM read_speed_plans
            WHERE session_id = ? AND request_id = ?
        ''', (session_id, request_id)).fetchone()
        if row is None:
            return None
        mode, cut_walk, end_walk, fired = row
        return ReadSpeedPlan(session_id, request_id, mode, decode_tick(cut_walk),
                             decode_tick(end_walk), bool(fired))

    def for_session(self, session_id):
        rows = self.db.execute('''
            SELECT request_id, mode, cut_walk, end_walk, fired FROM read_speed_plans
            WHERE session_id = ? ORDER BY rowid
        ''', (session_id,))
        return tuple(ReadSpeedPlan(session_id, request_id, mode, decode_tick(cut_walk),
                                   decode_tick(end_walk), bool(fired))
                     for request_id, mode, cut_walk, end_walk, fired in rows)

    def pending(self, session_id):
        rows = self.db.execute('''
            SELECT request_id, mode, cut_walk, end_walk FROM read_speed_plans
            WHERE session_id = ? AND fired = 0 ORDER BY rowid
        ''', (session_id,))
        result = None
        for request_id, mode, cut_walk, end_walk in rows:
            result = ReadSpeedPlan(session_id, request_id, mode, decode_tick(cut_walk),
                                   decode_tick(end_walk), False)
        return result

    def mark_fired(self, session_id, request_id):
        self.db.execute('''
            UPDATE read_speed_plans SET fired = 1 WHERE session_id = ? AND request_id = ?
        ''', (session_id, request_id))


def _positive_sequence(value):
    if type(value) is not int or value <= 0:
        raise ValueError('start_sequence must be a positive integer')
    return value


def _duration(value):
    result = decode_tick(value)
    if result <= 0:
        raise ValueError('min_duration must be greater than zero')
    return result


def _deadline(value):
    result = decode_tick(value)
    if result < 0:
        raise ValueError('latest_walk must be non-negative')
    return result


def _has_overlapping_intervals(cues):
    ordered = sorted(cues, key=lambda cue: (cue.start, cue.end))
    latest_end = None
    for cue in ordered:
        if latest_end is not None and cue.start < latest_end:
            return True
        latest_end = cue.end if latest_end is None else max(latest_end, cue.end)
    return False


def _successor(cues, protected):
    ordered = sorted(cues, key=lambda cue: cue.start)
    for index, cue in enumerate(ordered):
        if cue.cue_id == protected.cue_id and index + 1 < len(ordered):
            return ordered[index + 1]
    return None


def _fire_cut(db, run, request_id, cut_walk):
    """Re-anchor to rate 2 at cut_walk and reschedule every pending boundary."""
    store = RunStore(db)
    media = media_at(run.clock, cut_walk)
    clock = ClockState(cut_walk, cut_walk, media, 2)
    remaining = tuple(edge.at_clock(clock) for edge in store.pending(run))
    cut = RateCut(request_id, cut_walk, media, 2)
    store.replace_plan(run.session_id, remaining)
    store.save_progress(run.session_id, clock, 0)
    store.append_cut(run.session_id, cut)
    return replace(run, clock=clock, next_boundary=0)


def fire_due_commitments(db, run, through):
    """Apply scheduled deferred cuts whose committed walk has been reached."""
    plans = ReadSpeedPlanStore(db)
    scheduled = plans.pending(run.session_id)
    while scheduled is not None and scheduled.cut_walk <= through:
        run = _fire_cut(db, run, scheduled.request_id, scheduled.cut_walk)
        plans.mark_fired(run.session_id, scheduled.request_id)
        scheduled = plans.pending(run.session_id)
    return run


def decide_read_speed(db, session_id, request_id, start_sequence, min_duration, latest_walk):
    sequence = _positive_sequence(start_sequence)
    duration = _duration(min_duration)
    deadline = _deadline(latest_walk)
    with transaction(db, write=True):
        store = RunStore(db)
        run = store.load(session_id)
        if run is None:
            raise BusinessError(404, 'unknown_session')
        plans = ReadSpeedPlanStore(db)
        existing = plans.get(session_id, request_id)
        if existing is not None:
            return existing.receipt()
        # 每场至多办成一单；拒绝不落本库，不消耗成功机会。
        if plans.for_session(session_id):
            raise BusinessError(409, 'session_not_eligible')
        if run.initial_rate != 1 or store.read_cuts(session_id):
            raise BusinessError(409, 'session_not_eligible')
        if _has_overlapping_intervals(run.cues):
            raise BusinessError(409, 'overlapping_score')

        events = JournalStore(db).entries(session_id)
        target = next((event for event in events
                       if event.sequence == sequence and event.kind == 'start'), None)
        if target is None:
            raise BusinessError(409, 'unknown_sequence')
        active = {cue_id for cue_id, _text in DisplayStore(db).active_cues(session_id)}
        if target.cue_id not in active:
            raise BusinessError(409, 'cue_not_active')

        cue = next(item for item in run.cues if item.cue_id == target.cue_id)
        now = run.clock.walk
        if deadline < now:
            raise BusinessError(409, 'read_speed_infeasible')
        reading_floor = target.walk + duration

        # Deferred: keep the rate-1 clock until the deadline cut, then let the
        # original score boundaries follow the new rate-2 media clock.
        deferred_media = media_at(run.clock, deadline)
        deferred_end = deadline + (cue.end - deferred_media) / 2
        deferred_ok = deferred_end >= reading_floor

        # Immediate: cut now, extend the extinguish boundary only if needed,
        # never past the successor's actual lighting.
        immediate_media = media_at(run.clock, now)
        natural_end = now + (cue.end - immediate_media) / 2
        immediate_end = max(natural_end, reading_floor)
        successor = _successor(run.cues, cue)
        immediate_ok = True
        if successor is not None:
            next_lighting = now + (successor.start - immediate_media) / 2
            if immediate_end > next_lighting:
                immediate_ok = False

        if deferred_ok:
            mode, cut_walk, end_walk = 'deferred', deadline, deferred_end
        elif immediate_ok:
            mode, cut_walk, end_walk = 'immediate', now, immediate_end
        else:
            raise BusinessError(409, 'read_speed_infeasible')

        if mode == 'immediate' or cut_walk == now:
            run = _fire_cut(db, run, request_id, cut_walk)
            fired = True
            if mode == 'immediate' and immediate_end != natural_end:
                store.update_boundary_walk(session_id, cue.cue_id, 'end', immediate_end)
        else:
            fired = False
        plans.insert(ReadSpeedPlan(session_id, request_id, mode, cut_walk, end_walk, fired))
        return {'mode': mode, 'cut_walk': encode_tick(cut_walk),
                'end_walk': encode_tick(end_walk)}
