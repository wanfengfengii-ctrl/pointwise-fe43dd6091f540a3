from screen.journal import ActualBoundary


class DisplayStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS active_cues (
                session_id TEXT NOT NULL REFERENCES runs(session_id),
                cue_id TEXT NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (session_id, cue_id)
            )
        ''')

    def apply_boundary(self, session_id, event: ActualBoundary):
        if event.kind == 'start':
            self.db.execute('INSERT INTO active_cues VALUES (?, ?, ?)',
                            (session_id, event.cue_id, event.text))
            return
        cursor = self.db.execute('DELETE FROM active_cues WHERE session_id = ? AND cue_id = ?',
                                 (session_id, event.cue_id))
        if cursor.rowcount != 1:
            raise RuntimeError(f'ending a cue that is not active: {event.cue_id}')

    def active_cues(self, session_id):
        return tuple(self.db.execute('''
            SELECT cue_id, text FROM active_cues WHERE session_id = ? ORDER BY cue_id
        ''', (session_id,)))
