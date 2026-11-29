from archive.edition import EditionStore
from archive.origins import BookOrigin, OriginStore
from desk.sessions import SessionStore
from rehearsal_http import BusinessError, transaction


def close_session(db, link, session_id):
    origins = OriginStore(db)
    with transaction(db):
        session = SessionStore(db).get(session_id)
        if session is None:
            raise BusinessError(404, 'unknown_session')
        previous = origins.for_session(session_id)
        if previous is not None:
            return previous.as_dict()

    snapshot = link.completion_snapshot(session_id)
    if (snapshot.get('session_id') != session_id or snapshot.get('revision_id') != session.revision_id
            or type(snapshot.get('complete')) is not bool
            or not isinstance(snapshot.get('events'), list) or not isinstance(snapshot.get('cuts'), list)):
        raise BusinessError(503, 'screen_unconfirmed')
    if not snapshot['complete']:
        raise BusinessError(409, 'not_finished')

    with transaction(db, write=True):
        previous = origins.for_session(session_id)
        if previous is not None:
            return previous.as_dict()
        edition = EditionStore(db).insert(snapshot['events'], snapshot['cuts'])
        origin = BookOrigin(edition.book_id, session_id, session.revision_id)
        origins.bind(origin)
        return origin.as_dict()
