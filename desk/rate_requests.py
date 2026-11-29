import json
from dataclasses import dataclass

from desk.sessions import SessionStore
from rehearsal_http import BusinessError, transaction
from transport.clock import RateCut, validate_rate


@dataclass(frozen=True)
class RateRequest:
    session_id: str
    request_id: str
    rate: int
    receipt: RateCut | None

    def as_dict(self):
        return {
            'session_id': self.session_id, 'request_id': self.request_id, 'rate': self.rate,
            'status': 'pending' if self.receipt is None else 'settled',
            'receipt': None if self.receipt is None else self.receipt.as_dict(),
        }


class RateRequestStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS rate_requests (
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                request_id TEXT NOT NULL,
                rate INTEGER NOT NULL CHECK (rate IN (1, 2)),
                receipt TEXT,
                PRIMARY KEY (session_id, request_id)
            )
        ''')

    def register(self, session_id, request_id, rate):
        previous = self.get(session_id, request_id)
        if previous is not None:
            if previous.rate != rate:
                raise BusinessError(409, 'request_conflict')
            return previous
        self.db.execute('''
            INSERT INTO rate_requests (session_id, request_id, rate) VALUES (?, ?, ?)
        ''', (session_id, request_id, rate))
        return RateRequest(session_id, request_id, rate, None)

    def get(self, session_id, request_id):
        row = self.db.execute('''
            SELECT rate, receipt FROM rate_requests WHERE session_id = ? AND request_id = ?
        ''', (session_id, request_id)).fetchone()
        if row is None:
            return None
        rate, receipt = row
        cut = None if receipt is None else RateCut.from_dict(json.loads(receipt))
        return RateRequest(session_id, request_id, rate, cut)

    def settle(self, session_id, cut):
        request = self.get(session_id, cut.request_id)
        if request is None or request.rate != cut.rate:
            raise RuntimeError('cut does not match the registered request')
        if request.receipt is not None:
            if request.receipt != cut:
                raise RuntimeError('execution returned two results for one request')
            return request
        self.db.execute('''
            UPDATE rate_requests SET receipt = ? WHERE session_id = ? AND request_id = ?
        ''', (json.dumps(cut.as_dict()), session_id, cut.request_id))
        return RateRequest(session_id, cut.request_id, cut.rate, cut)


def submit_rate_request(db, link, session_id, request_id, target_rate):
    rate = validate_rate(target_rate)
    requests = RateRequestStore(db)
    with transaction(db, write=True):
        if SessionStore(db).get(session_id) is None:
            raise BusinessError(404, 'unknown_session')
        request = requests.register(session_id, request_id, rate)
    if request.receipt is not None:
        return request

    cut = link.submit_rate(session_id, request_id, rate)
    if cut is None:
        return requests.get(session_id, request_id)
    with transaction(db, write=True):
        return requests.settle(session_id, cut)
