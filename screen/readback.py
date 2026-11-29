from dataclasses import dataclass

from screen.display import DisplayStore
from screen.journal import ActualBoundary, JournalStore


@dataclass(frozen=True)
class DisplaySnapshot:
    active: tuple[tuple[str, str], ...]
    events: tuple[ActualBoundary, ...]

    def as_dict(self):
        return {
            'active': [{'cue_id': cue_id, 'text': text} for cue_id, text in self.active],
            'events': [event.as_dict() for event in self.events],
        }


def read_display(db, session_id):
    return DisplaySnapshot(DisplayStore(db).active_cues(session_id), JournalStore(db).entries(session_id))
