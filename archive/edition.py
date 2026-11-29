import json
from dataclasses import dataclass


@dataclass(frozen=True)
class BookEdition:
    book_id: int
    events: tuple[dict, ...]
    cuts: tuple[dict, ...]

    def as_dict(self):
        return {'events': list(self.events), 'cuts': list(self.cuts)}


class EditionStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS editions (
                book_id INTEGER PRIMARY KEY,
                events TEXT NOT NULL,
                cuts TEXT NOT NULL
            )
        ''')

    def insert(self, events, cuts):
        cursor = self.db.execute('INSERT INTO editions (events, cuts) VALUES (?, ?)',
                                 (json.dumps(events), json.dumps(cuts)))
        return BookEdition(cursor.lastrowid, tuple(events), tuple(cuts))

    def get(self, book_id):
        row = self.db.execute('SELECT events, cuts FROM editions WHERE book_id = ?', (book_id,)).fetchone()
        if row is None:
            return None
        return BookEdition(book_id, tuple(json.loads(row[0])), tuple(json.loads(row[1])))
