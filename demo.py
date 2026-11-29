import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.http_service import serve_desk
from rehearsal_http import request_json, running_server
from transport.http_service import serve_playback


def _call(base, status, method, path, body=None):
    actual_status, result = request_json(base, method, path, body)
    if actual_status != status:
        raise AssertionError((method, path, status, actual_status, result))
    return result


def main():
    sample = Path(__file__).with_name('samples') / 'adjacent.json'
    source = json.loads(sample.read_text(encoding='utf-8'))
    walks = ['3/2', '7/2', '9/2']
    expected_boundaries = [['A', 'start', '3/2'], ['A', 'end', '7/2'],
                           ['B', 'start', '7/2'], ['B', 'end', '9/2']]
    expected_cut = {'request_id': 'r1', 'walk': 1, 'media': 1, 'rate': 2}
    with TemporaryDirectory(prefix='rehearsal-') as root:
        directory = Path(root)
        with running_server(serve_playback(directory / 'screen.sqlite3')) as screen:
            with running_server(serve_desk(directory / 'desk.sqlite3', screen)) as desk:
                proof = _call(desk, 201, 'POST', '/proof', source)
                revision_id = proof['revision_id']
                session = {'session_id': 'evening'}
                opened = _call(desk, 200, 'POST', '/open', {**session, 'revision_id': revision_id, 'rate': 1})
                assert opened['screen']['active'] == []
                _call(screen, 200, 'POST', '/advance', {**session, 'walk': 1})
                order = _call(desk, 200, 'POST', '/rate', {**session, 'request_id': 'r1', 'rate': 2})
                active = []
                for walk in walks:
                    _call(screen, 200, 'POST', '/advance', {**session, 'walk': walk})
                    current = _call(screen, 200, 'GET', '/view/evening')
                    active.append([item['cue_id'] for item in current['active']])
                closed = _call(desk, 200, 'POST', '/close', session)
                book_id = closed['book_id']
                book = _call(desk, 200, 'GET', f'/book/{book_id}')
    boundaries = [[entry['cue_id'], entry['kind'], entry['walk']] for entry in current['events']]
    expected = {'receipt': expected_cut, 'active': [['A'], ['B'], []], 'events': expected_boundaries}
    actual = {'receipt': order['receipt'], 'active': active, 'events': boundaries}
    downstream_expected = {'session_id': 'evening', 'revision_id': revision_id,
                           'events': expected_boundaries, 'cuts': [expected_cut]}
    downstream_actual = {
        'session_id': book['session_id'], 'revision_id': book['revision_id'],
        'events': [[entry['cue_id'], entry['kind'], entry['walk']] for entry in book['events']],
        'cuts': book['cuts'],
    }
    assert actual == expected, actual
    assert downstream_actual == downstream_expected, downstream_actual
    assert book['events'] == current['events'], book
    observation = {
        'case_id': 'v4.fractional_time',
        'input': {**source, 'initial_rate': 1, 'cut_requested_at': 1, 'target_rate': 2, 'walks': walks},
        'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': ['transport/clock.py', 'transport/rate.py', 'transport/advance.py',
                       'screen/journal.py', 'archive/closing.py', 'archive/readback.py'],
        'oracle': '起点 (1,1) 之后每单位行两拍。拍 2、6、8 分别再等 1/2、5/2、7/2，同拍先灭 A 再亮 B。',
    }
    print('POINTWISE_SCENARIO ' + json.dumps(observation, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
