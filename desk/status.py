from desk.rate_requests import RateRequestStore
from rehearsal_http import BusinessError


def get_rate_status(db, session_id, request_id):
    request = RateRequestStore(db).get(session_id, request_id)
    if request is None:
        raise BusinessError(404, 'unknown_request')
    return request
