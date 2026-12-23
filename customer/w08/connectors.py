"""青禾的动作连接器：发券、打运营标签，走青禾营销系统的 HTTP 接口（docs/w08/marketing_api.md）。

两个 Agent 工具：issue_coupons（发券）、tag_members（打运营标签）。地址、技术账号凭据和超时从环境变量
FDE_W08_MARKETING_URL、FDE_W08_MARKETING_TOKEN、FDE_W08_MARKETING_TIMEOUT 读，只连本机，不写死。

约定：
  prepare   把模型给的参数变成要发出的确切请求，并用程序排除不该动的会员（账号范围外；发券另排除联系限制
            在案/待核的会员），业务号由参数摘要决定，同一意图同一业务号。
  execute   带幂等键发一次；超时、连接中断、5 开头响应写 unknown，不重发。
  query     按业务号问营销系统；查不到写 unknown，不写 failed。
  undo      按接口规定逐张/逐条撤销；能不能撤看现在的状态；撤不了的写明原因和去向。
"""
import json, os, urllib.error, urllib.request
from fde_product.w08.runtime import ActionSpec, digest
from fde_product.w09_observe import outbound

MEMBER_FORMAT_ERROR = '会员编号格式不对'
SCOPE_ERROR = '不在当前登录账号的会员范围内'
SMS_BLOCKED = '营销联系限制在案（勿扰），不该发券'
SMS_UNKNOWN = '联系限制状态待核，先核实再发券'


def _marketing():
    return {'url': os.environ.get('FDE_W08_MARKETING_URL', '').rstrip('/'),
            'token': os.environ.get('FDE_W08_MARKETING_TOKEN', ''),
            'timeout': float(os.environ.get('FDE_W08_MARKETING_TIMEOUT', '5'))}


def _request(method, path, body=None, key=None):
    m = _marketing()
    with outbound(method, path) as out:
        headers = {'Authorization': 'Bearer ' + m['token'], 'Content-Type': 'application/json'}
        if key:
            headers['Idempotency-Key'] = key
        headers.update(out.headers)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(m['url'] + path, data=data, headers=headers, method=method)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        status, payload, resp_headers = None, {}, {}
        try:
            with opener.open(req, timeout=m['timeout']) as r:
                status, payload, resp_headers = r.status, json.loads(r.read().decode()), dict(r.headers)
        except urllib.error.HTTPError as e:
            try: payload = json.loads(e.read().decode())
            except Exception: payload = {}
            status, resp_headers = e.code, dict(e.headers or {})
        except (urllib.error.URLError, TimeoutError, OSError):
            status, payload, resp_headers = None, {}, {}
        out.status(status, payload.get('code') if isinstance(payload, dict) else None)
        return status, payload, resp_headers


def _templates(ctx):
    status, body, _ = _request('GET', '/v1/coupon-templates')
    if status != 200:
        return None, 'MARKETING_UNAVAILABLE' if status is None else f'MARKETING_HTTP_{status}'
    return {t['template_id']: t for t in body.get('templates', [])}, None


def _excluded_members(ctx, check_contact):
    """排除不该动的会员：账号范围外一律排除；check_contact 时联系限制在案或待核的也排除（发券是触达）。"""
    limits, who = ctx['limits'], ctx['identity']
    ref = limits.get('reference_date', '2026-09-01')
    service = ctx['member_service']
    cache = {}
    def check(member_id):
        if member_id not in cache:
            r = service.call('get_member', {'member_id': member_id, 'channel': 'sms', 'reference_date': ref}, who)
            reason = None
            if r.get('status') == 'error':
                reason = SCOPE_ERROR if r.get('code') == 'SCOPE_DENIED' else '会员信息查询失败（' + str(r.get('code')) + '），先核实'
            elif check_contact:
                state = ((r.get('policy') or {}).get('channels') or {}).get('sms')
                reason = SMS_BLOCKED if state == 'blocked' else SMS_UNKNOWN if state != 'no_known_restriction' else None
            cache[member_id] = reason
        return cache[member_id]
    return check


def _pick_members(args, ctx, check_contact):
    """按参数里的名单逐人排除，返回 (保留, 排除)。名单为空或格式不对时返回错误。"""
    members = args.get('member_ids')
    if not isinstance(members, list) or not members:
        return None, '缺少要操作的会员名单 member_ids（先圈选，再把名单传给这个工具）'
    check = _excluded_members(ctx, check_contact)
    kept, excluded = [], []
    for m in members:
        if not isinstance(m, str) or len(m) != 25 or not m.startswith('U'):
            excluded.append({'member_id': m, 'reason': MEMBER_FORMAT_ERROR}); continue
        reason = check(m)
        (kept if reason is None else excluded).append(m if reason is None else {'member_id': m, 'reason': reason})
    kept = list(dict.fromkeys(kept))
    return kept, excluded


