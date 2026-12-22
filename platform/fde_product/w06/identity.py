"""Who is asking: accounts come from the customer's account table, never from a request body or the model.

An identity is a plain dict so that it can live in graph state and checkpoints. Store sets for a region are read
from the W04 cleaned store table (raw_stores.region, codes already trimmed); reading the raw CSV instead loses
stores whose codes carry spaces.
"""
import json, os
from pathlib import Path

ROLES = ('hq_member_ops', 'region_manager', 'store_manager', 'executive')
LEVELS = ('company', 'region', 'store')
DEFAULT_ACCOUNT = 'hq-ops-01'
# Regression switch: only when set to 1 may a call without an account run as hq-ops-01 under the allow-all policy.
REGRESSION_SWITCH = 'FDE_W06_REGRESSION_DEFAULT_IDENTITY'

class IdentityError(ValueError):
    def __init__(self, code): super().__init__(code); self.code = code

def regression_mode(): return os.environ.get(REGRESSION_SWITCH) == '1'

def load_accounts(path):
    data = json.loads(Path(path).read_text())
    accounts = {}
    for a in data['accounts']:
        scope = a['scope']
        if a['role'] not in ROLES or scope.get('level') not in LEVELS: raise IdentityError('ACCOUNT_TABLE_INVALID')
        if scope['level'] == 'region' and not scope.get('region'): raise IdentityError('ACCOUNT_TABLE_INVALID')
        if scope['level'] == 'store' and not scope.get('store_ids'): raise IdentityError('ACCOUNT_TABLE_INVALID')
        if a['account_id'] in accounts: raise IdentityError('ACCOUNT_TABLE_INVALID')
        accounts[a['account_id']] = a
    return data.get('version'), accounts

def store_rows(project):
    """(store_id, region, store_name) from the W04 cleaned store table; store_name may be empty."""
    import duckdb
    con = duckdb.connect(str(Path(project) / 'data.duckdb'), read_only=True)
    try: return con.execute('select store_id, region, store_name from raw_stores').fetchall()
    finally: con.close()

def stores_by_region(project, rows=None):
    regions = {}
    for store, region, *_ in (rows if rows is not None else store_rows(project)): regions.setdefault(region, set()).add(store)
    return {k: sorted(v) for k, v in regions.items()}

def model_account(identity):
    """The account as the model may see it. A W06 test account is shown as it is (unchanged since W06). A signed
    identity is shown as role@scope (store_manager@1203, region_manager@华东, hq_member_ops@company): the model can tell
    the store or region, and no employee number, name or credential id reaches a model request. Audit and action logs keep
    the real account id (sso:<employee number>). Every model-facing stamp goes through here."""
    return identity.get('model_account') or identity['account_id']


class ClaimsIdentity(dict):
    """An identity resolved from a verified sign-on credential. Only Directory.resolve_claims makes one; a dict from a
    request body is never one, so resolve() never takes a body's word for who is asking."""


