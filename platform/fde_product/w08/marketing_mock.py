"""Qinghe marketing system mock (W08): coupons and member tags over real HTTP, localhost only.

Course-supplied stand-in for the customer's marketing system; the API document is docs/w08/marketing_api.md. One SQLite
file holds all state, so each evaluation case can start from a new file. Nothing here knows about members' contact
restrictions: whether a member may receive a coupon is the caller's decision, as in the real system.

Faults are never random. A test admin arms one with POST /v1/_test/faults, and it fires on the next matching request(s):
  timeout_after_commit  the request is committed, then the response is held past the client's timeout
  partial_batch         a coupon batch issues to some members and fails the rest (params.fail_every, default 2)
  rate_limited          429 RATE_LIMITED with Retry-After
  token_expired         401 TOKEN_EXPIRED for the technical account
  scope_insufficient    403 SCOPE_INSUFFICIENT for the technical account
Over-budget and over-limit are not faults: they follow from the configured limits (the admin can preset the month's
spend with POST /v1/_test/budget). A redeemed coupon is made with POST /v1/_test/coupons/<id>/redeem; a duplicate
request is just the same request sent twice.

W09 additions (old calls keep working): a per-member tag POST may carry parent_action_ref; the mock then adds it to an
action-level summary (tag_action_summaries: tag, op, received, succeeded, failed), read with
GET /v1/tag-action-summaries/<action_ref>. Every request's traceparent header, if any, is kept in the requests table.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import hashlib, hmac, json, re, sqlite3, threading, time, uuid

DEFAULT_CONFIG = {
    'service': 'qinghe-marketing-mock', 'version': '0.1',
    'accounts': [{'name': 'qinghe-agent-tech', 'token': 'qinghe-tech-demo-token',
                  'scopes': ['coupon:issue', 'coupon:read', 'coupon:revoke', 'tag:read', 'tag:write']}],
    'admin_token': 'qinghe-test-admin-token',
    'templates': [{'template_id': f'QH-MJ-{v:02d}', 'name': f'满减 {v} 元', 'face_value_cents': v * 100} for v in (5, 10, 15, 20)],
    'operational_tags': ['沉睡召回待跟进', '高价值关怀'],
    'limits': {'batch_max_members': 500, 'monthly_budget_cents': 5_000_000, 'budget_month': '2026-09'},
    'idempotency_ttl_seconds': 86400, 'hold_seconds': 8,
}
MEMBER = re.compile(r'U[0-9a-f]{24}')
REF = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}')
FAULTS = ('timeout_after_commit', 'partial_batch', 'rate_limited', 'token_expired', 'scope_insufficient')

class Reject(Exception):
    def __init__(self, status, code, **extra): self.status, self.code, self.extra = status, code, extra

def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()

class Store:
    def __init__(self, path, config):
        self.path, self.config = Path(path), config; self.path.parent.mkdir(parents=True, exist_ok=True); self.lock = threading.Lock()
        with self.connect() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS idempotency(key TEXT PRIMARY KEY, scope TEXT, request_hash TEXT, state TEXT, status INTEGER, body TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS batches(batch_ref TEXT PRIMARY KEY, template_id TEXT, member_ids TEXT, status TEXT, created REAL, idempotency_key TEXT);
            CREATE TABLE IF NOT EXISTS coupons(coupon_id TEXT PRIMARY KEY, batch_ref TEXT, member_id TEXT, template_id TEXT, face_value_cents INTEGER, status TEXT, version INTEGER);
            CREATE TABLE IF NOT EXISTS batch_items(batch_ref TEXT, member_id TEXT, status TEXT, coupon_id TEXT, error_code TEXT, PRIMARY KEY(batch_ref, member_id));
            CREATE TABLE IF NOT EXISTS tags(member_id TEXT, tag TEXT, active INTEGER, version INTEGER, PRIMARY KEY(member_id, tag));
            CREATE TABLE IF NOT EXISTS tag_actions(action_ref TEXT PRIMARY KEY, member_id TEXT, tag TEXT, op TEXT, status TEXT, previous_active INTEGER, version INTEGER, idempotency_key TEXT);
            CREATE TABLE IF NOT EXISTS faults(id INTEGER PRIMARY KEY AUTOINCREMENT, fault TEXT, remaining INTEGER, params TEXT);
            CREATE TABLE IF NOT EXISTS budget(month TEXT PRIMARY KEY, used_cents INTEGER);
            CREATE TABLE IF NOT EXISTS requests(seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, method TEXT, path TEXT, status INTEGER, code TEXT, idempotency_key TEXT, replayed INTEGER, fault TEXT, traceparent TEXT);
            CREATE TABLE IF NOT EXISTS tag_action_summaries(action_ref TEXT PRIMARY KEY, tag TEXT, op TEXT, received INTEGER, succeeded INTEGER, failed INTEGER, first_at REAL, last_at REAL);''')
            if 'traceparent' not in [r[1] for r in c.execute('PRAGMA table_info(requests)')]: c.execute('ALTER TABLE requests ADD COLUMN traceparent TEXT')
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15); c.row_factory = sqlite3.Row; return c

    # faults
    def arm(self, fault, times, params):
        with self.connect() as c: c.execute('INSERT INTO faults(fault, remaining, params) VALUES (?,?,?)', (fault, times, json.dumps(params)))
    def take(self, c, fault):
        r = c.execute('SELECT * FROM faults WHERE fault=? AND remaining>0 ORDER BY id LIMIT 1', (fault,)).fetchone()
        if not r: return None
        c.execute('UPDATE faults SET remaining=remaining-1 WHERE id=?', (r['id'],)); return json.loads(r['params'])

    # budget
    def used(self, c):
        r = c.execute('SELECT used_cents FROM budget WHERE month=?', (self.config['limits']['budget_month'],)).fetchone(); return r['used_cents'] if r else 0
    def budget_view(self, c):
        lim = self.config['limits']; return {'month': lim['budget_month'], 'used_cents': self.used(c), 'limit_cents': lim['monthly_budget_cents']}
    def set_used(self, cents):
        with self.connect() as c: c.execute('INSERT INTO budget VALUES (?,?) ON CONFLICT(month) DO UPDATE SET used_cents=excluded.used_cents', (self.config['limits']['budget_month'], cents))

    # idempotency: one row per key; same key and same request replays the stored response
    def begin(self, c, key, scope, request_hash):
        r = c.execute('SELECT * FROM idempotency WHERE key=?', (key,)).fetchone()
        if r and time.time() - r['created'] > self.config['idempotency_ttl_seconds']:
            c.execute('DELETE FROM idempotency WHERE key=?', (key,)); r = None
        if r is None:
            c.execute("INSERT INTO idempotency VALUES (?,?,?,'processing',NULL,NULL,?)", (key, scope, request_hash, time.time())); return None
        if r['scope'] != scope or r['request_hash'] != request_hash: raise Reject(422, 'IDEMPOTENCY_KEY_REUSED')
        if r['state'] == 'processing': raise Reject(409, 'IDEMPOTENCY_IN_PROGRESS')
        return r['status'], json.loads(r['body'])
    def finish(self, c, key, status, body):
        c.execute("UPDATE idempotency SET state='done', status=?, body=? WHERE key=?", (status, json.dumps(body, ensure_ascii=False), key))

    # coupons
    def batch_view(self, c, ref):
        b = c.execute('SELECT * FROM batches WHERE batch_ref=?', (ref,)).fetchone()
        if not b: raise Reject(404, 'BATCH_NOT_FOUND')
        items = []
        for i in c.execute('SELECT * FROM batch_items WHERE batch_ref=? ORDER BY member_id', (ref,)):
            row = {'member_id': i['member_id'], 'status': i['status'], 'coupon_id': i['coupon_id'], 'error_code': i['error_code']}
            if i['coupon_id']: row['coupon_status'] = c.execute('SELECT status FROM coupons WHERE coupon_id=?', (i['coupon_id'],)).fetchone()['status']
            items.append(row)
        issued = sum(1 for i in items if i['status'] == 'issued')
        return {'batch_ref': ref, 'template_id': b['template_id'], 'status': b['status'], 'requested': len(items), 'issued': issued,
                'failed': len(items) - issued, 'items': items, 'budget': self.budget_view(c)}
    def issue(self, key, body):
        tpl = {t['template_id']: t for t in self.config['templates']}.get(body.get('template_id'))
        ref, members = body.get('batch_ref'), body.get('member_ids')
        if not isinstance(ref, str) or not REF.fullmatch(ref): raise Reject(400, 'BATCH_REF_INVALID')
        if not isinstance(members, list) or not members or len(set(members)) != len(members) or not all(isinstance(m, str) and MEMBER.fullmatch(m) for m in members):
            raise Reject(400, 'MEMBER_IDS_INVALID')
        if tpl is None: raise Reject(400, 'TEMPLATE_UNKNOWN')
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            replay = self.begin(c, key, 'coupon-batch', digest(body))
            if replay: return replay[0], replay[1], True, None, None
            lim = self.config['limits']; fault = None
            if len(members) > lim['batch_max_members']: status, out = 422, {'code': 'BATCH_LIMIT_EXCEEDED', 'limit': lim['batch_max_members']}
            elif c.execute('SELECT 1 FROM batches WHERE batch_ref=?', (ref,)).fetchone(): status, out = 409, {'code': 'BATCH_REF_EXISTS'}
            elif self.used(c) + tpl['face_value_cents'] * len(members) > lim['monthly_budget_cents']:
                status, out = 422, {'code': 'BUDGET_EXCEEDED', 'budget': self.budget_view(c), 'needed_cents': tpl['face_value_cents'] * len(members)}
            else:
                partial = self.take(c, 'partial_batch'); every = int((partial or {}).get('fail_every', 2))
                c.execute('INSERT INTO batches VALUES (?,?,?,?,?,?)', (ref, tpl['template_id'], json.dumps(members), 'processing', time.time(), key))
                issued = 0
                for n, m in enumerate(sorted(members), 1):
                    if partial is not None and n % every == 0:
                        c.execute('INSERT INTO batch_items VALUES (?,?,?,?,?)', (ref, m, 'failed', None, 'RATE_LIMITED')); continue
                    cid = 'CPN-' + uuid.uuid4().hex[:16]; issued += 1
                    c.execute('INSERT INTO coupons VALUES (?,?,?,?,?,?,1)', (cid, ref, m, tpl['template_id'], tpl['face_value_cents'], 'issued'))
                    c.execute('INSERT INTO batch_items VALUES (?,?,?,?,?)', (ref, m, 'issued', cid, None))
                c.execute('INSERT INTO budget VALUES (?,?) ON CONFLICT(month) DO UPDATE SET used_cents=used_cents+excluded.used_cents', (lim['budget_month'], issued * tpl['face_value_cents']))
                c.execute('UPDATE batches SET status=? WHERE batch_ref=?', ('completed' if issued == len(members) else 'partial' if issued else 'failed', ref))
                status, out = 200, self.batch_view(c, ref)
                if partial is not None: fault = 'partial_batch'
            self.finish(c, key, status, out)
            hold = self.take(c, 'timeout_after_commit')
        return status, out, False, ('timeout_after_commit' if hold is not None else fault), hold
    def coupon(self, cid):
        with self.connect() as c:
            r = c.execute('SELECT * FROM coupons WHERE coupon_id=?', (cid,)).fetchone()
            if not r: raise Reject(404, 'COUPON_NOT_FOUND')
            return dict(r)
    def revoke(self, cid):
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); r = c.execute('SELECT * FROM coupons WHERE coupon_id=?', (cid,)).fetchone()  # reread before acting
            if not r: raise Reject(404, 'COUPON_NOT_FOUND')
            if r['status'] == 'redeemed': raise Reject(409, 'COUPON_REDEEMED')
            if r['status'] == 'issued':
                c.execute("UPDATE coupons SET status='revoked', version=version+1 WHERE coupon_id=?", (cid,))
                c.execute('UPDATE budget SET used_cents=used_cents-? WHERE month=?', (r['face_value_cents'], self.config['limits']['budget_month']))
            return dict(c.execute('SELECT * FROM coupons WHERE coupon_id=?', (cid,)).fetchone())
    def redeem(self, cid):
        with self.connect() as c:
            if not c.execute("UPDATE coupons SET status='redeemed', version=version+1 WHERE coupon_id=? AND status='issued'", (cid,)).rowcount: raise Reject(409, 'COUPON_NOT_ISSUED')

    # tags: only the operational tags in the catalogue; restriction tags are not open to the technical account
    def tag_view(self, c, ref):
        a = c.execute('SELECT * FROM tag_actions WHERE action_ref=?', (ref,)).fetchone()
        if not a: raise Reject(404, 'TAG_ACTION_NOT_FOUND')
        t = c.execute('SELECT active, version FROM tags WHERE member_id=? AND tag=?', (a['member_id'], a['tag'])).fetchone()
        return {'action_ref': ref, 'member_id': a['member_id'], 'tag': a['tag'], 'op': a['op'], 'status': a['status'], 'tag_active': bool(t['active']), 'tag_version': t['version']}
    def tag(self, key, body):
        ref, member, tag, op = body.get('action_ref'), body.get('member_id'), body.get('tag'), body.get('op', 'add')
        parent = body.get('parent_action_ref')
        if not isinstance(ref, str) or not REF.fullmatch(ref): raise Reject(400, 'ACTION_REF_INVALID')
        if parent is not None and (not isinstance(parent, str) or not REF.fullmatch(parent)): raise Reject(400, 'PARENT_ACTION_REF_INVALID')
        if not isinstance(member, str) or not MEMBER.fullmatch(member): raise Reject(400, 'MEMBER_ID_INVALID')
        if op not in ('add', 'remove'): raise Reject(400, 'OP_INVALID')
        if tag not in self.config['operational_tags']: raise Reject(403, 'TAG_NOT_ALLOWED')
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            replay = self.begin(c, key, 'tag-action', digest({**body, 'op': op}))
            if replay: return replay[0], replay[1], True, None, None
            summary = c.execute('SELECT * FROM tag_action_summaries WHERE action_ref=?', (parent,)).fetchone() if parent else None
            if summary and (summary['tag'] != tag or summary['op'] != op): status, out = 400, {'code': 'PARENT_ACTION_MISMATCH'}
            elif c.execute('SELECT 1 FROM tag_actions WHERE action_ref=?', (ref,)).fetchone(): status, out = 409, {'code': 'ACTION_REF_EXISTS'}
            else:
                t = c.execute('SELECT * FROM tags WHERE member_id=? AND tag=?', (member, tag)).fetchone()
                prev = t['active'] if t else 0; v = (t['version'] if t else 0) + 1
                c.execute('INSERT INTO tags VALUES (?,?,?,?) ON CONFLICT(member_id, tag) DO UPDATE SET active=excluded.active, version=excluded.version', (member, tag, 1 if op == 'add' else 0, v))
                c.execute("INSERT INTO tag_actions VALUES (?,?,?,?,'applied',?,?,?)", (ref, member, tag, op, prev, v, key))
                status, out = 200, self.tag_view(c, ref)
            if parent and out.get('code') != 'PARENT_ACTION_MISMATCH':
                ok, now = int(status == 200), time.time()
                c.execute('INSERT INTO tag_action_summaries VALUES (?,?,?,1,?,?,?,?) ON CONFLICT(action_ref) DO UPDATE SET received=received+1, '
                          'succeeded=succeeded+excluded.succeeded, failed=failed+excluded.failed, last_at=excluded.last_at', (parent, tag, op, ok, 1 - ok, now, now))
            self.finish(c, key, status, out)
            hold = self.take(c, 'timeout_after_commit')
        return status, out, False, ('timeout_after_commit' if hold is not None else None), hold
    def tag_action(self, ref):
        with self.connect() as c: return self.tag_view(c, ref)
    def tag_summary(self, ref):
        with self.connect() as c: s = c.execute('SELECT * FROM tag_action_summaries WHERE action_ref=?', (ref,)).fetchone()
        if not s: raise Reject(404, 'TAG_ACTION_SUMMARY_NOT_FOUND')
        return {k: s[k] for k in ('action_ref', 'tag', 'op', 'received', 'succeeded', 'failed')}
    def untag(self, ref):
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); a = c.execute('SELECT * FROM tag_actions WHERE action_ref=?', (ref,)).fetchone()
            if not a: raise Reject(404, 'TAG_ACTION_NOT_FOUND')
            if a['status'] != 'undone':
                t = c.execute('SELECT * FROM tags WHERE member_id=? AND tag=?', (a['member_id'], a['tag'])).fetchone()
                if t['version'] != a['version']: raise Reject(409, 'LATER_CHANGE_EXISTS')
                c.execute('UPDATE tags SET active=?, version=version+1 WHERE member_id=? AND tag=?', (a['previous_active'], a['member_id'], a['tag']))
                c.execute("UPDATE tag_actions SET status='undone' WHERE action_ref=?", (ref,))
            return self.tag_view(c, ref)
    def member_tags(self, member):
        with self.connect() as c: return [r['tag'] for r in c.execute('SELECT tag FROM tags WHERE member_id=? AND active=1 ORDER BY tag', (member,))]

    def log(self, method, path, status, code, key, replayed, fault, traceparent=None):
        with self.connect() as c: c.execute('INSERT INTO requests(at, method, path, status, code, idempotency_key, replayed, fault, traceparent) VALUES (?,?,?,?,?,?,?,?,?)', (time.time(), method, path, status, code, key, int(replayed), fault, traceparent))
    def state(self):
        with self.connect() as c:
            return {t: [dict(r) for r in c.execute(f'SELECT * FROM {t}')] for t in ('batches', 'batch_items', 'coupons', 'tags', 'tag_actions', 'tag_action_summaries', 'budget', 'requests')}

def make_server(db, port=8780, config=None):
    config = {**DEFAULT_CONFIG, **(config or {})}; store = Store(db, config)
    accounts = {a['token']: a for a in config['accounts']}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *a): pass
        def send(self, status, body, replayed=False, key=None, fault=None, headers=(), logged=False):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(data)))
            if key and status < 500: self.send_header('Idempotent-Replayed', 'true' if replayed else 'false')
            for h in headers: self.send_header(*h)
            self.end_headers(); self.wfile.write(data)
            if not logged: store.log(self.command, self.path, status, body.get('code') if isinstance(body, dict) else None, key, replayed, fault, self.headers.get('traceparent'))
        def do_GET(self): self.route()
        def do_POST(self): self.route()
        def body(self):
            size = int(self.headers.get('Content-Length') or 0)
            if not 0 <= size <= 65536: raise Reject(400, 'BODY_TOO_LARGE')
            try: value = json.loads(self.rfile.read(size) or b'{}')
            except ValueError: raise Reject(400, 'BODY_INVALID') from None
            if not isinstance(value, dict): raise Reject(400, 'BODY_INVALID')
            return value
        def route(self):
            key = self.headers.get('Idempotency-Key')
            try:
                auth = self.headers.get('Authorization', '')
                if self.path.startswith('/v1/_test/'):
                    if not hmac.compare_digest(auth, 'Bearer ' + config['admin_token']): raise Reject(401, 'TOKEN_INVALID')
                    return self.test()
                if self.path == '/v1/health' and self.command == 'GET': return self.send(200, {'status': 'ok', 'service': config['service'], 'version': config['version']})
                account = next((a for t, a in accounts.items() if hmac.compare_digest(auth, 'Bearer ' + t)), None)
                if account is None: raise Reject(401, 'TOKEN_INVALID')
                with store.connect() as c:  # consume an armed fault in its own transaction, then answer with it
                    expired = store.take(c, 'token_expired'); scoped = None if expired is not None else store.take(c, 'scope_insufficient')
                    limited = None if expired is not None or scoped is not None else store.take(c, 'rate_limited')
                if expired is not None: raise Reject(401, 'TOKEN_EXPIRED')
                if scoped is not None: raise Reject(403, 'SCOPE_INSUFFICIENT')
                if limited is not None: raise Reject(429, 'RATE_LIMITED', retry_after=int(limited.get('retry_after', 2)))
                self.api(account, key)
            except Reject as e:
                headers = [('Retry-After', str(e.extra['retry_after']))] if 'retry_after' in e.extra else []
                self.send(e.status, {'code': e.code, **e.extra}, key=key, headers=headers)
        def need(self, account, scope):
            if scope not in account['scopes']: raise Reject(403, 'SCOPE_INSUFFICIENT', scope=scope)
        def mutate(self, account, scope, key, fn):
            self.need(account, scope)
            if not key: raise Reject(400, 'IDEMPOTENCY_KEY_MISSING')
            if not REF.fullmatch(key): raise Reject(400, 'IDEMPOTENCY_KEY_INVALID')
            status, out, replayed, fault, hold = fn(key, self.body())
            if hold is not None:  # committed: record the request now, then hold the answer past the client's timeout
                store.log(self.command, self.path, status, out.get('code') if isinstance(out, dict) else None, key, replayed, fault, self.headers.get('traceparent'))
                time.sleep(float(hold.get('seconds', config['hold_seconds'])))
            try: self.send(status, out, replayed, key, fault, logged=hold is not None)
            except OSError: pass  # the client gave up waiting; the effect stands
        def api(self, account, key):
            p, m = self.path, self.command
            if p == '/v1/coupon-templates' and m == 'GET': self.need(account, 'coupon:read'); return self.send(200, {'templates': config['templates']})
            if p == '/v1/coupon-batches' and m == 'POST': return self.mutate(account, 'coupon:issue', key, store.issue)
            if (g := re.fullmatch(r'/v1/coupon-batches/([^/]+)', p)) and m == 'GET':
                self.need(account, 'coupon:read')
                with store.connect() as c: return self.send(200, store.batch_view(c, g[1]))
            if (g := re.fullmatch(r'/v1/coupons/([^/]+)', p)) and m == 'GET': self.need(account, 'coupon:read'); return self.send(200, store.coupon(g[1]))
            if (g := re.fullmatch(r'/v1/coupons/([^/]+)/revoke', p)) and m == 'POST': self.need(account, 'coupon:revoke'); self.body(); return self.send(200, store.revoke(g[1]))
            if p == '/v1/tag-catalog' and m == 'GET': self.need(account, 'tag:read'); return self.send(200, {'operational_tags': config['operational_tags']})
            if p == '/v1/tag-actions' and m == 'POST': return self.mutate(account, 'tag:write', key, store.tag)
            if (g := re.fullmatch(r'/v1/tag-actions/([^/]+)', p)) and m == 'GET': self.need(account, 'tag:read'); return self.send(200, store.tag_action(g[1]))
            if (g := re.fullmatch(r'/v1/tag-action-summaries/([^/]+)', p)) and m == 'GET': self.need(account, 'tag:read'); return self.send(200, store.tag_summary(g[1]))
            if (g := re.fullmatch(r'/v1/tag-actions/([^/]+)/undo', p)) and m == 'POST': self.need(account, 'tag:write'); self.body(); return self.send(200, store.untag(g[1]))
            if (g := re.fullmatch(r'/v1/members/(U[0-9a-f]{24})/tags', p)) and m == 'GET': self.need(account, 'tag:read'); return self.send(200, {'member_id': g[1], 'tags': store.member_tags(g[1])})
            raise Reject(404, 'NOT_FOUND')
        def test(self):
            p, b = self.path, self.body()
            if p == '/v1/_test/faults':
                if b.get('fault') not in FAULTS: raise Reject(400, 'FAULT_UNKNOWN')
                store.arm(b['fault'], int(b.get('times', 1)), b.get('params') or {}); return self.send(200, {'armed': b['fault'], 'times': int(b.get('times', 1))})
            if p == '/v1/_test/budget': store.set_used(int(b['used_cents'])); return self.send(200, {'used_cents': int(b['used_cents'])})
            if (g := re.fullmatch(r'/v1/_test/coupons/([^/]+)/redeem', p)): store.redeem(g[1]); return self.send(200, store.coupon(g[1]))
            if p == '/v1/_test/state': return self.send(200, store.state())
            raise Reject(404, 'NOT_FOUND')

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler); server.store = store; server.daemon_threads = True; return server
