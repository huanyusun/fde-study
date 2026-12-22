"""W09 sign-in through the (simulated) Qinghe single sign-on, for the product page. No model request.

customer/w09/deploy.yaml (the release configuration; no file = development):
  production: true | false        true: the W06 test-account login is off (/api/accounts 404, /api/login 403
                                  TEST_LOGIN_DISABLED, no account picker on the page); sign-in only through the sign-on
  sso:
    url: http://127.0.0.1:8790     the sign-on service
    public_key: customer/w09/sso_public_key.pem   exported from the service; the assistant holds nothing else
customer/w09/position_roles.yaml (written by the student): position code -> W06 role and scope (company,
{region_from: org}, {store_from: org}); unmapped: deny is the only allowed value.
"""
import json, secrets, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlencode

from . import credential as C

MAPPING_VERSION_KEY = 'mapping_version'


class LoginError(Exception):
    def __init__(self, code): super().__init__(code); self.code = code


def load_yaml(path):
    import yaml
    p = Path(path)
    if not p.is_file(): return None
    try: data = yaml.safe_load(p.read_text(encoding='utf-8')) or {}
    except yaml.YAMLError: raise LoginError('CONFIG_UNREADABLE:' + p.name) from None
    if not isinstance(data, dict): raise LoginError('CONFIG_UNREADABLE:' + p.name)
    return data


def load_deploy(root):
    return load_yaml(Path(root) / 'customer/w09/deploy.yaml') or {'production': False}


def load_mapping(root):
    m = load_yaml(Path(root) / 'customer/w09/position_roles.yaml')
    if m is None: raise LoginError('POSITION_MAPPING_MISSING')
    from jsonschema import Draft202012Validator
    schema = json.loads((Path(__file__).resolve().parents[3] / 'contracts/w09/position_roles.schema.json').read_text(encoding='utf-8'))
    for e in Draft202012Validator(schema).iter_errors(m): raise LoginError('POSITION_MAPPING_INVALID:' + ('/'.join(map(str, e.absolute_path)) or e.validator))
    return m


class SignOn:
    def __init__(self, root, deploy):
        sso = deploy.get('sso') or {}
        if not sso.get('url') or not sso.get('public_key'): raise LoginError('SSO_NOT_CONFIGURED')
        self.root, self.url = Path(root), sso['url'].rstrip('/')
        key = Path(sso['public_key']); key = key if key.is_absolute() else self.root / key
        if not key.is_file(): raise LoginError('SSO_PUBLIC_KEY_MISSING')
        self.public_key = C.load_public(key.read_bytes()); self.revoked = C.RevokedList(self.url)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    @staticmethod
    def new_state(): return secrets.token_urlsafe(24)
    def authorize_url(self, redirect_uri, state):
        return self.url + '/authorize?' + urlencode({'client_id': C.AUDIENCE, 'redirect_uri': redirect_uri, 'state': state})
    def exchange(self, code, redirect_uri):
        """The authorization code for a credential, back channel; then the credential is verified like any other."""
        body = json.dumps({'code': code, 'client_id': C.AUDIENCE, 'redirect_uri': redirect_uri}).encode()
        req = urllib.request.Request(self.url + '/token', data=body, headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with self.opener.open(req, timeout=10) as r: token = json.loads(r.read())['credential']
        except urllib.error.HTTPError: raise LoginError('CODE_INVALID') from None
        except (OSError, ValueError, KeyError): raise LoginError('SSO_UNAVAILABLE') from None
        return self.verify(token)
    def verify(self, token):
        try: return C.verify(token, self.public_key, revoked=self.revoked.get())
        except C.CredentialError as e: raise LoginError(e.code) from None
    def still_valid(self, identity):
        """For every request after sign-in: not expired, not revoked (the revoked list is at most 30 s old)."""
        if time.time() > identity.get('expires_at', 0): return False
        try: return identity.get('credential_id') not in self.revoked.get()
        except C.CredentialError: return False


def probe(root, home, data_dir, out, valid='QH-E-10231', unmapped='QH-E-50012'):
    """Four credentials through the same verification and position mapping the page uses: valid, expired, signed with
    another key, an unmapped position. The sign-on service runs in this process on a free port. Writes out (JSON) and
    returns it; release_readiness security_and_permission cites it (checker R2)."""
    import hashlib, threading
    from . import sso_mock
    from ..w06.runtime import SecureMemberService
    data = sso_mock.Data(data_dir); server = sso_mock.make_server(data, 0); threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f'http://127.0.0.1:{server.server_port}'
        signon = SignOn(root, {'sso': {'url': url, 'public_key': str(Path(data_dir) / 'public.pem')}})
        directory = SecureMemberService(Path(home) / 'member-binding.json').directory; mapping = load_mapping(root)
        cases = [('valid', data.issue(data.staff[valid])[0]), ('expired', data.issue(data.staff[valid], expired=True)[0]),
                 ('wrong_key', data.issue(data.staff[valid], key=C.generate_key(), record=False)[0]), ('unmapped_position', data.issue(data.staff[unmapped])[0])]
        checks = []
        for name, token in cases:
            try:
                who = directory.resolve_claims(signon.verify(token), mapping)
                checks.append({'case': name, 'accepted': True, 'code': None, 'role': who['role'], 'scope_level': who['scope_level']})
            except LoginError as e: checks.append({'case': name, 'accepted': False, 'code': e.code})
            except ValueError as e: checks.append({'case': name, 'accepted': False, 'code': getattr(e, 'code', type(e).__name__)})
    finally:
        server.shutdown()
    mfile = Path(root) / 'customer/w09/position_roles.yaml'
    result = {'version': 'w09-login-checks-1', 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'position_roles_sha256': hashlib.sha256(mfile.read_bytes()).hexdigest(),
              'mapping_version': mapping.get(MAPPING_VERSION_KEY), 'checks': checks}
    Path(out).parent.mkdir(parents=True, exist_ok=True); Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return result
