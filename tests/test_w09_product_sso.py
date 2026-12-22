"""W09 sign-in through the simulated Qinghe single sign-on, end to end on free local ports (no model, no marketing system):
authorization code flow, state check, one-use codes, Ed25519 verification with the public key only, the student's position
mapping, revocation within the cache time, and production configuration turning the test-account login off."""
import json, threading, time, urllib.error, urllib.request
from pathlib import Path
from http.cookies import SimpleCookie
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from fde_product import web
from fde_product.w06.identity import ClaimsIdentity, Directory, IdentityError
from fde_product.w09 import credential as C, login, sso_mock

MAPPING = '''mapping_version: test-roles-1
positions:
  HQ-MKT-OPS: {role: hq_member_ops, scope: company}
  REG-MGR: {role: region_manager, scope: {region_from: org}}
  STORE-MGR: {role: store_manager, scope: {store_from: org}}
unmapped: deny
'''


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None


def directory():
    d = Directory.__new__(Directory); d.regions = {'华东': ['1203', '1204']}; d.known_stores = {'1203', '1204', '9895'}; return d


class Agent:
    customer_label = '青禾优选'   # every W06 agent has one; the page assumes it with a member service
    def __init__(self): self.member_service = SimpleNamespace(directory=directory()); self.calls = []
    def accounts_public(self): return [{'account_id': 'hq-ops-01', 'role_name': '总部会员运营', 'scope': '全公司'}]
    def run(self, text=None, session=None, action_mode=False, resume=None, time_choice=None, identity=None):
        self.calls.append(identity); return {'status': 'completed', 'session_id': session}


@pytest.fixture
def world(tmp_path, monkeypatch):
    original = C.RevokedList; monkeypatch.setattr(C, 'RevokedList', lambda url, ttl=None: original(url, ttl=0))   # see revocations at once in tests
    data = sso_mock.Data(tmp_path / 'sso'); sso = sso_mock.make_server(data, 0); threading.Thread(target=sso.serve_forever, daemon=True).start()
    root = tmp_path / 'engine'; (root / 'customer/w09').mkdir(parents=True); (root / 'customer/w09/position_roles.yaml').write_text(MAPPING, encoding='utf-8')
    (root / 'contracts/w09').mkdir(parents=True)
    (root / 'contracts/w09/position_roles.schema.json').write_bytes((Path(web.__file__).resolve().parents[2] / 'contracts/w09/position_roles.schema.json').read_bytes())
    sso_cfg = {'url': f'http://127.0.0.1:{sso.server_port}', 'public_key': str(tmp_path / 'sso/public.pem')}
    servers = []
    def product(production=False):
        agent = Agent(); s = web.make_server(agent, 0, deploy={'production': production, 'sso': sso_cfg}, root=root)
        threading.Thread(target=s.serve_forever, daemon=True).start(); servers.append(s); return agent, f'http://127.0.0.1:{s.server_port}'
    yield SimpleNamespace(data=data, product=product, sso=sso_cfg['url'])
    for s in servers + [sso]: s.shutdown()


