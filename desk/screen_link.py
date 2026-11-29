from http.client import HTTPException
from urllib.parse import quote, urlsplit

from rehearsal_http import BusinessError, request_json
from transport.clock import RateCut


class ScreenLink:
    def __init__(self, base_url):
        address = urlsplit(base_url)
        if (address.scheme != 'http' or address.hostname != '127.0.0.1'
                or address.port is None or address.netloc != f'127.0.0.1:{address.port}'
                or address.path not in ('', '/') or address.query or address.fragment):
            raise ValueError('screen URL must be http://127.0.0.1:<port>')
        self.base_url = base_url.rstrip('/')

    def _call(self, method, path, body=None):
        try:
            status, result = request_json(self.base_url, method, path, body)
        except (OSError, HTTPException, ValueError) as error:
            raise BusinessError(503, 'screen_unconfirmed') from error
        if not isinstance(result, dict):
            raise BusinessError(503, 'screen_unconfirmed')
        if status != 200:
            error = result.get('error')
            if status in (400, 404, 409) and isinstance(error, dict):
                raise BusinessError(status, error.get('code', 'screen_rejected'), error.get('detail'))
            raise BusinessError(503, 'screen_unconfirmed')
        return result

    def mount_score(self, session_id, score, rate):
        return self._call('POST', '/internal/mount', {
            'session_id': session_id, 'revision_id': score.revision_id, 'rate': rate,
            'cues': [cue.as_dict() for cue in score.cues],
        })

    def submit_rate(self, session_id, request_id, rate):
        try:
            result = self._call('POST', '/internal/rate', {
                'session_id': session_id, 'request_id': request_id, 'rate': rate,
            })
        except BusinessError as error:
            if error.status == 503:
                return None
            raise
        try:
            cut = RateCut.from_dict(result)
        except (KeyError, TypeError, ValueError):
            return None
        if cut.request_id != request_id or cut.rate != rate:
            return None
        return cut

    def completion_snapshot(self, session_id):
        return self._call('GET', '/internal/completion/' + quote(session_id, safe=''))
