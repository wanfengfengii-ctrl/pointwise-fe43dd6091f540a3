from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    session_id: str
    revision_id: int
    initial_rate: int

    def as_dict(self):
        return {'session_id': self.session_id, 'revision_id': self.revision_id,
                'initial_rate': self.initial_rate}


class SessionStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
                initial_rate INTEGER NOT NULL CHECK (initial_rate IN (1, 2))
            )
        ''')

    def record(self, session):
        self.db.execute('''
            INSERT INTO sessions (session_id, revision_id, initial_rate) VALUES (?, ?, ?)
        ''', (session.session_id, session.revision_id, session.initial_rate))

    def get(self, session_id):
        row = self.db.execute('''
            SELECT session_id, revision_id, initial_rate FROM sessions WHERE session_id = ?
        ''', (session_id,)).fetchone()
        return None if row is None else Session(*row)