def http(url, body=None, cookies='', form=False, headers=None):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    h = {'Cookie': cookies, **(headers or {})}
    data = None
    if body is not None:
        data = urlencode(body).encode() if form else json.dumps(body).encode()
        h['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    try: r = op.open(urllib.request.Request(url, data=data, headers=h, method='POST' if body is not None else 'GET'), timeout=10)
    except urllib.error.HTTPError as e: r = e
    return r.status if hasattr(r, 'status') else r.code, dict(r.headers), r.read()


def cookie(headers, name):
    c = SimpleCookie(headers.get('Set-Cookie', '')); return f'{name}={c[name].value}' if name in c else ''


def sign_in(world, base, employee='QH-E-10231', password='test-hq-ops', tamper_state=False):
    status, h, _ = http(base + '/auth/start'); assert status == 302
    state_cookie = cookie(h, 'fde_sso_state'); authorize = h['Location']; q = {k: v[0] for k, v in parse_qs(urlsplit(authorize).query).items()}
    assert http(authorize)[0] == 200
    status, h, _ = http(world.sso + '/authorize', {**q, 'employee_no': employee, 'password': password}, form=True)
    if status != 302: return status, None, None
    back = h['Location']
    if tamper_state: back = back.replace('state=', 'state=x')
    status, h, body = http(back, cookies=state_cookie)
    return status, cookie(h, 'fde_w06_login'), (back, state_cookie, body)


def run(base, login_cookie):
    port = urlsplit(base).port
    return http(base + '/api/run', {'text': '圈一下沉睡会员', 'session_id': 's1'}, cookies=login_cookie, headers={'X-FDE-Client': 'local-ui', 'Host': f'127.0.0.1:{port}'})


def test_sign_in_end_to_end_gives_the_mapped_identity(world):
    agent, base = world.product()
    status, login_cookie, _ = sign_in(world, base); assert status == 302 and login_cookie
    assert run(base, login_cookie)[0] == 200
    who = agent.calls[-1]
    assert isinstance(who, ClaimsIdentity) and who['employee_no'] == 'QH-E-10231' and who['role'] == 'hq_member_ops' and who['scope_level'] == 'company'
    assert who['account_id'] == 'sso:QH-E-10231' and who['mode'] == 'signed_credential'
    issued = [json.loads(l) for l in (world.data.dir / 'issued.jsonl').read_text().splitlines()]
    assert issued[-1]['jti'] == who['credential_id'] and issued[-1]['exp'] - issued[-1]['iat'] == C.VALIDITY_SECONDS
    me = json.loads(http(base + '/api/me', cookies=login_cookie)[2]); assert me['employee_no'] == 'QH-E-10231'


def test_store_manager_scope_comes_from_the_credential_org(world):
    agent, base = world.product(); _, c, _ = sign_in(world, base, 'QH-E-20877', 'test-store'); run(base, c)
    assert agent.calls[-1]['store_ids'] == ['1203'] and agent.calls[-1]['scope_level'] == 'store'


def test_state_mismatch_and_code_replay_are_refused(world):
    _, base = world.product()
    status, c, (_, _, body) = sign_in(world, base, tamper_state=True); assert status == 403 and not c and 'STATE_MISMATCH' in body.decode()
    status, c, (back, state_cookie, _) = sign_in(world, base); assert status == 302
    status, _, body = http(back, cookies=state_cookie); assert status == 403 and 'CODE_INVALID' in body.decode()   # the code was used once


def test_unmapped_position_and_inactive_staff_cannot_sign_in(world):
    _, base = world.product()
    status, c, (_, _, body) = sign_in(world, base, 'QH-E-50012', 'test-finance'); assert status == 403 and 'POSITION_UNMAPPED' in body.decode() and not c
    assert sign_in(world, base, 'QH-E-10099', 'test-left')[0] == 200          # the sign-on page itself says the account is off


def test_revoked_credential_ends_the_session(world):
    agent, base = world.product(); _, c, _ = sign_in(world, base); assert run(base, c)[0] == 200
    world.data.revoke(agent.calls[-1]['credential_id'])
    status, _, body = run(base, c); assert status == 409 and json.loads(body)['error'] == 'IDENTITY_REQUIRED'


def test_production_turns_the_test_login_off(world):
    _, base = world.product(production=True); port = urlsplit(base).port
    assert http(base + '/api/accounts')[0] == 404
    status, _, body = http(base + '/api/login', {'account_id': 'hq-ops-01'}, headers={'X-FDE-Client': 'local-ui', 'Host': f'127.0.0.1:{port}'})
    assert status == 403 and json.loads(body)['error'] == 'TEST_LOGIN_DISABLED'
    page = http(base + '/')[2].decode(); assert 'id="sso-signin"' in page and 'id="account"' not in page
    status, _, body = run(base, ''); assert status == 409 and json.loads(body) == {'error': 'IDENTITY_REQUIRED', 'message': '请先用青禾账号登录，再提问。'}   # not the test-account wording
    _, dev = world.product(production=False); assert http(dev + '/api/accounts')[0] == 200 and 'id="account"' in http(dev + '/')[2].decode()
    assert json.loads(run(dev, '')[2])['message'] == '请先选择测试账号登录，再提问。'   # development keeps the W06 wording


def test_credentials_that_fail_verification(world, tmp_path):
    key = C.load_public((world.data.dir / 'public.pem').read_bytes()); person = world.data.staff['QH-E-10231']
    ok, _ = world.data.issue(person); assert C.verify(ok, key)['sub'] == 'QH-E-10231'
    for token, code in [(world.data.issue(person, expired=True)[0], 'CREDENTIAL_EXPIRED'), (world.data.issue(person, key=C.generate_key(), record=False)[0], 'CREDENTIAL_SIGNATURE_INVALID'),
                        ('not.a.token', 'CREDENTIAL_MALFORMED')]:
        with pytest.raises(C.CredentialError) as e: C.verify(token, key)
        assert e.value.code == code
    claims = C.verify(ok, key)
    with pytest.raises(C.CredentialError) as e: C.verify(ok, key, revoked={claims['jti']})
    assert e.value.code == 'CREDENTIAL_REVOKED'


def test_mapping_must_deny_unmapped_and_use_known_roles(tmp_path):
    root = tmp_path; (root / 'customer/w09').mkdir(parents=True)
    for text, code in [('mapping_version: x\npositions: {}\nunmapped: allow\n', 'POSITION_MAPPING_INVALID'),
                       ('mapping_version: x\npositions: {HQ-X: {role: admin, scope: company}}\nunmapped: deny\n', 'POSITION_MAPPING_INVALID')]:
        (root / 'customer/w09/position_roles.yaml').write_text(text, encoding='utf-8')
        with pytest.raises(login.LoginError) as e: login.load_mapping(root)
        assert e.value.code.startswith(code)
    with pytest.raises(IdentityError) as e: directory().resolve_claims({'sub': 'X', 'position': 'STORE-MGR', 'org': '0000', 'jti': 'j', 'exp': time.time() + 9}, __import__('yaml').safe_load(MAPPING))
    assert e.value.code == 'CREDENTIAL_ORG_UNKNOWN'


def test_owner_of_a_signed_session_is_found_again_by_account_id():
    """W08 continues a turn as the session's owner after someone else's confirmation, by account id. A signed owner
    (sso:<employee number>) is found again while the credential is unexpired; an unknown or expired one is refused."""
    d = directory(); mapping = __import__('yaml').safe_load(MAPPING); revoked = set(); d.revocation_check = lambda: revoked
    claims = {'sub': 'QH-E-10231', 'position': 'HQ-MKT-OPS', 'org': 'HQ', 'jti': 'j1', 'exp': time.time() + 60}
    me = d.resolve(d.resolve_claims(claims, mapping))
    assert d.resolve('sso:QH-E-10231') == me and me['mode'] == 'signed_credential'
    with pytest.raises(IdentityError) as e: d.resolve('sso:QH-E-99999')
    assert e.value.code == 'SIGNED_IDENTITY_UNKNOWN'
    d.resolve(d.resolve_claims({**claims, 'sub': 'QH-E-10232', 'jti': 'j2', 'exp': time.time() - 1}, mapping))
    with pytest.raises(IdentityError) as e: d.resolve('sso:QH-E-10232')
    assert e.value.code == 'CREDENTIAL_EXPIRED'
    revoked.add('j1')                                          # taken back before the confirmation: the owner's turn is refused
    with pytest.raises(IdentityError) as e: d.resolve('sso:QH-E-10231')
    assert e.value.code == 'CREDENTIAL_REVOKED'
    d.revocation_check = None                                  # no revocation source: refused, not trusted
    with pytest.raises(IdentityError) as e: d.resolve('sso:QH-E-10231')
    assert e.value.code == 'REVOCATION_CHECK_UNAVAILABLE'


def test_restart_forgets_signed_owners_and_the_page_says_what_to_do():
    """Signed identities live in the process only. After a restart the owner's account id is unknown until the owner signs
    in again; the waiting draft is kept. The page's message says so."""
    d = directory(); d.revocation_check = lambda: set()
    with pytest.raises(IdentityError) as e: d.resolve('sso:QH-E-10231')
    assert e.value.code == 'SIGNED_IDENTITY_UNKNOWN'
    for code in ('SIGNED_IDENTITY_UNKNOWN', 'CREDENTIAL_REVOKED', 'CREDENTIAL_EXPIRED', 'REVOCATION_CHECK_UNAVAILABLE'):
        assert '没有执行' in web.PAGE_MESSAGES[code] or '不能执行' in web.PAGE_MESSAGES[code]


def test_model_sees_role_and_scope_not_the_employee_number():
    """What reaches a model request: role@scope for a signed identity, the account id for a W06 test account."""
    from fde_product.w06.identity import model_account
    d = directory(); mapping = __import__('yaml').safe_load(MAPPING); exp = time.time() + 60
    store = d.resolve_claims({'sub': 'QH-E-20877', 'position': 'STORE-MGR', 'org': '1203', 'jti': 'a', 'exp': exp}, mapping)
    region = d.resolve_claims({'sub': 'QH-E-30101', 'position': 'REG-MGR', 'org': '华东', 'jti': 'b', 'exp': exp}, mapping)
    hq = d.resolve_claims({'sub': 'QH-E-10231', 'position': 'HQ-MKT-OPS', 'org': 'HQ', 'jti': 'c', 'exp': exp}, mapping)
    assert [model_account(x) for x in (store, region, hq)] == ['store_manager@1203', 'region_manager@华东', 'hq_member_ops@company']
    assert all('QH-E-' not in model_account(x) for x in (store, region, hq)) and store['account_id'] == 'sso:QH-E-20877'
    assert model_account({'account_id': 'store-1203-01'}) == 'store-1203-01'


def test_account_note_in_model_requests_never_carries_the_employee_number(tmp_path):
    """The W06 account note ends every Agent request's system message; for a signed identity it names the role and the
    stores, never the employee number or the sso: account id."""
    import duckdb
    from fde_product.w06.agent import EgressGuard
    from fde_product.w06.policy import AllowAll
    from fde_product.w06.recording import RecordingModel
    con = duckdb.connect(str(tmp_path / 'data.duckdb'))
    con.execute('create table raw_stores(store_id varchar, region varchar, store_name varchar)')
    con.executemany('insert into raw_stores values (?,?,?)', [('1203', '华东', '上海豫园邻里店'), ('1204', '华东', 'b')]); con.close()
    accounts = tmp_path / 'accounts.json'
    accounts.write_text(json.dumps({'version': 't', 'accounts': [{'account_id': 'hq-ops-01', 'role': 'hq_member_ops', 'scope': {'level': 'company'}}]}))
    d = Directory(accounts, tmp_path); mapping = __import__('yaml').safe_load(MAPPING); exp = time.time() + 60
    signed = [d.resolve_claims({'sub': f'QH-E-2087{i}', 'position': p, 'org': o, 'jti': f'j{i}', 'exp': exp}, mapping)
              for i, (p, o) in enumerate([('STORE-MGR', '1203'), ('REG-MGR', '华东'), ('HQ-MKT-OPS', 'HQ')])]
    for i, who in enumerate(signed):
        out = tmp_path / f'rec{i}'; out.mkdir(); guard = EgressGuard(RecordingModel(out))
        guard.agent = SimpleNamespace(current_identity=who, current_session='s',
                                      member_service=SimpleNamespace(directory=d, policy_for=lambda identity: AllowAll()))
        guard.complete([{'role': 'system', 'content': 'x'}, {'role': 'user', 'content': '本店沉睡会员'}], [{'type': 'function'}])
        sent = next(out.glob('*.json')).read_text()   # the whole recorded request body, not only the system message
        sent = sent + json.dumps(json.loads(sent), ensure_ascii=False)
        assert '【当前账号】' in sent and 'QH-E-' not in sent and 'sso:' not in sent
    assert '1203 上海豫园邻里店' in d.account_note(signed[0])
