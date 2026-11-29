import argparse

from rehearsal_http import BusinessError, JsonHandler, connect, identifier, local_server, positive_number, transaction
from score.validation import ScoreValidationError, validate_score
from screen.display import DisplayStore
from screen.journal import JournalStore
from screen.session_view import get_session_view
from transport.advance import advance_run, mount_run
from transport.clock import decode_tick
from transport.completion import read_completion
from transport.rate import apply_rate
from transport.read_speed import ReadSpeedPlanStore, decide_read_speed
from transport.run_store import RunStore


class PlaybackRequestHandler(JsonHandler):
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
        if len(path) == 2 and path[0] == 'view':
            with transaction(db):
                return 200, get_session_view(db, identifier(path[1]))
        if len(path) == 3 and path[:2] == ('internal', 'completion'):
            return 200, read_completion(db, identifier(path[2])).as_dict()
        raise BusinessError(404, 'unknown_route')

    def _post(self, db, path, body):
        if path == ('advance',):
            return 200, advance_run(db, identifier(body.get('session_id')), decode_tick(body.get('walk')))
        if path == ('internal', 'mount'):
            try:
                cues = validate_score(body.get('cues'))
            except ScoreValidationError as error:
                raise BusinessError(400, 'invalid_score', str(error)) from error
            return 200, mount_run(db, identifier(body.get('session_id')),
                                  positive_number(body.get('revision_id')), cues, body.get('rate'))
        if path == ('internal', 'rate'):
            cut = apply_rate(db, identifier(body.get('session_id')),
                             identifier(body.get('request_id')), body.get('rate'))
            return 200, cut.as_dict()
        if path == ('internal', 'read-speed'):
            receipt = decide_read_speed(
                db, identifier(body.get('session_id')), identifier(body.get('request_id')),
                body.get('start_sequence'), body.get('min_duration'), body.get('latest_walk'))
            return 200, receipt
        raise BusinessError(404, 'unknown_route')


def serve_playback(db_path, port=0):
    with connect(db_path) as db:
        RunStore(db).initialize()
        JournalStore(db).initialize()
        DisplayStore(db).initialize()
        ReadSpeedPlanStore(db).initialize()
    server = local_server(PlaybackRequestHandler, port)
    server.db_path = db_path
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal playback HTTP service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    with serve_playback(args.db, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
