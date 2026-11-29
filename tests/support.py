import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from urllib.parse import quote

from desk.http_service import serve_desk
from rehearsal_http import JsonHandler, local_server, request_json, running_server
from transport.http_service import serve_playback


ADJACENT = [
    {'cue_id': 'A', 'text': '门厅灯亮。', 'start': 2, 'end': 6},
    {'cue_id': 'B', 'text': '脚步声由近及远。', 'start': 6, 'end': 8},
]


def cue(cue_id, start, end):
    return {'cue_id': cue_id, 'text': cue_id, 'start': start, 'end': end}


def event_rows(events):
    return [(event['cue_id'], event['kind'], event['walk']) for event in events]


def active_ids(screen):
    return [cue['cue_id'] for cue in screen['active']]


class DeliveryGate:
    def __init__(self):
        self.arrived = Event()
        self.release = Event()


class RateRelay(JsonHandler):
    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def dispatch(self, method, path, body):
        mode, gate = None, None
        if method == 'POST' and path == ('internal', 'rate'):
            with self.server.control:
                mode, gate = self.server.next_delivery
                self.server.next_delivery = None, None
        if mode == 'hold':
            gate.arrived.set()
            if not gate.release.wait(8):
                raise RuntimeError('test did not release the rate delivery')
        target = '/' + '/'.join(quote(segment, safe='') for segment in path)
        result = request_json(self.server.destination, method, target, body)
        if mode == 'drop_reply':
            if result[0] != 200:
                return result
            self.server.discarded_reply = result[1]
            return None
        return result


class RehearsalTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix='rehearsal-test-')
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.desk_db, self.screen_db = root / 'desk.sqlite3', root / 'screen.sqlite3'
        self.services = ExitStack()
        self.addCleanup(self.services.close)
        self.start_services()

    def start_services(self):
        self.screen_url = self.services.enter_context(running_server(serve_playback(self.screen_db)))
        self.relay = local_server(RateRelay, 0)
        self.relay.destination = self.screen_url
        self.relay.control = Lock()
        self.relay.next_delivery = None, None
        self.relay.discarded_reply = None
        relay_url = self.services.enter_context(running_server(self.relay))
        self.desk_url = self.services.enter_context(running_server(serve_desk(self.desk_db, relay_url)))

    def restart(self):
        self.services.close()
        self.start_services()

    def arm_relay(self, mode):
        gate = DeliveryGate() if mode == 'hold' else None
        with self.relay.control:
            self.relay.next_delivery = mode, gate
        return gate

    def call(self, side, method, path, body=None, *, status=200):
        base = self.desk_url if side == 'desk' else self.screen_url
        actual_status, result = request_json(base, method, path, body)
        self.assertEqual(status, actual_status, (method, path, result))
        return result

    def proof(self, cues=ADJACENT):
        return self.call('desk', 'POST', '/proof', {'cues': cues}, status=201)

    def open(self, session='show', *, rate=1, revision=None):
        if revision is None:
            revision = self.proof()['revision_id']
        return self.call('desk', 'POST', '/open', {
            'session_id': session, 'revision_id': revision, 'rate': rate,
        })

    def advance(self, walk, session='show', *, status=200):
        return self.call('screen', 'POST', '/advance', {'session_id': session, 'walk': walk}, status=status)

    def rate(self, rate, request='r', session='show', *, status=200):
        return self.call('desk', 'POST', '/rate', {'session_id': session, 'request_id': request, 'rate': rate},
                         status=status)

    def rate_status(self, request='r', session='show', *, status=200):
        return self.call('desk', 'GET', '/rate/' + quote(session, safe='') + '/' + quote(request, safe=''),
                         status=status)

    def view(self, session='show', *, status=200):
        return self.call('screen', 'GET', '/view/' + quote(session, safe=''), status=status)

    def close(self, session='show', *, status=200):
        return self.call('desk', 'POST', '/close', {'session_id': session}, status=status)

    def book(self, book_id, *, status=200):
        return self.call('desk', 'GET', f'/book/{book_id}', status=status)

    def assert_error(self, result, code):
        self.assertEqual(code, result['error']['code'])
