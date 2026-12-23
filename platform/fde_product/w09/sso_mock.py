"""Simulated Qinghe single sign-on (course-supplied, stands in for Qinghe IT's system). Localhost only, no model request.

Authorization code flow, simplified:
  GET  /authorize?client_id=member-agent&redirect_uri=...&state=...   login page (employee number and test password)
  POST /authorize                                                       checks the staff list; redirects to
                                                                        redirect_uri?code=...&state=... (code: 60 s, one use)
  POST /token  {"code", "client_id", "redirect_uri"}                    the credential (EdDSA JWS, 7 days), recorded in issued.jsonl
  GET  /revoked                                                         {"revoked": [credential ids]}
  GET  /.well-known/public-key                                          the public key (PEM)
redirect_uri must be a registered one; with none registered, any loopback http://127.0.0.1:<port>/auth/callback (or
localhost) is accepted, as for native apps. The data folder holds private.pem, public.pem, issued.jsonl and revoked.json;
the private key never leaves it.

Command line (python -m fde_product.w09.sso_mock ...):
  serve  --data DIR [--port 8790] [--staff FILE] [--redirect-uri URI ...]
  issue  --data DIR --employee-no NO [--expired] [--wrong-key] [--position CODE] [--out FILE]   a credential for tests and
         counterexamples, without the login page (recorded in issued.jsonl unless --wrong-key)
  revoke --data DIR --jti ID
  public-key --data DIR [--out FILE]
"""
import argparse, html, json, secrets, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import credential as C

STAFF = Path(__file__).with_name('sso_staff.json')
CODE_SECONDS = 60
CLIENT_ID = C.AUDIENCE


class Data:
    def __init__(self, folder, staff=STAFF):
        self.dir = Path(folder); self.dir.mkdir(parents=True, exist_ok=True); self.lock = threading.Lock()
        if not (self.dir / 'private.pem').exists():
            key = C.generate_key(); (self.dir / 'private.pem').write_bytes(C.private_pem(key)); (self.dir / 'private.pem').chmod(0o600)
            (self.dir / 'public.pem').write_bytes(C.public_pem(key))
        self.key = C.load_private((self.dir / 'private.pem').read_bytes())
        self.staff = {s['employee_no']: s for s in json.loads(Path(staff).read_text(encoding='utf-8'))['staff']}
    def public_pem(self): return (self.dir / 'public.pem').read_bytes()
    def revoked(self):
        p = self.dir / 'revoked.json'; return json.loads(p.read_text())['revoked'] if p.exists() else []
    def revoke(self, jti):
        with self.lock:
            ids = sorted(set(self.revoked()) | {jti}); (self.dir / 'revoked.json').write_text(json.dumps({'revoked': ids}) + '\n')
        return ids
    def issue(self, person, now=None, expired=False, key=None, position=None, record=True):
        now = int(time.time() if now is None else now)
        iat, exp = (now - C.VALIDITY_SECONDS - 3600, now - 3600) if expired else (now, now + C.VALIDITY_SECONDS)
        claims = {'iss': C.ISSUER, 'aud': C.AUDIENCE, 'sub': person['employee_no'], 'name': person['name'], 'position': position or person['position'],
                  'org': person['org'], 'iat': iat, 'exp': exp, 'jti': 'cred-' + uuid.uuid4().hex[:20]}
        token = C.sign(claims, key or self.key)
        if record:
            with self.lock, (self.dir / 'issued.jsonl').open('a', encoding='utf-8') as f:
                f.write(json.dumps({k: claims[k] for k in ('jti', 'sub', 'position', 'org', 'iat', 'exp')}, ensure_ascii=False) + '\n')
        return token, claims


def loopback_callback(uri):
    u = urlsplit(uri or '')
    return u.scheme == 'http' and u.hostname in ('127.0.0.1', 'localhost') and u.path == '/auth/callback' and not u.query and not u.fragment


