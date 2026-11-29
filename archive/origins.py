from dataclasses import dataclass


@dataclass(frozen=True)
class BookOrigin:
    book_id: int
    session_id: str
    revision_id: int

    def as_dict(self):
        return {'book_id': self.book_id, 'session_id': self.session_id, 'revision_id': self.revision_id}


class OriginStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS book_origins (
                book_id INTEGER PRIMARY KEY REFERENCES editions(book_id),
                session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
                revision_id INTEGER NOT NULL REFERENCES revisions(revision_id)
            )
        ''')

    def bind(self, origin):
        self.db.execute('INSERT INTO book_origins VALUES (?, ?, ?)',
                        (origin.book_id, origin.session_id, origin.revision_id))

    def for_session(self, session_id):
        row = self.db.execute('''
            SELECT book_id, session_id, revision_id FROM book_origins WHERE session_id = ?
        ''', (session_id,)).fetchone()
        return None if row is None else BookOrigin(*row)

    def for_book(self, book_id):
        row = self.db.execute('''
            SELECT book_id, session_id, revision_id FROM book_origins WHERE book_id = ?
        ''', (book_id,)).fetchone()
        return None if row is None else BookOrigin(*row)
