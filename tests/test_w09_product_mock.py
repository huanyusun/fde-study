"""W09 additions to the Qinghe marketing system mock: the action-level tag summary and the traceparent column.
Old calls (no parent_action_ref, no traceparent) keep working unchanged. The mock runs on a free local port."""
import json, threading, urllib.error, urllib.request

import pytest

from fde_product.w08.marketing_mock import DEFAULT_CONFIG, make_server

TOKEN = DEFAULT_CONFIG['accounts'][0]['token']
MEMBERS = ['U' + format(i, '024x') for i in range(1, 4)]
TP = '00-' + 'a' * 32 + '-' + 'b' * 16 + '-01'


@pytest.fixture
def mock(tmp_path):
    server = make_server(tmp_path / 'm.sqlite', 0); threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_address[1]}'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def call(method, path, body=None, key=None, traceparent=None):
        h = {'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'}
        if key: h['Idempotency-Key'] = key
        if traceparent: h['traceparent'] = traceparent
        req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body, ensure_ascii=False).encode(), method=method, headers=h)
        try:
            with opener.open(req, timeout=5) as r: return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')
    yield call, None
    server.shutdown()


def tag(call, member, parent='QH-T-0001', tag='沉睡召回待跟进', op='add', key=None, traceparent=None):
    body = {'action_ref': 'QH-T-0001-' + member[-8:], 'member_id': member, 'tag': tag, 'op': op}
    if parent: body['parent_action_ref'] = parent
    return call('POST', '/v1/tag-actions', body, key=key or 'key-' + member[-8:], traceparent=traceparent)


def test_summary_counts_per_member_posts_and_replays_do_not_count(mock):
    call, _ = mock
    for m in MEMBERS: assert tag(call, m)[0] == 200
    assert tag(call, MEMBERS[0])[0] == 200          # same key again: an idempotent replay
    status, s = call('GET', '/v1/tag-action-summaries/QH-T-0001')
    assert status == 200 and s == {'action_ref': 'QH-T-0001', 'tag': '沉睡召回待跟进', 'op': 'add', 'received': 3, 'succeeded': 3, 'failed': 0}


def test_a_different_tag_under_the_same_parent_is_refused(mock):
    call, _ = mock
    assert tag(call, MEMBERS[0])[0] == 200
    status, out = tag(call, MEMBERS[1], tag='高价值关怀')
    assert status == 400 and out['code'] == 'PARENT_ACTION_MISMATCH'
    assert call('GET', '/v1/tag-action-summaries/QH-T-0001')[1]['received'] == 1


def test_old_calls_do_not_make_a_summary(mock):
    call, _ = mock
    assert tag(call, MEMBERS[0], parent=None)[0] == 200
    status, out = call('GET', '/v1/tag-action-summaries/QH-T-0001')
    assert status == 404 and out['code'] == 'TAG_ACTION_SUMMARY_NOT_FOUND'


def test_traceparent_is_kept_for_every_request(tmp_path):
    server = make_server(tmp_path / 'm.sqlite', 0); threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f'http://127.0.0.1:{server.server_address[1]}'; op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for tp in (TP, None):
            h = {'Authorization': 'Bearer ' + TOKEN, **({'traceparent': tp} if tp else {})}
            op.open(urllib.request.Request(url + '/v1/tag-catalog', headers=h), timeout=5).read()
        import sqlite3, time
        for _ in range(50):   # the mock writes its request row right after the response
            rows = sqlite3.connect(tmp_path / 'm.sqlite').execute('SELECT path, traceparent FROM requests ORDER BY seq').fetchall()
            if len(rows) == 2: break
            time.sleep(0.02)
        assert rows == [('/v1/tag-catalog', TP), ('/v1/tag-catalog', None)]
    finally:
        server.shutdown()