PAGE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>青禾统一认证（模拟）</title><style>body{{font-family:system-ui,sans-serif;max-width:380px;margin:12vh auto;padding:0 16px;color:#1d2433}}
label{{display:block;margin:12px 0 4px}}input{{width:100%;padding:8px;box-sizing:border-box}}button{{margin-top:16px;padding:8px 16px}}.e{{color:#b42318}}</style>
<h1>青禾统一认证</h1><p>模拟服务，仅用于本机演练。登录后回到「会员运营助手」。</p>{error}
<form method="post" action="/authorize"><input type="hidden" name="client_id" value="{client_id}"><input type="hidden" name="redirect_uri" value="{redirect_uri}">
<input type="hidden" name="state" value="{state}"><label for="employee_no">工号</label><input id="employee_no" name="employee_no" autocomplete="username">
<label for="password">测试密码</label><input id="password" name="password" type="password" autocomplete="current-password"><button>登录</button></form></html>'''


def make_server(data, port=8790, redirect_uris=()):
    codes, lock = {}, threading.Lock()
    def allowed(client, uri): return client == CLIENT_ID and ((uri in redirect_uris) if redirect_uris else loopback_callback(uri))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def reply(self, status, body, kind='application/json; charset=utf-8', headers=()):
            raw = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode()
            self.send_response(status); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(raw))); self.send_header('Cache-Control', 'no-store')
            for h in headers: self.send_header(*h)
            self.end_headers(); self.wfile.write(raw)
        def page(self, q, error=''):
            esc = lambda k: html.escape(q.get(k, ''), quote=True)
            return self.reply(200, PAGE.format(client_id=esc('client_id'), redirect_uri=esc('redirect_uri'), state=esc('state'),
                                               error=f'<p class="e">{html.escape(error)}</p>' if error else ''), 'text/html; charset=utf-8')
        def form(self):
            n = int(self.headers.get('Content-Length') or 0)
            if not 0 <= n <= 8192: raise ValueError
            raw = self.rfile.read(n).decode()
            if 'json' in (self.headers.get('Content-Type') or ''): return json.loads(raw or '{}')
            return {k: v[0] for k, v in parse_qs(raw).items()}
        def do_GET(self):
            u = urlsplit(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == '/authorize':
                if not allowed(q.get('client_id'), q.get('redirect_uri')): return self.reply(400, {'error': 'REDIRECT_URI_NOT_REGISTERED'})
                if not q.get('state'): return self.reply(400, {'error': 'STATE_REQUIRED'})
                return self.page(q)
            if u.path == '/revoked': return self.reply(200, {'revoked': data.revoked()})
            if u.path == '/.well-known/public-key': return self.reply(200, data.public_pem(), 'application/x-pem-file')
            return self.reply(404, {'error': 'NOT_FOUND'})
        def do_POST(self):
            u = urlsplit(self.path)
            try: q = self.form()
            except ValueError: return self.reply(400, {'error': 'REQUEST_INVALID'})
            if u.path == '/authorize':
                if not allowed(q.get('client_id'), q.get('redirect_uri')) or not q.get('state'): return self.reply(400, {'error': 'REDIRECT_URI_NOT_REGISTERED'})
                person = data.staff.get((q.get('employee_no') or '').strip())
                if not person or not secrets.compare_digest(q.get('password', ''), person['password']): return self.page(q, '工号或测试密码不对')
                if not person['active']: return self.page(q, '这个工号已停用')
                code = secrets.token_urlsafe(24)
                with lock: codes[code] = {'person': person, 'client_id': q['client_id'], 'redirect_uri': q['redirect_uri'], 'until': time.monotonic() + CODE_SECONDS}
                return self.reply(302, b'', headers=[('Location', q['redirect_uri'] + '?' + urlencode({'code': code, 'state': q['state']}))])
            if u.path == '/token':
                with lock: grant = codes.pop(q.get('code') or '', None)   # one use, even when the rest is wrong
                if not grant or time.monotonic() > grant['until']: return self.reply(400, {'error': 'CODE_INVALID'})
                if grant['client_id'] != q.get('client_id') or grant['redirect_uri'] != q.get('redirect_uri'): return self.reply(400, {'error': 'CODE_INVALID'})
                token, claims = data.issue(grant['person'])
                return self.reply(200, {'credential': token, 'expires_at': claims['exp']})
            return self.reply(404, {'error': 'NOT_FOUND'})
    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main(argv=None):
    p = argparse.ArgumentParser(prog='python -m fde_product.w09.sso_mock'); sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('serve'); s.add_argument('--data', required=True); s.add_argument('--port', type=int, default=8790); s.add_argument('--staff', default=str(STAFF)); s.add_argument('--redirect-uri', action='append', default=[])
    i = sub.add_parser('issue'); i.add_argument('--data', required=True); i.add_argument('--employee-no', required=True); i.add_argument('--expired', action='store_true')
    i.add_argument('--wrong-key', action='store_true'); i.add_argument('--position'); i.add_argument('--out'); i.add_argument('--staff', default=str(STAFF))
    r = sub.add_parser('revoke'); r.add_argument('--data', required=True); r.add_argument('--jti', required=True)
    k = sub.add_parser('public-key'); k.add_argument('--data', required=True); k.add_argument('--out')
    a = p.parse_args(argv)
    if a.cmd == 'serve':
        data = Data(a.data, a.staff); server = make_server(data, a.port, tuple(a.redirect_uri))
        print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}', 'public_key': str(Path(a.data) / 'public.pem')}, ensure_ascii=False), flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        return 0
    data = Data(a.data, getattr(a, 'staff', STAFF))
    if a.cmd == 'issue':
        person = data.staff.get(a.employee_no)
        if not person: print(json.dumps({'error': 'EMPLOYEE_UNKNOWN'})); return 1
        token, claims = data.issue(person, expired=a.expired, key=C.generate_key() if a.wrong_key else None, position=a.position, record=not a.wrong_key)
        if a.out: Path(a.out).write_text(token + '\n')
        print(json.dumps({'jti': claims['jti'], 'sub': claims['sub'], 'position': claims['position'], 'exp': claims['exp'], 'credential': None if a.out else token,
                          'signed_with': 'a different key' if a.wrong_key else 'the service key'}, ensure_ascii=False)); return 0
    if a.cmd == 'revoke': print(json.dumps({'revoked': data.revoke(a.jti)})); return 0
    pem = data.public_pem()
    if a.out: Path(a.out).write_bytes(pem)
    else: sys.stdout.write(pem.decode())
    return 0


if __name__ == '__main__': sys.exit(main())
