from archive.edition import EditionStore
from archive.origins import OriginStore
from rehearsal_http import BusinessError, transaction


def get_book(db, book_id):
    with transaction(db):
        origin = OriginStore(db).for_book(book_id)
        if origin is None:
            raise BusinessError(404, 'unknown_book')
        edition = EditionStore(db).get(book_id)
        if edition is None:
            raise RuntimeError('book origin is missing its edition')
        return {**origin.as_dict(), **edition.as_dict()}
