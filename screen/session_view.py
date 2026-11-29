from rehearsal_http import BusinessError
from screen.readback import read_display
from transport.clock import encode_tick, media_at
from transport.run_store import RunStore


def get_session_view(db, session_id):
    """Read the screen and clock inside the caller's SQLite transaction."""
    store = RunStore(db)
    run = store.load(session_id)
    if run is None:
        raise BusinessError(404, 'unknown_session')
    clock = run.clock
    return {
        'session_id': session_id, 'revision_id': run.revision_id,
        'walk': encode_tick(clock.walk), 'media': encode_tick(media_at(clock, clock.walk)),
        'rate': clock.rate,
        **read_display(db, session_id).as_dict(),
        'cuts': [cut.as_dict() for cut in store.read_cuts(session_id)],
    }