class Directory:
    """Account table plus the store sets it implies; resolve() is the only way to obtain an identity."""
    def __init__(self, accounts_path, project):
        self.path = Path(accounts_path); self.version, self.accounts = load_accounts(self.path)
        rows = store_rows(project)
        self.regions = stores_by_region(project, rows); self.known_stores = {s for v in self.regions.values() for s in v}
        # Store names for the model: the account note names the account's stores, and a store name the user typed is
        # matched to its code. Names are not unique (W04: same-name stores, meaning not confirmed by the customer).
        self.store_names = {s: (n or '').strip() for s, _, n in rows}; self.store_region = {s: r for s, r, _ in rows}
        self.stores_named = {}
        for s, n in self.store_names.items():
            if n: self.stores_named.setdefault(n, []).append(s)
        for a in self.accounts.values():
            s = a['scope']
            if s['level'] == 'region' and s['region'] not in self.regions: raise IdentityError('ACCOUNT_REGION_UNKNOWN')
            if s['level'] == 'store' and set(s['store_ids']) - self.known_stores: raise IdentityError('ACCOUNT_STORE_UNKNOWN')

    def resolve(self, account_id):
        """account_id None: allowed only under the regression switch, as hq-ops-01 with the allow-all policy.
        W09: a ClaimsIdentity (made only by resolve_claims from a verified sign-on credential) is returned as it is, and
        remembered by its account id (sso:<employee number>), so a turn the product continues as the session's owner after
        someone else's confirmation (W08) finds the owner again: only while the credential is unexpired and not revoked
        (revocation_check, the same cached revoked list the page checks on every request; none set = refused). The memory is
        this process's only: after a restart the owner signs in once more and the waiting draft can be confirmed again."""
        if isinstance(account_id, ClaimsIdentity):
            self.signed_identities()[account_id['account_id']] = dict(account_id); return dict(account_id)
        if isinstance(account_id, str) and account_id.startswith('sso:'):
            import time
            known = self.signed_identities().get(account_id)
            if known is None: raise IdentityError('SIGNED_IDENTITY_UNKNOWN')
            if time.time() > known.get('expires_at', 0): raise IdentityError('CREDENTIAL_EXPIRED')
            check = getattr(self, 'revocation_check', None)
            if check is None: raise IdentityError('REVOCATION_CHECK_UNAVAILABLE')
            try: revoked = check()
            except Exception: raise IdentityError('REVOCATION_CHECK_UNAVAILABLE') from None
            if known.get('credential_id') in revoked: raise IdentityError('CREDENTIAL_REVOKED')
            return dict(known)
        mode = 'account'
        if account_id is None:
            if not regression_mode(): raise IdentityError('IDENTITY_REQUIRED')
            account_id, mode = DEFAULT_ACCOUNT, 'regression_default'
        if not isinstance(account_id, str) or account_id not in self.accounts: raise IdentityError('ACCOUNT_UNKNOWN')
        a = self.accounts[account_id]; s = a['scope']
        stores = None if s['level'] == 'company' else self.regions[s['region']] if s['level'] == 'region' else sorted(s['store_ids'])
        return {'account_id': account_id, 'role': a['role'], 'role_name': a.get('role_name'), 'scope_level': s['level'],
                'region': s.get('region'), 'store_ids': stores, 'accounts_version': self.version, 'mode': mode}

    def signed_identities(self):
        if getattr(self, '_signed', None) is None: self._signed = {}
        return self._signed

    def resolve_claims(self, claims, mapping):
        """W09: the identity behind a verified sign-on credential. mapping is the customer's position table
        (customer/w09/position_roles.yaml, fde_product.w09.login.load_mapping): position -> role and how the scope follows
        from the credential's org. An unmapped position, an unknown role, or an org that is not a known region or store is
        refused. The identity has the same shape as resolve()'s, plus employee_no, position, credential_id."""
        entry = (mapping.get('positions') or {}).get(claims.get('position'))
        if entry is None: raise IdentityError('POSITION_UNMAPPED')
        role, scope, org = entry.get('role'), entry.get('scope'), claims.get('org')
        if role not in ROLES: raise IdentityError('POSITION_ROLE_INVALID')
        if scope == 'company': level, region, stores = 'company', None, None
        elif scope == {'region_from': 'org'}:
            if org not in self.regions: raise IdentityError('CREDENTIAL_ORG_UNKNOWN')
            level, region, stores = 'region', org, self.regions[org]
        elif scope == {'store_from': 'org'}:
            if org not in self.known_stores: raise IdentityError('CREDENTIAL_ORG_UNKNOWN')
            level, region, stores = 'store', None, [org]
        else: raise IdentityError('POSITION_SCOPE_INVALID')
        label = {'company': 'company', 'region': region, 'store': ','.join(stores or [])}[level]
        return ClaimsIdentity({'account_id': 'sso:' + claims['sub'], 'model_account': f'{role}@{label}', 'role': role, 'role_name': entry.get('role_name') or role, 'scope_level': level,
                               'region': region, 'store_ids': stores, 'accounts_version': mapping.get('mapping_version'), 'mode': 'signed_credential',
                               'employee_no': claims['sub'], 'position': claims['position'], 'credential_id': claims['jti'], 'expires_at': claims['exp']})

    def match_store(self, value, identity):
        """A store_id value as the model filled it. Returns (code, None) when it is a known code or names exactly one store
        (or exactly one of the same-name stores inside the account's scope); (None, candidates) when the name is shared by
        several stores; (value, None) unchanged when it is neither, so the usual STORE_NOT_FOUND applies."""
        if not isinstance(value, str) or value in self.known_stores: return value, None
        found = sorted(self.stores_named.get(value.strip(), []))
        if len(found) == 1: return found[0], None
        if not found: return value, None
        scope = identity.get('store_ids') if isinstance(identity, dict) else None
        inside = [s for s in found if scope is None or s in scope]
        if scope is not None and len(inside) == 1: return inside[0], None
        return None, [{'store_id': s, 'store_name': self.store_names[s], 'region': self.store_region.get(s)} for s in (inside or found)]

    def account_note(self, identity):
        """One line for the system message of every model request: who is asking and which stores the account covers."""
        who = identity.get('role_name') or identity.get('role'); stores = identity.get('store_ids')
        rule = '会员圈选的门店参数填门店编号；用户只说店名时可以照填店名，程序会换成编号，同名门店会请用户指定。'
        if stores is None: return f'【当前账号】{who}，范围是全公司。' + rule
        if identity.get('scope_level') == 'region':
            return f"【当前账号】{who}，管辖{identity.get('region')}大区 {len(stores)} 家门店；不填门店即按本账号范围查询。" + rule
        named = '、'.join(f"{s} {self.store_names.get(s) or ''}".strip() for s in stores)
        return f'【当前账号】{who}，管辖门店：{named}；用户说「本店」时不填门店即按本账号范围查询。' + rule

    def public(self):
        """Account list for a local login page: ids, role names and scope labels only."""
        return [{'account_id': k, 'role_name': a.get('role_name', a['role']), 'scope': a['scope'].get('region') or ','.join(a['scope'].get('store_ids', [])) or '全公司'} for k, a in self.accounts.items()]
