import argparse

from archive.closing import close_session
from archive.edition import EditionStore
from archive.origins import OriginStore
from archive.readback import get_book
from desk.opening import open_session
from desk.rate_requests import RateRequestStore, submit_rate_request
from desk.read_speed import ReadSpeedOrderStore, submit_read_speed
from desk.screen_link import ScreenLink
from desk.sessions import SessionStore
from desk.status import get_rate_status
from rehearsal_http import BusinessError, JsonHandler, connect, identifier, local_server, positive_number, transaction
from score.proof import proof
from score.revision_store import RevisionStore
from score.revisions import freeze_revision, load_revision
from score.validation import ScoreValidationError


class DeskRequestHandler(JsonHandler):
    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def dispatch(self, method, path, body):
        with connect(self.server.db_path) as db:
            if method == 'GET':
                return self._get(db, path)
            return self._post(db, path, body)

    def _get(self, db, path):
        if len(path) == 2 and path[0] == 'proof':
            with transaction(db):
                revision = load_revision(RevisionStore(db), positive_number(path[1]))
                if revision is None:
                    raise BusinessError(404, 'unknown_revision')
                return 200, proof(revision)
        if len(path) == 3 and path[0] == 'rate':
            request = get_rate_status(db, identifier(path[1]), identifier(path[2]))
            return 200, request.as_dict()
        if len(path) == 3 and path[0] == 'read-speed':
            order = ReadSpeedOrderStore(db).get(identifier(path[1]), identifier(path[2]))
            if order is None:
                raise BusinessError(404, 'unknown_request')
            return 200, order.as_dict()
        if len(path) == 2 and path[0] == 'book':
            return 200, get_book(db, positive_number(path[1]))
        raise BusinessError(404, 'unknown_route')

    def _post(self, db, path, body):
        if path == ('proof',):
            try:
                with transaction(db, write=True):
                    revision = freeze_revision(RevisionStore(db), body.get('cues'))
                    return 201, proof(revision)
            except ScoreValidationError as error:
                raise BusinessError(400, 'invalid_score', str(error)) from error
        link = self.server.screen_link
        if path == ('open',):
            return 200, open_session(db, link, identifier(body.get('session_id')),
                                     positive_number(body.get('revision_id')), body.get('rate'))
        if path == ('rate',):
            request = submit_rate_request(db, link, identifier(body.get('session_id')),
                                          identifier(body.get('request_id')), body.get('rate'))
            return (202 if request.receipt is None else 200), request.as_dict()
        if path == ('read-speed',):
            order = submit_read_speed(db, link, identifier(body.get('session_id')),
                                      identifier(body.get('request_id')), body)
            status = {'pending': 202, 'accepted': 200, 'rejected': 409}[order.status]
            return status, order.as_dict()
        if path == ('close',):
            return 200, close_session(db, link, identifier(body.get('session_id')))
        raise BusinessError(404, 'unknown_route')


def serve_desk(db_path, screen_url, port=0):
    link = ScreenLink(screen_url)
    with connect(db_path) as db:
        RevisionStore(db).initialize()
        SessionStore(db).initialize()
        RateRequestStore(db).initialize()
        ReadSpeedOrderStore(db).initialize()
        EditionStore(db).initialize()
        OriginStore(db).initialize()
    server = local_server(DeskRequestHandler, port)
    server.db_path = db_path
    server.screen_link = link
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal desk HTTP service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--screen', required=True)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with serve_desk(args.db, args.screen, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