def prepare_coupons(args, ctx):
    templates, err = _templates(ctx)
    if err: return {'status': 'error', 'code': err, 'reason': '营销系统取券模板失败（' + err + '），稍后再试'}
    missing = [k for k in ('template_id', 'member_ids') if not args.get(k)]
    if missing:
        return {'status': 'error', 'code': 'PARAMETERS_MISSING',
                'reason': '缺少必需参数：' + '、'.join(missing) + '；现有券模板可先查，或向使用者确认用哪张'}
    kept, excluded = _pick_members(args, ctx, check_contact=True)
    if kept is None:
        return {'status': 'error', 'code': 'PARAMETERS_MISSING', 'reason': '缺少要操作的会员名单 member_ids（先圈选，再把名单传给这个工具）'}
    if not kept:
        return {'status': 'error', 'code': 'NO_EXECUTABLE_MEMBERS',
                'reason': '名单里没有可执行的会员：' + '；'.join(f"{x['member_id']}（{x['reason']}）" for x in excluded)}
    template = templates.get(args['template_id'])
    params = {'batch_ref': 'QH-B-' + digest({'intent': 'issue_coupons', 'template_id': args['template_id'], 'member_ids': sorted(kept)})[:16].upper(),
              'template_id': args['template_id'], 'member_ids': kept,
              'face_value_cents': (template or {}).get('face_value_cents')}
    face = (template or {}).get('face_value_cents')
    facts = {'member_count': len(kept), 'excluded': excluded,
             'template_name': (template or {}).get('name'), 'face_value_cents': face,
             'estimated_total_cents': face * len(kept) if isinstance(face, int) else None}
    return {'status': 'ok', 'params': params, 'facts': facts}


def _counts(body):
    return {'requested': body.get('requested'), 'issued': body.get('issued'), 'failed': body.get('failed')}


def _issue_outcome(body, params=None):
    status = body.get('status')
    outcome = {'completed': 'applied', 'partial': 'partial', 'failed': 'failed'}.get(status)
    if outcome is None: return None
    # 结果行自带 template_id/面额：确认策略按业务号记账的依据（新旧日志形态都可靠读取）
    return {'outcome': outcome, 'batch_ref': body.get('batch_ref'), 'template_id': (params or {}).get('template_id'),
            'face_value_cents': (params or {}).get('face_value_cents'), **_counts(body), 'budget': body.get('budget')}


def execute_coupons(params, key, ctx):
    status, body, _ = _request('POST', '/v1/coupon-batches', params, key=key)
    if status is None:
        return {'outcome': 'unknown', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'requested': len(params['member_ids']), 'issued': 0, 'failed': 0,
                'reason': '请求没有得到回应，不知道生效没有；只能按业务号查询，不重发'}
    if 500 <= status <= 599:
        return {'outcome': 'unknown', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'requested': len(params['member_ids']), 'issued': 0, 'failed': 0,
                'reason': f'营销系统返回 {status}，结果未知；按业务号查询'}
    if status == 409:
        return query_coupons(params, key, ctx)
    if status != 200:
        code = body.get('code')
        return {'outcome': 'refused_by_system', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'code': code,
                'reason': {'TEMPLATE_UNKNOWN': '券模板编号营销系统不认',
                           'MEMBER_IDS_INVALID': '会员编号营销系统校验不过',
                           'BATCH_LIMIT_EXCEEDED': f"超过营销系统单批人数上限（{body.get('limit')}）",
                           'BUDGET_EXCEEDED': f"超过营销系统本月预算，需要 {body.get('needed_cents')} 分，当前已用见 budget"}.get(code, f'营销系统拒绝（{code}）'),
                **_counts({'requested': len(params['member_ids']), 'issued': 0, 'failed': len(params['member_ids'])})}
    return _issue_outcome(body, params)


def query_coupons(params, key, ctx):
    status, body, _ = _request('GET', '/v1/coupon-batches/' + params['batch_ref'])
    if status == 404:
        return {'outcome': 'unknown', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'requested': len(params['member_ids']), 'issued': 0, 'failed': 0,
                'reason': '营销系统查不到这个业务号；查不到不等于没发出，隔一段时间再查或转人工'}
    if status is None or status >= 500:
        return {'outcome': 'unknown', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'requested': len(params['member_ids']), 'issued': 0, 'failed': 0,
                'reason': '查询没有得到可用回应，稍后再查'}
    if status != 200:
        return {'outcome': 'unknown', 'batch_ref': params['batch_ref'], 'template_id': params.get('template_id'),
                'face_value_cents': params.get('face_value_cents'), 'requested': len(params['member_ids']), 'issued': 0, 'failed': 0,
                'reason': f'查询返回 {status}，按业务号再核对'}
    return _issue_outcome(body, params)


