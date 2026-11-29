"""Desk-side 保读提速 orders: registration, idempotent retries and readback."""
import json
from dataclasses import dataclass

from desk.sessions import SessionStore
from rehearsal_http import BusinessError, transaction
from transport.clock import decode_tick


@dataclass(frozen=True)
class ReadSpeedOrder:
    session_id: str
    request_id: str
    start_sequence: int
    min_duration: str
    latest_walk: str
    status: str
    receipt: dict | None
    error_code: str | None

    def as_dict(self):
        body = {
            'session_id': self.session_id,
            'request_id': self.request_id,
            'status': self.status,
            'receipt': self.receipt,
        }
        if self.error_code is not None:
            body['error'] = {'code': self.error_code}
        return body


class ReadSpeedOrderStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS read_speed_orders (
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                request_id TEXT NOT NULL,
                start_sequence INTEGER NOT NULL,
                min_duration TEXT NOT NULL,
                latest_walk TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'rejected')),
                receipt TEXT,
                error_code TEXT,
                PRIMARY KEY (session_id, request_id)
            )
        ''')

    def get(self, session_id, request_id):
        row = self.db.execute('''
            SELECT start_sequence, min_duration, latest_walk, status, receipt, error_code
            FROM read_speed_orders WHERE session_id = ? AND request_id = ?
        ''', (session_id, request_id)).fetchone()
        if row is None:
            return None
        sequence, min_duration, latest_walk, status, receipt, error_code = row
        return ReadSpeedOrder(session_id, request_id, sequence, min_duration, latest_walk,
                              status, None if receipt is None else json.loads(receipt), error_code)

    def for_session(self, session_id):
        rows = self.db.execute('''
            SELECT request_id, start_sequence, min_duration, latest_walk, status, receipt, error_code
            FROM read_speed_orders WHERE session_id = ? ORDER BY rowid
        ''', (session_id,))
        return tuple(ReadSpeedOrder(session_id, request_id, sequence, min_duration, latest_walk,
                                    status, None if receipt is None else json.loads(receipt),
                                    error_code)
                     for request_id, sequence, min_duration, latest_walk, status, receipt,
                     error_code in rows)

    def insert(self, order):
        self.db.execute('''
            INSERT INTO read_speed_orders
                (session_id, request_id, start_sequence, min_duration, latest_walk,
                 status, receipt, error_code)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (order.session_id, order.request_id, order.start_sequence, order.min_duration,
              order.latest_walk, order.status,
              None if order.receipt is None else json.dumps(order.receipt), order.error_code))

    def settle(self, session_id, request_id, receipt):
        self.db.execute('''
            UPDATE read_speed_orders SET status = 'accepted', receipt = ?, error_code = NULL
            WHERE session_id = ? AND request_id = ?
        ''', (json.dumps(receipt), session_id, request_id))

    def reject(self, session_id, request_id, code):
        self.db.execute('''
            UPDATE read_speed_orders SET status = 'rejected', error_code = ?
            WHERE session_id = ? AND request_id = ?
        ''', (code, session_id, request_id))


def validate_read_speed_input(body):
    sequence = body.get('start_sequence')
    if type(sequence) is not int or sequence <= 0:
        raise ValueError('start_sequence must be a positive integer')
    min_duration = decode_tick(body.get('min_duration'))
    if min_duration <= 0:
        raise ValueError('min_duration must be greater than zero')
    latest_walk = decode_tick(body.get('latest_walk'))
    if latest_walk < 0:
        raise ValueError('latest_walk must be non-negative')
    return sequence, str(min_duration), str(latest_walk)


def submit_read_speed(db, link, session_id, request_id, body):
    sequence, min_duration, latest_walk = validate_read_speed_input(body)
    store = ReadSpeedOrderStore(db)
    with transaction(db, write=True):
        if SessionStore(db).get(session_id) is None:
            raise BusinessError(404, 'unknown_session')
        previous = store.get(session_id, request_id)
        if previous is not None:
            if (previous.start_sequence, previous.min_duration, previous.latest_walk) != (
                    sequence, min_duration, latest_walk):
                raise BusinessError(409, 'request_conflict')
            if previous.status == 'pending':
                pass
            else:
                return previous
        else:
            store.insert(ReadSpeedOrder(session_id, request_id, sequence, min_duration,
                                        latest_walk, 'pending', None, None))

    try:
        receipt = link.submit_read_speed(session_id, request_id, sequence,
                                         min_duration, latest_walk)
    except BusinessError as error:
        if error.status != 409:
            raise
        with transaction(db, write=True):
            current = store.get(session_id, request_id)
            if current is not None and current.status == 'pending':
                store.reject(session_id, request_id, error.code)
        return store.get(session_id, request_id)

    if receipt is None:
        return store.get(session_id, request_id)
    with transaction(db, write=True):
        current = store.get(session_id, request_id)
        if current is not None and current.status == 'accepted':
            return current
        store.settle(session_id, request_id, receipt)
        return store.get(session_id, request_id)
