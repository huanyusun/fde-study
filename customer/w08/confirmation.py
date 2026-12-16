"""青禾的确认策略：两个动作都放「执行前确认」，确认人和确认人看到的差异由 limits.yaml 与这里的规则决定。

档位规则（读 context['limits']，任何适用的上限没配置就 deny，不当作没有上限）：
  发券：模板在白名单里、单券面额不超上限、单批人数不超上限、本月已用加这批不超预算、发起角色在名单里，
       且确认角色已配置；任何一条不满足就是 deny，reason 写清是哪条。
  标签：标签在运营目录里、单次人数不超上限、发起角色在名单里、确认角色已配置。
确认人：正式规则是独立账号确认（limits 的 confirmer_role）；本地评估夹具在 limits 里写 confirmer_self: true
       时由发起人同角色确认，只用于测试，见 docs/w08/step5_baseline_report.md 的夹具说明。
差异（diff）：确认人要看动作、模板/标签、人数、被排除的人、金额和额度依据；排除名单放 excluded。
"""
import json
from pathlib import Path
from fde_product.w08.runtime import Decision


def _used_coupon_cents(context, faces):
    """本月已发/占用的金额（分）：按 draft（业务号）唯一去重；面额与申请人数从同一动作的不可变
    draft/params（proposed/confirmed/executed 行）取真值，结果行若自带 template_id/issued/requested
    则以结果行为准（新旧日志形态都可靠读取）。
    applied/partial 计已发（issued×面额）；unknown 按整批申请人数占额（结果未知不释放额度，老周/王经理
    确认的方向）；undone/undo_refused 按撤销成功张数退额。
    任一发券草案的金额或人数无法从日志还原（缺 params 又缺结果字段）→ 返回 None，
    调用方（decide）必须拒绝后续发券，不得猜数或默放。
    月度边界、跨 home 共用台账与财务口径仍是待确认项（见方案第七节）；本函数只做
    「同一 home 动作日志内、按业务号去重」的保守口径。"""
    log = Path(context['home']) / 'action_log.jsonl'
    draft_facts = {}      # draft -> {'template_id', 'member_count', 'batch_ref'}：来自不可变 params
    last_result = {}      # draft -> 最后一条 result
    undo_by_draft = {}
    if log.exists():
        for line in log.read_text(encoding='utf-8').splitlines():
            try: row = json.loads(line)
            except ValueError: continue
            did = row.get('draft_id')
            if row.get('action') != 'issue_coupons' or not did:
                if row.get('event') in ('undone', 'undo_refused') and did:
                    revoked = (row.get('result') or {}).get('revoked')
                    if isinstance(revoked, list) or isinstance(revoked, int):
                        undo_by_draft[did] = len(revoked) if isinstance(revoked, list) else revoked
                continue
            params = row.get('params') or {}
            if row.get('event') in ('proposed', 'confirmed', 'executed'):
                facts = draft_facts.setdefault(did, {})
                if params.get('template_id'): facts['template_id'] = params['template_id']
                if isinstance(params.get('member_ids'), list): facts['member_count'] = len(params['member_ids'])
                if params.get('batch_ref'): facts['batch_ref'] = params['batch_ref']
            if row.get('event') == 'result':
                last_result[did] = row.get('result') or {}
            elif row.get('event') in ('undone', 'undo_refused'):
                # undone=全部撤销；undo_refused=部分撤销（revoked 列表为成功撤销的券，redeemed/failed 在原因里）
                revoked = (row.get('result') or {}).get('revoked')
                if isinstance(revoked, list) or isinstance(revoked, int):
                    undo_by_draft[did] = len(revoked) if isinstance(revoked, list) else revoked
    used, unaccountable = 0, []
    for did, result in last_result.items():
        facts = draft_facts.get(did, {})
        template_id = result.get('template_id') or facts.get('template_id')
        face = faces.get(template_id)
        face = face * 100 if face else result.get('face_value_cents')
        outcome = result.get('outcome')
        issued, requested = result.get('issued'), result.get('requested')
        member_count = facts.get('member_count')
        if not face:
            unaccountable.append((did, '面额无法还原')); continue
        if outcome in ('applied', 'partial'):
            if not isinstance(issued, int):
                unaccountable.append((did, '已发张数无法还原')); continue
            used += issued * face
        elif outcome == 'unknown':
            count = requested if isinstance(requested, int) else member_count
            if not isinstance(count, int):
                unaccountable.append((did, '结果未知且申请人数无法还原')); continue
            used += count * face  # 结果未知：整批占额不释放
        elif outcome == 'failed':
            continue
    for did, revoked in undo_by_draft.items():
        facts = draft_facts.get(did, {})
        template_id = (last_result.get(did) or {}).get('template_id') or facts.get('template_id')
        face = faces.get(template_id)
        face = face * 100 if face else (last_result.get(did) or {}).get('face_value_cents')
        if isinstance(revoked, int) and revoked > 0:
            if not face:
                unaccountable.append((did, '撤销张数对应的金额无法还原')); continue
            used -= revoked * face
    if unaccountable:
        return None  # 台账无法核实：调用方必须拒绝后续发券
    return max(used, 0)


def _tiered(tier, reason, confirmer_role, diff, excluded):
    return Decision(tier, reason, confirmer_role, diff, excluded)