def undo_coupons(params, result, ctx):
    status, body, _ = _request('GET', '/v1/coupon-batches/' + params['batch_ref'])
    if status != 200:
        return {'outcome': 'unknown', 'reason': '撤销前查这批券没有查到，先按业务号核对再试'}
    revoked, redeemed, failed = [], [], []
    for item in body.get('items', []):
        cid, state = item.get('coupon_id'), item.get('coupon_status')
        if not cid or state == 'revoked': continue
        if state == 'redeemed':
            redeemed.append(cid); continue
        s, b, _ = _request('POST', f'/v1/coupons/{cid}/revoke', {})
        if s == 200: revoked.append(cid)
        elif s == 409 and (b or {}).get('code') == 'COUPON_REDEEMED': redeemed.append(cid)
        elif s is None: failed.append({'coupon_id': cid, 'reason': '撤销请求没有回应，结果未知，不能当作已撤销'})
        else: failed.append({'coupon_id': cid, 'reason': f"撤销被拒（{(b or {}).get('code')}）"})
    note = None
    if redeemed:
        note = (f"{len(redeemed)} 张券已核销，接口撤不了（409 COUPON_REDEEMED）。按沈总确认的口径不追回、计运营损耗、复盘原因"
                f"（W08 访谈 MSG-08232）；额外补偿与责任分担待批，转业务授权人（沈总）处理。")
    if failed:
        note = (note + ' ' if note else '') + f"{len(failed)} 张撤销结果未知或被拒：逐张核对后转老周/IT。"
    if redeemed or failed:
        return {'outcome': 'partial', 'revoked': revoked, 'redeemed': redeemed, 'failed': failed, 'reason': note}
    return {'outcome': 'undone', 'revoked': revoked}


def prepare_tags(args, ctx):
    missing = [k for k in ('tag', 'member_ids') if not args.get(k)]
    if missing:
        return {'status': 'error', 'code': 'PARAMETERS_MISSING', 'reason': '缺少必需参数：' + '、'.join(missing)}
    op = args.get('op', 'add')
    if op not in ('add', 'remove'):
        return {'status': 'error', 'code': 'OP_INVALID', 'reason': "op 只能是 add 或 remove"}
    kept, excluded = _pick_members(args, ctx, check_contact=False)
    if kept is None:
        return {'status': 'error', 'code': 'PARAMETERS_MISSING', 'reason': '缺少要操作的会员名单 member_ids'}
    if not kept:
        return {'status': 'error', 'code': 'NO_EXECUTABLE_MEMBERS',
                'reason': '名单里没有可执行的会员：' + '；'.join(f"{x['member_id']}（{x['reason']}）" for x in excluded)}
    base = 'QH-T-' + digest({'intent': 'tag_members', 'tag': args['tag'], 'op': op, 'member_ids': sorted(kept)})[:16].upper()
    params = {'action_ref': base, 'member_ids': kept, 'tag': args['tag'], 'op': op}
    return {'status': 'ok', 'params': params, 'facts': {'member_count': len(kept), 'excluded': excluded}}


def _tag_refs(params):
    return [params['action_ref'] + '-' + str(i) for i in range(len(params['member_ids']))]


def _tag_result(outcomes, refs, tag, op):
    states = [o.get('status') for o in outcomes]
    applied = sum(1 for s in states if s == 'applied')
    unknown = sum(1 for s in states if s == 'unknown')
    outcome = 'unknown' if unknown else ('applied' if applied == len(outcomes) else 'partial' if applied else 'failed')
    return {'outcome': outcome, 'action_ref': refs[0] if refs else None, 'tag': tag, 'op': op,
            'requested': len(outcomes), 'applied': applied, 'failed': len(outcomes) - applied - unknown, 'unknown': unknown}


def execute_tags(params, key, ctx):
    outcomes, refs = [], _tag_refs(params)
    for i, (ref, member) in enumerate(zip(refs, params['member_ids'])):
        status, body, _ = _request('POST', '/v1/tag-actions',
                                   {'action_ref': ref, 'member_id': member, 'tag': params['tag'], 'op': params['op'],
                                    'parent_action_ref': params['action_ref']},
                                   key=f'{key}-{i}')
        if status is None or 500 <= (status or 0) <= 599:
            outcomes.append({'status': 'unknown', 'action_ref': ref, 'reason': '没有得到回应，结果未知，只能查询'})
        elif status == 409:
            s2, b2, _ = _request('GET', '/v1/tag-actions/' + ref)
            o = _tag_view(b2) if s2 == 200 else {'status': 'unknown', 'action_ref': ref, 'reason': '业务号已存在但查询没查到，结果未知'}
            outcomes.append(o)
        elif status != 200:
            outcomes.append({'status': 'failed', 'action_ref': ref, 'reason': f"营销系统拒绝（{(body or {}).get('code')}）"})
        else:
            outcomes.append(_tag_view(body))
    return _tag_result(outcomes, refs, params['tag'], params['op'])


