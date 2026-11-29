import json
from dataclasses import dataclass

from score.cues import Cue
from transport.boundaries import PlannedBoundary
from transport.clock import ClockState, RateCut, decode_tick


@dataclass(frozen=True)
class Run:
    session_id: str
    revision_id: int
    initial_rate: int
    cues: tuple[Cue, ...]
    clock: ClockState
    next_boundary: int


class RunStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS runs (
                session_id TEXT PRIMARY KEY,
                revision_id TEXT NOT NULL,
                initial_rate INTEGER NOT NULL CHECK (initial_rate IN (1, 2)),
                cues TEXT NOT NULL,
                walk TEXT NOT NULL,
                anchor_walk TEXT NOT NULL,
                anchor_media TEXT NOT NULL,
                rate INTEGER NOT NULL CHECK (rate IN (1, 2)),
                next_boundary INTEGER NOT NULL CHECK (next_boundary >= 0)
            );
            CREATE TABLE IF NOT EXISTS run_plan (
                session_id TEXT NOT NULL REFERENCES runs(session_id),
                position INTEGER NOT NULL,
                cue_id TEXT NOT NULL,
                text TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('start', 'end')),
                beat TEXT NOT NULL,
                walk TEXT NOT NULL,
                PRIMARY KEY (session_id, position)
            );
            CREATE TABLE IF NOT EXISTS run_cuts (
                sequence INTEGER PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES runs(session_id),
                request_id TEXT NOT NULL,
                walk TEXT NOT NULL,
                media TEXT NOT NULL,
                rate INTEGER NOT NULL CHECK (rate IN (1, 2)),
                UNIQUE (session_id, request_id)
            );
        ''')

    def mount(self, session_id, revision_id, cues, clock, plan):
        self.db.execute('''
            INSERT INTO runs (session_id, revision_id, initial_rate, cues,
                              walk, anchor_walk, anchor_media, rate, next_boundary)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        ''', (session_id, str(revision_id), clock.rate, json.dumps([cue.as_dict() for cue in cues]),
              str(clock.walk), str(clock.anchor_walk), str(clock.anchor_media), clock.rate))
        self.replace_plan(session_id, plan)
        return Run(session_id, revision_id, clock.rate, cues, clock, 0)

    def load(self, session_id):
        row = self.db.execute('''
            SELECT revision_id, initial_rate, cues, walk, anchor_walk, anchor_media, rate, next_boundary
            FROM runs WHERE session_id = ?
        ''', (session_id,)).fetchone()
        if row is None:
            return None
        revision_id, initial_rate, cues, walk, anchor_walk, anchor_media, rate, position = row
        clock = ClockState(decode_tick(walk), decode_tick(anchor_walk), decode_tick(anchor_media), rate)
        return Run(session_id, int(revision_id), initial_rate,
                   tuple(Cue(**cue) for cue in json.loads(cues)), clock, position)

    def save_progress(self, session_id, clock, next_boundary):
        self.db.execute('''
            UPDATE runs SET walk = ?, anchor_walk = ?, anchor_media = ?, rate = ?, next_boundary = ?
            WHERE session_id = ?
        ''', (str(clock.walk), str(clock.anchor_walk), str(clock.anchor_media), clock.rate,
              next_boundary, session_id))

    def replace_plan(self, session_id, plan):
        self.db.execute('DELETE FROM run_plan WHERE session_id = ?', (session_id,))
        self.db.executemany('''
            INSERT INTO run_plan (session_id, position, cue_id, text, kind, beat, walk)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', ((session_id, position, edge.cue_id, edge.text, edge.kind, str(edge.beat), str(edge.walk))
              for position, edge in enumerate(plan)))

    def pending(self, run):
        rows = self.db.execute('''
            SELECT cue_id, text, kind, beat, walk FROM run_plan
            WHERE session_id = ? AND position >= ? ORDER BY position
        ''', (run.session_id, run.next_boundary))
        return (PlannedBoundary(cue_id, text, kind, int(beat), decode_tick(walk))
                for cue_id, text, kind, beat, walk in rows)

    def has_pending(self, run):
        row = self.db.execute('''
            SELECT 1 FROM run_plan WHERE session_id = ? AND position >= ? LIMIT 1
        ''', (run.session_id, run.next_boundary)).fetchone()
        return row is not None

    def update_boundary_walk(self, session_id, cue_id, kind, walk):
        cursor = self.db.execute('''
            UPDATE run_plan SET walk = ?
            WHERE session_id = ? AND cue_id = ? AND kind = ? AND position >=
                  (SELECT next_boundary FROM runs WHERE session_id = ?)
        ''', (str(walk), session_id, cue_id, kind, session_id))
        if cursor.rowcount != 1:
            raise RuntimeError(f'pending boundary not found: {cue_id} {kind}')

    def append_cut(self, session_id, cut):
        self.db.execute('''
            INSERT INTO run_cuts (session_id, request_id, walk, media, rate) VALUES (?, ?, ?, ?, ?)
        ''', (session_id, cut.request_id, str(cut.walk), str(cut.media), cut.rate))

    def read_cuts(self, session_id):
        rows = self.db.execute('''
            SELECT request_id, walk, media, rate FROM run_cuts WHERE session_id = ? ORDER BY sequence
        ''', (session_id,))
        return tuple(self._cut(row) for row in rows)

    def find_cut(self, session_id, request_id):
        row = self.db.execute('''
            SELECT request_id, walk, media, rate FROM run_cuts WHERE session_id = ? AND request_id = ?
        ''', (session_id, request_id)).fetchone()
        return None if row is None else self._cut(row)

    @staticmethod
    def _cut(row):
        request_id, walk, media, rate = row
        return RateCut(request_id, decode_tick(walk), decode_tick(media), rate)
