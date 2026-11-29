from dataclasses import dataclass

from rehearsal_http import BusinessError, transaction
from screen.readback import read_display
from screen.journal import ActualBoundary
from transport.clock import RateCut
from transport.read_speed import ReadSpeedPlanStore
from transport.run_store import RunStore


@dataclass(frozen=True)
class CompletionSnapshot:
    session_id: str
    revision_id: int
    complete: bool
    events: tuple[ActualBoundary, ...]
    cuts: tuple[RateCut, ...]

    def as_dict(self):
        return {
            'session_id': self.session_id, 'revision_id': self.revision_id, 'complete': self.complete,
            'events': [event.as_dict() for event in self.events],
            'cuts': [cut.as_dict() for cut in self.cuts],
        }


def read_completion(db, session_id):
    with transaction(db):
        store = RunStore(db)
        run = store.load(session_id)
        if run is None:
            raise BusinessError(404, 'unknown_session')
        screen = read_display(db, session_id)
        return CompletionSnapshot(session_id, run.revision_id,
                                  not screen.active and not store.has_pending(run)
                                  and ReadSpeedPlanStore(db).pending(session_id) is None,
                                  screen.events, store.read_cuts(session_id))