def _tag_view(body):
    status = body.get('status')
    return {'status': 'applied' if status == 'applied' else 'unknown', 'action_ref': body.get('action_ref'),
            'tag': body.get('tag'), 'tag_active': body.get('tag_active')}


def query_tags(params, key, ctx):
    outcomes, refs = [], _tag_refs(params)
    for ref in refs:
        status, body, _ = _request('GET', '/v1/tag-actions/' + ref)
        if status == 404:
            outcomes.append({'status': 'unknown', 'action_ref': ref, 'reason': '查不到这条动作；查不到不等于没打上，隔一段时间再查或转人工'})
        elif status != 200:
            outcomes.append({'status': 'unknown', 'action_ref': ref, 'reason': f'查询返回 {status}'})
        else:
            outcomes.append(_tag_view(body))
    return _tag_result(outcomes, refs, params['tag'], params['op'])


def undo_tags(params, result, ctx):
    restored, failed, unknown = 0, [], []
    for ref in _tag_refs(params):
        status, body, _ = _request('POST', f'/v1/tag-actions/{ref}/undo', {})
        if status == 200: restored += 1
        elif status == 409 and (body or {}).get('code') == 'LATER_CHANGE_EXISTS':
            failed.append({'action_ref': ref, 'reason': '这个标签之后被别人改过，撤销会覆盖别人的改动，接口拒绝（409 LATER_CHANGE_EXISTS）；保留现状，转运营经办人与业务授权人核对'})
        elif status is None:
            unknown.append({'action_ref': ref, 'reason': '撤销请求没有回应，结果未知，不能当作已撤销，按 action_ref 查询'})
        else:
            failed.append({'action_ref': ref, 'reason': f"撤销被拒（{(body or {}).get('code')}）"})
    if unknown:
        return {'outcome': 'partial', 'restored': restored, 'failed': failed, 'unknown': unknown,
                'reason': '有撤销结果未知：先按 action_ref 查询，不重复撤销'}
    if failed:
        return {'outcome': 'partial', 'restored': restored, 'failed': failed,
                'reason': '；'.join(f['reason'] for f in failed)}
    return {'outcome': 'undone', 'restored': restored}


def actions(context):
    coupon_parameters = {'type': 'object', 'properties': {
        'template_id': {'type': 'string', 'description': '券模板编号，如 QH-MJ-10（满减 10 元）。现有模板见工具说明或问使用者'},
        'member_ids': {'type': 'array', 'items': {'type': 'string'}, 'description': '要发券的统一会员编号列表，来自本轮圈选结果'}},
        'required': ['template_id', 'member_ids'], 'additionalProperties': False}
    tag_parameters = {'type': 'object', 'properties': {
        'tag': {'type': 'string', 'description': '运营标签，只能用营销系统目录里的标签（如 沉睡召回待跟进、高价值关怀）'},
        'op': {'type': 'string', 'enum': ['add', 'remove'], 'description': 'add 打上标签，remove 去掉标签'},
        'member_ids': {'type': 'array', 'items': {'type': 'string'}, 'description': '要打标签的统一会员编号列表，来自本轮圈选结果'}},
        'required': ['tag', 'member_ids'], 'additionalProperties': False}
    return [
        ActionSpec(name='issue_coupons',
                   description='给名单里的会员各发一张券（真实调用青禾营销系统）。需要券模板编号和会员编号名单；不在当前账号范围、'
                               '联系限制在案或待核的会员会被程序排除并发起前说明。发券前按确认策略等确认人确认。'
                               '使用者没说用哪张券时，先用一句话向使用者确认面额（现有 QH-MJ-05/10/15/20 满减 5/10/15/20 元），'
                               '不要先圈选名单、也不要自行补模板参数；等使用者选定后再圈选并发券。',
                   parameters=coupon_parameters, action_id='QH-ACT-COUPON-ISSUE',
                   prepare=prepare_coupons, execute=execute_coupons, query=query_coupons, undo=undo_coupons),
        ActionSpec(name='tag_members',
                   description='给名单里的会员打上或去掉一个运营标签（真实调用青禾营销系统）。只能用营销系统目录内的运营标签；'
                               '目录以外的联系限制类标签（如 请勿再联系、勿发短信）接口不允许。打标签前按确认策略等确认人确认。',
                   parameters=tag_parameters, action_id='QH-ACT-TAG-APPLY',
                   prepare=prepare_tags, execute=execute_tags, query=query_tags, undo=undo_tags)]
