import json
import sqlite3
from contextlib import closing, contextmanager
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class BusinessError(Exception):
    def __init__(self, status, code, detail=None):
        super().__init__(detail or code)
        self.status = status
        self.code = code
        self.detail = detail


def identifier(value):
    if (not isinstance(value, str) or not value or value.strip() != value
            or any(ord(character) < 32 for character in value)):
        raise ValueError('invalid identifier')
    return value


def positive_number(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        number = int(value)
        if number > 0:
            return number
    raise ValueError('expected a positive integer identifier')


def _reject_constant(value):
    raise ValueError(f'nonfinite JSON number: {value}')


def read_json(data):
    return json.loads(data, parse_float=Decimal, parse_constant=_reject_constant)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False).encode('utf-8')


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path, timeout=10, isolation_level=None)) as db:
        db.execute('PRAGMA foreign_keys = ON')
        yield db


@contextmanager
def transaction(db, *, write=False):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _serve(self, method):
        try:
            raw_path = urlsplit(self.path).path
            path = tuple(unquote(part, errors='strict') for part in raw_path[1:].split('/'))
            body = self._read_body() if method == 'POST' else None
            result = self.dispatch(method, path, body)
        except BusinessError as error:
            response = {'code': error.code}
            if error.detail is not None:
                response['detail'] = error.detail
            result = error.status, {'error': response}
        except ValueError as error:
            result = 400, {'error': {'code': 'invalid_value', 'detail': str(error)}}
        if result is None:
            self.close_connection = True
            return
        self._respond(*result)

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise BusinessError(400, 'invalid_json') from error
        if length > 1024 * 1024:
            raise BusinessError(413, 'body_too_large')
        if length <= 0:
            raise BusinessError(400, 'invalid_json')
        try:
            body = read_json(self.rfile.read(length).decode('utf-8'))
        except ValueError as error:
            raise BusinessError(400, 'invalid_json') from error
        if not isinstance(body, dict):
            raise BusinessError(400, 'invalid_json')
        return body

    def _respond(self, status, value):
        payload = json_bytes(value)
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def request_json(base, method, path, body=None, *, timeout=10):
    data = None if body is None else json_bytes(body)
    headers = {} if data is None else {'Content-Type': 'application/json'}
    request = Request(base + path, data=data, headers=headers, method=method)
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        return response.code, read_json(response.read().decode('utf-8'))


def local_server(handler, port):
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


def server_url(server):
    return f'http://127.0.0.1:{server.server_port}'


@contextmanager
def running_server(server):
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
    worker.start()
    try:
        yield server_url(server)
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
