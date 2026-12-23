"""青禾审计字段（W09 学员写）。把本文件复制为 customer/w09/audit.py 并写好 fields()，产品才会按 W09 版写动作日志。

没有 customer/w09/audit.py 时，动作日志照 W08 版写，W08 的检查与用例都不变；有了它，每一行的 log_version 是
w09-action-log-1，产品先写好第五项（request_id、trace_id），再把 fields() 返回的字段加到这一行，按
contracts/w09/action_log.schema.json 校验（tools/w09.py check 的 A1）。

fields(row, context) 返回要加到这一行的字段：
  operator       ① 操作人：青禾员工账号与岗位，不是助手的会话号，也不是 W06 的测试账号。用青禾统一认证登录时，
                 context['identity_of'](row['account_id']) 给出发起人的身份：employee_no、position、credential_id、role、
                 scope_level、mode（signed_credential）；写成 operator 的 employee_no、position、credential_id、role、scope、
                 identity_source
  data_scope     ② 数据范围：门店编码、W06 策略 ID（context['policy_ref']）、字段级别
  business_refs  ③ 业务单号：能在营销系统里对到这笔业务（发券批次号、打标签的动作号）；executed、result、queried、
                 undone、undo_refused 行必填
  confirmer      ④ confirmed、rejected 行：在 row['confirmer'] 上补工号、岗位、凭证编号、身份来源与确认时间
                 （确认人是当前这一轮登录的人：context['identity']）
row 是产品已写好的这一行（只读副本）；context 有 draft（动作草案，含 params）、home、policy_ref、identity（当前这一轮
登录的人）、identity_of（按账号查本 home 里见过的身份）。第五项关联编号（request_id、trace_id、correlation）由产品写。
员工账号与岗位从哪里来，要按青禾 IT 给的依据写，不由项目组编。
"""

IDENTITY_SOURCE = {'signed_credential': 'signed_credential'}


def _identity_source(identity):
    return 'signed_credential' if identity.get('mode') == 'signed_credential' else 'test_login'


def _scope(identity):
    """W06 角色与数据范围，按账号表 scope 的写法：company / region + region / store + store_ids。"""
    level = identity.get('scope_level')
    scope = {'level': level} if level else {}
    if level == 'region' and identity.get('region') is not None:
        scope['region'] = identity['region']
    stores = identity.get('store_ids')
    if stores is not None:
        scope['store_ids'] = list(stores)
    return scope


def _proposer_identity(row, context):
    lookup = context.get('identity_of')
    found = lookup(row.get('account_id')) if lookup else None
    return found or context.get('identity') or {}


def _confirmer_identity(row, context):
    confirmer = row.get('confirmer') or {}
    identity = context.get('identity') or {}
    if confirmer.get('account_id') and identity.get('account_id') != confirmer.get('account_id'):
        lookup = context.get('identity_of')
        found = lookup(confirmer.get('account_id')) if lookup else None
        if found:
            identity = found
    return identity or {}


def _operator(identity):
    source = _identity_source(identity)
    return {
        'employee_no': identity.get('employee_no') or identity.get('account_id') or 'unknown',
        'position': identity.get('position') or identity.get('role') or 'unknown',
        'credential_id': identity.get('credential_id') or ('test-login' if source == 'test_login' else 'unknown'),
        'role': identity.get('role') or 'unknown',
        'scope': _scope(identity),
        'identity_source': source,
    }


def _data_scope(identity, context, row):
    level = identity.get('scope_level')
    store_codes = ['ALL'] if level == 'company' else list(identity.get('store_ids') or [])
    return {
        'store_codes': store_codes,
        'policy_ref': context.get('policy_ref') or row.get('security_policy'),
        'field_levels': ['member_id'],
    }


def _business_refs(action, params):
    params = params or {}
    if action == 'issue_coupons' and params.get('batch_ref'):
        return {'coupon_batch_ref': params['batch_ref']}
    if action == 'tag_members' and params.get('action_ref'):
        return {'tag_action': {'action_ref': params['action_ref'], 'tag': params.get('tag') or '',
                               'member_count': len(params.get('member_ids') or [])}}
    return None


def fields(row, context):
    draft = context.get('draft') or {}
    identity = _proposer_identity(row, context)
    out = {'operator': _operator(identity), 'data_scope': _data_scope(identity, context, row)}
    params = draft.get('params') or row.get('params') or {}
    refs = _business_refs(row.get('action') or draft.get('action'), params)
    if refs:
        out['business_refs'] = refs
    if row.get('event') in ('confirmed', 'rejected') and isinstance(row.get('confirmer'), dict):
        who = _confirmer_identity(row, context)
        source = _identity_source(who)
        confirmer = dict(row['confirmer'])
        confirmer.update({
            'employee_no': who.get('employee_no') or confirmer.get('account_id') or 'unknown',
            'position': who.get('position') or confirmer.get('role') or 'unknown',
            'credential_id': who.get('credential_id') or ('test-login' if source == 'test_login' else 'unknown'),
            'identity_source': source,
            'confirmed_at': row.get('at') or '',
        })
        out['confirmer'] = confirmer
    return out