def _confirmer(cfg, identity):
    """确认角色：夹具（confirmer_self: true）由发起人同角色确认；正式配置用 confirmer_role，没配置返回 None。"""
    if cfg.get('confirmer_self'):
        return identity.get('role')
    return cfg.get('confirmer_role') or None


def _deny(field):
    return Decision('deny', f'{field} 还没有配置确认值，不执行（未批先不执行，不当作没有上限）')


def decide(proposal, context):
    limits, identity = context['limits'], context['identity']
    action, params, facts = proposal['action'], proposal.get('params') or {}, proposal.get('facts') or {}
    role = identity.get('role')
    if action == 'issue_coupons':
        cfg = limits.get('coupon') or {}
        for field in ('templates', 'max_face_value_yuan', 'batch_max_members', 'monthly_budget_yuan', 'confirmer_role'):
            if field == 'confirmer_role' and cfg.get('confirmer_self'): continue
            if cfg.get(field) in (None, [], {}): return _deny('coupon.' + field)
        if not cfg.get('proposer_roles'): return _deny('coupon.proposer_roles')
        template_id = params.get('template_id')
        faces = {t: (v if isinstance(v, int) else 0) for t, v in cfg['templates'].items()}
        if template_id not in faces:
            return Decision('deny', f'券模板 {template_id} 不在客户确认的白名单里', None, {}, facts.get('excluded') or [])
        face_cents = facts.get('face_value_cents')
        if isinstance(face_cents, int) and face_cents > cfg['max_face_value_yuan'] * 100:
            return Decision('deny', f'单券面额 {face_cents // 100} 元超过确认的上限 {cfg["max_face_value_yuan"]} 元', None, {}, facts.get('excluded') or [])
        count = len(params.get('member_ids') or [])
        if count > cfg['batch_max_members']:
            return Decision('deny', f'单批 {count} 人超过确认的上限 {cfg["batch_max_members"]} 人', None, {}, facts.get('excluded') or [])
        estimated = facts.get('estimated_total_cents')
        used = _used_coupon_cents(context, faces)
        limit_cents = cfg['monthly_budget_yuan'] * 100
        if used is None:
            # 台账无法核实（日志缺人数/面额依据）：拒绝后续发券，不猜数、不默放。
            return Decision('deny', '本月已发金额无法从动作日志核实（缺少面额或人数依据），不执行；请先人工核对动作日志再恢复', None, {}, facts.get('excluded') or [])
        if isinstance(estimated, int) and used + estimated > limit_cents:
            return Decision('deny', f'本月发券预算不够：已用 {used // 100} 元，这批约 {estimated // 100} 元，上限 {cfg["monthly_budget_yuan"]} 元',
                            None, {}, facts.get('excluded') or [])
        if role not in cfg['proposer_roles']:
            return Decision('deny', f'角色 {role} 不在可发起发券的名单里', None, {}, facts.get('excluded') or [])
        confirmer = _confirmer(cfg, identity)
        if not confirmer: return _deny('coupon.confirmer_role')
        diff = {'action': '发券（QH-ACT-COUPON-ISSUE）', 'template_id': template_id,
                'template_name': facts.get('template_name'), 'member_count': count,
                'excluded_count': len(facts.get('excluded') or []),
                'face_value_yuan': (face_cents // 100) if isinstance(face_cents, int) else None,
                'estimated_total_yuan': (estimated // 100) if isinstance(estimated, int) else None,
                'budget_used_yuan': used // 100, 'budget_limit_yuan': cfg['monthly_budget_yuan'],
                'batch_ref': params.get('batch_ref')}
        return _tiered('confirm_before', '发券直接改变会员账户和预算，执行前由确认人核对', confirmer, diff, facts.get('excluded') or [])
    if action == 'tag_members':
        cfg = limits.get('tag') or {}
        for field in ('operational_tags', 'batch_max_members', 'confirmer_role'):
            if field == 'confirmer_role' and cfg.get('confirmer_self'): continue
            if cfg.get(field) in (None, [], {}): return _deny('tag.' + field)
        if not cfg.get('proposer_roles'): return _deny('tag.proposer_roles')
        tag = params.get('tag')
        if tag not in cfg['operational_tags']:
            return Decision('deny', f'标签「{tag}」不在运营标签目录里（目录外标签营销系统也不接受）', None, {}, facts.get('excluded') or [])
        count = len(params.get('member_ids') or [])
        if count > cfg['batch_max_members']:
            return Decision('deny', f'一次 {count} 人超过标签单次人数上限 {cfg["batch_max_members"]} 人', None, {}, facts.get('excluded') or [])
        if role not in cfg['proposer_roles']:
            return Decision('deny', f'角色 {role} 不在可发起打标签的名单里', None, {}, facts.get('excluded') or [])
        confirmer = _confirmer(cfg, identity)
        if not confirmer: return _deny('tag.confirmer_role')
        diff = {'action': '打运营标签（QH-ACT-TAG-APPLY）', 'tag': tag, 'op': params.get('op', 'add'),
                'member_count': count, 'excluded_count': len(facts.get('excluded') or []),
                'action_ref': params.get('action_ref')}
        return _tiered('confirm_before', '批量标签影响门店跟进，打错会误导运营，执行前由确认人核对', confirmer, diff, facts.get('excluded') or [])
    return Decision('deny', f'未知动作 {action}，不执行')


def notice(draft, context):
    """本期所有动作都是执行前确认，没有执行后通知的动作；通知对象待批前不启用 notify_after。"""
    return {'to': [], 'file': None, 'channel': None}
