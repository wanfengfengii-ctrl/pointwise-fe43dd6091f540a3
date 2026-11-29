from desk.sessions import Session, SessionStore
from rehearsal_http import BusinessError, transaction
from score.revision_store import RevisionStore
from score.revisions import load_revision
from transport.clock import validate_rate


def open_session(db, link, session_id, revision_id, initial_rate):
    rate = validate_rate(initial_rate)
    requested = Session(session_id, revision_id, rate)
    sessions = SessionStore(db)
    with transaction(db):
        existing = sessions.get(session_id)
        if existing is not None and existing != requested:
            raise BusinessError(409, 'session_conflict')
        score = load_revision(RevisionStore(db), revision_id)
        if score is None:
            raise BusinessError(404, 'unknown_revision')

    screen = link.mount_score(session_id, score, rate)
    with transaction(db, write=True):
        existing = sessions.get(session_id)
        if existing is None:
            sessions.record(requested)
        elif existing != requested:
            raise BusinessError(409, 'session_conflict')
    return {**requested.as_dict(), 'screen': screen}
