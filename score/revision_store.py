from score.cues import Cue


class RevisionStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS revisions (
                revision_id INTEGER PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS revision_cues (
                revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
                position INTEGER NOT NULL,
                cue_id TEXT NOT NULL,
                text TEXT NOT NULL,
                start TEXT NOT NULL,
                end TEXT NOT NULL,
                PRIMARY KEY (revision_id, position),
                UNIQUE (revision_id, cue_id)
            );
        ''')

    def insert(self, cues):
        revision = self.db.execute('INSERT INTO revisions DEFAULT VALUES').lastrowid
        self.db.executemany('''
            INSERT INTO revision_cues (revision_id, position, cue_id, text, start, end)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', ((revision, position, cue.cue_id, cue.text, str(cue.start), str(cue.end))
              for position, cue in enumerate(cues)))
        return revision

    def get(self, revision_id):
        found = self.db.execute('SELECT 1 FROM revisions WHERE revision_id = ?', (revision_id,))
        if found.fetchone() is None:
            return None
        rows = self.db.execute('''
            SELECT cue_id, text, start, end FROM revision_cues
            WHERE revision_id = ? ORDER BY position
        ''', (revision_id,))
        return tuple(Cue(cue_id, text, int(start), int(end)) for cue_id, text, start, end in rows)
