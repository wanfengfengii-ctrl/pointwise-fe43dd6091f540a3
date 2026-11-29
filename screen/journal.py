from dataclasses import dataclass
from fractions import Fraction

from transport.clock import decode_tick, encode_tick


@dataclass(frozen=True)
class ActualBoundary:
    sequence: int
    cue_id: str
    text: str
    kind: str
    beat: int
    walk: Fraction

    def as_dict(self):
        return {
            'sequence': self.sequence, 'cue_id': self.cue_id, 'text': self.text,
            'kind': self.kind, 'beat': self.beat, 'walk': encode_tick(self.walk),
        }


class JournalStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS actual_boundaries (
                session_id TEXT NOT NULL REFERENCES runs(session_id),
                sequence INTEGER NOT NULL,
                cue_id TEXT NOT NULL,
                text TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('start', 'end')),
                beat TEXT NOT NULL,
                walk TEXT NOT NULL,
                PRIMARY KEY (session_id, sequence),
                UNIQUE (session_id, cue_id, kind)
            )
        ''')

    def append(self, session_id, edge):
        sequence, = self.db.execute('''
            SELECT COALESCE(MAX(sequence), 0) + 1 FROM actual_boundaries WHERE session_id = ?
        ''', (session_id,)).fetchone()
        self.db.execute('''
            INSERT INTO actual_boundaries (session_id, sequence, cue_id, text, kind, beat, walk)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (session_id, sequence, edge.cue_id, edge.text, edge.kind, str(edge.beat), str(edge.walk)))
        return ActualBoundary(sequence, edge.cue_id, edge.text, edge.kind, edge.beat, edge.walk)

    def entries(self, session_id):
        rows = self.db.execute('''
            SELECT sequence, cue_id, text, kind, beat, walk
            FROM actual_boundaries WHERE session_id = ? ORDER BY sequence
        ''', (session_id,))
        return tuple(ActualBoundary(sequence, cue_id, text, kind, int(beat), decode_tick(walk))
                     for sequence, cue_id, text, kind, beat, walk in rows)
