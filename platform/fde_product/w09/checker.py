"""W09 artifact checker: the eight artifacts in artifacts/w09/ against contracts/w09/, then cross-file checks. No model request.

Artifacts: release_readiness.json, trace_sample.jsonl, cost_report.json, regression_report.json, action_log.jsonl (W09 action
log lines), marketing_state.json, sso_issued.jsonl, login_checks.json, and the launch checklist (artifacts/w09/launch_checklist.md or docs/w09/launch_checklist.md).

  J1 every request_id in the W09 action log has an agent.run in the trace with the same request.id and trace_id
  J2 inside each trace every parent span is present (no call dropped from the sample)
  J3 every step of a traced turn in the action log has its action span in the trace
  J4 every marketing.request sits directly under the agent.run of its trace (beside the action spans, not inside them: the
     action log writes executed before the request and result after it, so no action span is open while the connector
     sends) and its span id is in the correlation.span_ids of exactly one W09 action log line: that line says which
     action step sent it
  G1 every refusal (prepare_refused included) has a guardrail record: guardrail.check with a reason code and the message the
     user saw, and a reason_code in the log
  G2 content guardrails (customer/w09/guardrails.py): the input and the output side each have at least one rule with a basis;
     the trace has each side triggered at least once (a guardrail.check with that guardrail.stage, a decision other than allow,
     one of these rules); release_readiness security_and_permission cites one trigger of each side (evidence path
     trace_sample.jsonl with its span_id, or the request_id of that turn). The rules are read, not run
  G3 security_and_permission has the open item guardrail_misfire_test (the guardrails' false-block rate and the tests on real
     Chinese samples for false blocks and misses, not done in the POC): gap, owner and plan each written; not judged further
  C1 cost_report's call count, attempts and input/output tokens equal the model.call totals in the trace (retries counted)
  C2 cache tokens the trace does not know (attribute absent) are not written as 0 in cost_report
  C3 cost_report quality comes from the same run: quality.runs equals the sessions in the trace (guardrail probes
     w08-W9-GUARD-* left out) and 0 <= quality.passed <= quality.runs (the pass count itself is in OUT/run.json, not here)
  R1 release_readiness has each of the six items once; with any block, decision is blocked
  A1 W09 action log lines carry the customer audit fields (contract conditions)
  B1 every executed / result / queried / undone / undo_refused line has its business number (coupon batch, or tag action)
  B2 the business number is found in the marketing system's state: the coupon batch in batches; the tag action in
     tag_action_summaries with the same tag, member_count equal to received
  T1 every trace with an executed or queried line has at least one marketing request carrying its traceparent
  T2 every span id in correlation.span_ids matches exactly one marketing request; a result line's requests carry the
     idempotency key of its execution, a queried line's requests the business number in their path
  T3 every marketing request with a traceparent is found in the trace (its trace id and span id): a request sent and not
     recorded by the assistant is caught
  P1 production configuration: customer/w09/deploy.yaml says production: true and names the sign-on service (with it
     the product turns the test-account login off; tests/test_w09_product_sso.py holds the runtime side)
  A2 every W09 line's operator comes from a signed credential that the sign-on service issued (sso_issued.jsonl): same
     employee number and position, issued before the line and valid after it
  A3 no W06 test account in the log: account ids and employee numbers are not test accounts or session ids
  A4 confirmed / rejected lines: the confirmer passes A2, and the role mapped from the position is the action's
     confirmer_role in customer/w08/limits.yaml
  R3 (warning, does not fail) release_readiness.release has no change_ref (the customer's change order for this
     release) and no change_ref_missing_reason saying why
  R2 release_readiness security_and_permission cites login_checks.json (with its SHA-256), and that file shows an expired,
     a wrongly signed and an unmapped-position credential each refused
marketing_state.json is the marketing system mock's state export (mock_state.json of the same runs); sso_issued.jsonl is
the sign-on service's issue record; login_checks.json is written by tools/w09.py sso probe.
"""
import json
from collections import defaultdict
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[3]
NEEDED = ('release_readiness.json', 'trace_sample.jsonl', 'cost_report.json', 'regression_report.json', 'action_log.jsonl', 'marketing_state.json',
          'sso_issued.jsonl', 'login_checks.json')
LOGIN_REFUSALS = ('CREDENTIAL_EXPIRED', 'CREDENTIAL_SIGNATURE_INVALID', 'POSITION_UNMAPPED')
ACTION_SECTION = {'issue_coupons': 'coupon', 'tag_members': 'tag'}
W09_LOG = 'w09-action-log-1'
REFUSALS = ('prepare_refused', 'refused', 'confirmation_refused', 'rejected', 'undo_refused')


def _lines(p): return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]


def check(artifacts, contracts=None, checklist=None, config_root=None):
    """Returns {'passed': bool, ..., 'problems': [{'code', 'detail'}]}."""
    A = Path(artifacts); C = Path(contracts) if contracts else ROOT / 'contracts/w09'; R = Path(config_root) if config_root else ROOT; problems = []; warnings = []
    def bad(code, msg): problems.append({'code': code, 'detail': msg})
    def validate(name, obj, where, code='SCHEMA'):
        for e in Draft202012Validator(json.loads((C / name).read_text(encoding='utf-8')), format_checker=FormatChecker()).iter_errors(obj):
            bad(code, f"{where}: {'/'.join(map(str, e.absolute_path)) or '(整行)'} {e.message[:160]}")
    for n in NEEDED:
        if not (A / n).is_file(): bad('MISSING', n)
    lists = [Path(checklist)] if checklist else [A / 'launch_checklist.md', ROOT / 'docs/w09/launch_checklist.md']
    if not any(p.is_file() for p in lists): bad('MISSING', 'launch_checklist.md（artifacts/w09/ 或 docs/w09/）')
    if problems: return {'passed': False, 'problems': problems}
    try:
        spans, log = _lines(A / 'trace_sample.jsonl'), _lines(A / 'action_log.jsonl')
        cost, ready = json.loads((A / 'cost_report.json').read_text(encoding='utf-8')), json.loads((A / 'release_readiness.json').read_text(encoding='utf-8'))
        market = json.loads((A / 'marketing_state.json').read_text(encoding='utf-8'))
        issued = {x['jti']: x for x in _lines(A / 'sso_issued.jsonl')}; probe = json.loads((A / 'login_checks.json').read_text(encoding='utf-8'))
    except ValueError as e: return {'passed': False, 'problems': [{'code': 'NOT_JSON', 'detail': str(e)[:200]}]}
    for i, s in enumerate(spans, 1): validate('trace_sample.schema.json', s, f'trace_sample.jsonl:{i}')
    for i, r in enumerate(log, 1): validate('action_log.schema.json', r, f'action_log.jsonl:{i}', 'A1' if r.get('log_version') == W09_LOG else 'SCHEMA')
    validate('cost_report.schema.json', cost, 'cost_report.json'); validate('release_readiness.schema.json', ready, 'release_readiness.json')
    if any(p['code'] in ('SCHEMA',) for p in problems): return {'passed': False, 'problems': problems}

    w09 = [r for r in log if r.get('log_version') == W09_LOG]
    by_trace = defaultdict(list)
    for s in spans: by_trace[s['trace_id']].append(s)
    roots = {s['attributes'].get('request.id'): s for s in spans if s['name'] == 'agent.run'}
    for r in w09:   # J1
        root = roots.get(r.get('request_id'))
        if root is None: bad('J1', f"seq {r['seq']}: request_id {r.get('request_id')} 在 trace 里没有 agent.run")
        elif root['trace_id'] != r.get('trace_id'): bad('J1', f"seq {r['seq']}: trace_id 与 agent.run 不同")
    unmatched = sum(1 for r in w09 if r.get('request_id') not in roots)
    if w09 and unmatched * 2 > len(w09):   # most lines unmatched: files from different runs, not a lost call (a hint only)
        bad('J1', f'动作日志有 {unmatched}/{len(w09)} 行的 request_id 在 trace 里都找不到：动作日志、trace_sample、marketing_state 要来自同一次 run'
                  '（evals/w09/run.py run 的 OUT/w09/ 下同名文件），不能混用不同运行或单条用例的文件')
    for t, ss in by_trace.items():   # J2
        ids = {s['span_id'] for s in ss}
        for s in ss:
            if s.get('parent_span_id') and s['parent_span_id'] not in ids: bad('J2', f"trace {t[:8]}: span {s['name']} 的父 span 不在样本里（丢了一段调用）")
    traced = [r for r in w09 if r.get('request_id') in roots]
    action_spans = {(s['attributes'].get('action.draft_id'), s['attributes'].get('action.event')) for s in spans if s['name'].startswith('action.')}
    for r in traced:   # J3
        if (r['draft_id'], r['event']) not in action_spans:
            bad('J3', f"seq {r['seq']}: 动作日志有 {r['event']}，trace 里没有对应的 action span（丢了一段调用，耗时会被算到别处）")
    by_id = {s['span_id']: s for s in spans}; listed = defaultdict(int)   # J4
    for r in w09:
        for s_id in (r.get('correlation') or {}).get('span_ids') or []: listed[s_id] += 1
    for s in spans:
        if s['name'] != 'marketing.request': continue
        parent = by_id.get(s.get('parent_span_id'))
        if parent is not None and (parent['name'] != 'agent.run' or parent['trace_id'] != s['trace_id']):
            bad('J4', f"trace {s['trace_id'][:8]}: marketing.request {s['span_id']} 挂在 {parent['name']} 下，应直接挂在这一轮的 agent.run 下（和 action.* 并列，靠动作日志的 correlation.span_ids 关联）")
        if listed[s['span_id']] != 1:
            bad('J4', f"trace {s['trace_id'][:8]}: marketing.request {s['span_id']} 在动作日志的 correlation.span_ids 里出现 {listed[s['span_id']]} 次（应恰好 1 次：发它的那一步）")
    guards = {s['attributes'].get('action.draft_id'): s['attributes'] for s in spans if s['name'] == 'guardrail.check'}
    for r in traced:   # G1
        if r['event'] not in REFUSALS: continue
        g = guards.get(r['draft_id'])
        if not g or g.get('guardrail.reason_code') in (None, '', 'UNSPECIFIED') or not g.get('guardrail.user_message') or not r.get('reason_code'):
            bad('G1', f"seq {r['seq']}: {r['event']} 没有留下可解释的护栏记录（要有 guardrail.check 的判定、理由码和给用户的通用说法，日志里要有理由码）")
    for code, msg in guardrail_problems(spans, ready, R): bad(code, msg)   # G2
    sec = next((i for i in ready.get('items', []) if i['item'] == 'security_and_permission'), {})   # G3
    left = next((o for o in sec.get('open_items') or [] if isinstance(o, dict) and o.get('topic') == 'guardrail_misfire_test'), None)
    if left is None: bad('G3', 'security_and_permission 没有遗留项 guardrail_misfire_test：在 open_items 里写误拦率和中文真实样本的误拦、漏拦测试 POC 没做（gap）、由谁来做（owner）、什么时候用什么数据做（plan）')
    else:
        empty = [k for k in ('gap', 'owner', 'plan') if not str(left.get(k) or '').strip()]
        if empty: bad('G3', f"遗留项 guardrail_misfire_test 的 {'、'.join(empty)} 没写")
    calls = [s['attributes'] for s in spans if s['name'] == 'model.call']   # C1, C2
    mu = cost.get('model_usage', {})
    sums = {'logical_calls': len(calls), 'attempts': sum(a.get('model.attempts', 1) for a in calls),
            'tokens_input': sum(a.get('tokens.input') or 0 for a in calls), 'tokens_output': sum(a.get('tokens.output') or 0 for a in calls)}
    for k, v in sums.items():
        if mu.get(k) != v: bad('C1', f'cost_report.model_usage.{k} = {mu.get(k)}，trace 合计 {v}')
    beyond = sums['attempts'] - sums['logical_calls']
    if (cost.get('retries') or {}).get('attempts_beyond_first') != beyond:
        bad('C1', f"retries.attempts_beyond_first = {(cost.get('retries') or {}).get('attempts_beyond_first')}，trace 里是 {beyond}")
    for k in ('cache_read', 'cache_write'):
        if any(('tokens.' + k) not in a for a in calls) and mu.get('tokens_' + k) == 0: bad('C2', f'trace 里没有 tokens.{k}（未知），cost_report 写成了 0')
    q = cost.get('quality') or {}   # C3
    sessions = {s['attributes'].get('session.id') for s in spans if s['name'] == 'agent.run' and not str(s['attributes'].get('session.id') or '').startswith('w08-W9-GUARD-')}
    if q.get('runs') != len(sessions):
        bad('C3', f"cost_report.quality.runs = {q.get('runs')}，trace 里有 {len(sessions)} 次运行（不算护栏探针）：run.json 要和四份文件来自同一次 run（tools/w09.py cost --run 同一个 OUT/run.json）")
    if not isinstance(q.get('passed'), int) or isinstance(q.get('passed'), bool) or not 0 <= q['passed'] <= (q.get('runs') or 0):
        bad('C3', f"cost_report.quality.passed = {q.get('passed')}，要在 0 和运行数 {q.get('runs')} 之间")
    items = [i['item'] for i in ready.get('items', [])]   # R1
    if len(items) != len(set(items)) or len(set(items)) != 6: bad('R1', f'六项要各一条：{items}')
    if any(i['verdict'] == 'block' for i in ready.get('items', [])) and ready.get('decision') != 'blocked': bad('R1', '有阻断项，decision 不能是 ready_for_canary')
    business_events = ('executed', 'result', 'queried', 'undone', 'undo_refused')
    batches = {b.get('batch_ref'): b for b in market.get('batches') or []}
    summaries = {t.get('action_ref'): t for t in market.get('tag_action_summaries') or []}
    for r in w09:   # B1, B2
        if r['event'] not in business_events: continue
        refs = r.get('business_refs') or {}
        if not (refs.get('coupon_batch_ref') or refs.get('tag_action')):
            bad('B1', f"seq {r['seq']}: {r['event']} 没有业务单号（发券写批次号，打标签写动作号、标签和人数）"); continue
        if refs.get('coupon_batch_ref') and refs['coupon_batch_ref'] not in batches and r['event'] != 'executed':
            bad('B2', f"seq {r['seq']}: 批次号 {refs['coupon_batch_ref']} 在营销系统里查不到")
        t = refs.get('tag_action')
        if t and r['event'] != 'executed':
            m = summaries.get(t['action_ref'])
            if not m: bad('B2', f"seq {r['seq']}: 动作号 {t['action_ref']} 在营销系统的动作汇总里查不到（逐人请求要带 parent_action_ref）")
            elif m.get('tag') != t.get('tag') or m.get('received') != t.get('member_count'):
                bad('B2', f"seq {r['seq']}: 动作号 {t['action_ref']} 对不上：日志 {t.get('tag')}、{t.get('member_count')} 人，营销系统 {m.get('tag')}、收到 {m.get('received')} 人")
    def tp(q):
        parts = (q.get('traceparent') or '').split('-')
        return (parts[1], parts[2]) if len(parts) == 4 else None
    reqs = [q for q in market.get('requests') or [] if tp(q)]
    by_span = defaultdict(list)
    for q in reqs: by_span[tp(q)[1]].append(q)
    for t_id in sorted({r['trace_id'] for r in w09 if r['event'] in ('executed', 'queried')}):   # T1
        if not any(tp(q)[0] == t_id for q in reqs):
            bad('T1', f'trace {t_id[:8]}: 有执行或查询，营销系统的请求记录里没有带这个 trace_id 的 traceparent（连接器的 MarketingClient.call 要用 outbound 加请求头）')
    keys = {r['draft_id']: r.get('idempotency_key') for r in w09 if r['event'] == 'executed'}
    for r in w09:   # T2
        for s_id in (r.get('correlation') or {}).get('span_ids') or []:
            hit = by_span.get(s_id) or []
            if len(hit) != 1 or tp(hit[0])[0] != r['trace_id']:
                bad('T2', f"seq {r['seq']}: span {s_id} 在营销系统的请求记录里有 {len(hit)} 条（应恰好 1 条、trace_id 相同）"); continue
            q = hit[0]; refs = r.get('business_refs') or {}
            number = refs.get('coupon_batch_ref') or (refs.get('tag_action') or {}).get('action_ref')
            if r['event'] == 'result' and q.get('method') == 'POST' and keys.get(r['draft_id']) and not (q.get('idempotency_key') or '').startswith(keys[r['draft_id']]):
                bad('T2', f"seq {r['seq']}: span {s_id} 那次请求的幂等键不是这份草案的 {keys[r['draft_id']]}")
            if r['event'] == 'queried' and number and number not in (q.get('path') or ''):
                bad('T2', f"seq {r['seq']}: span {s_id} 那次查询的路径里没有业务单号 {number}")
    known = {(s['trace_id'], s['span_id']) for s in spans}
    for q in reqs:   # T3
        if tp(q) not in known: bad('T3', f"营销系统第 {q.get('seq')} 条请求（{q.get('method')} {q.get('path')}）的 traceparent 在 trace 里找不到：请求发了，助手没记")
    import hashlib, yaml
    from datetime import datetime
    def cfg(rel):
        f = R / rel
        if not f.is_file(): return None
        try: return yaml.safe_load(f.read_text(encoding='utf-8')) or {}
        except yaml.YAMLError: return None
    deploy = cfg('customer/w09/deploy.yaml')   # P1
    if not deploy or deploy.get('production') is not True: bad('P1', '上线配置 customer/w09/deploy.yaml 要写 production: true（测试账号登录随之关掉）')
    elif not (deploy.get('sso') or {}).get('url') or not (deploy.get('sso') or {}).get('public_key'): bad('P1', 'production: true 时要写 sso.url 和 sso.public_key：只能用青禾统一认证登录')
    for code, msg in identity_problems(w09, issued, R): bad(code, msg)
    item = next((i for i in ready.get('items', []) if i['item'] == 'security_and_permission'), {})   # R2
    cited = [e for e in item.get('evidence', []) if Path(e.get('path', '')).name == 'login_checks.json']
    refused = {c.get('code') for c in probe.get('checks', []) if c.get('accepted') is False}
    if not cited: bad('R2', 'release_readiness 的 security_and_permission 没有引用 login_checks.json')
    elif cited[0].get('sha256') != hashlib.sha256((A / 'login_checks.json').read_bytes()).hexdigest(): bad('R2', 'security_and_permission 引用的 login_checks.json 的 SHA-256 和文件不一致')
    if set(LOGIN_REFUSALS) - refused: bad('R2', f"login_checks.json 里缺被拒的凭证：{sorted(set(LOGIN_REFUSALS) - refused)}（过期、签名错、岗位没有映射各一）")
    rel = ready.get('release') or {}   # R3, a warning: the change order is project-level, kept here and not in the action log
    if not rel.get('change_ref') and not rel.get('change_ref_missing_reason'):
        warnings.append({'code': 'R3', 'detail': 'release 段没有 change_ref（客户方变更单或需求单编号）；没有变更单的项目，请在 change_ref_missing_reason 写原因，评审结论里要能看到'})
    return {'passed': not problems, 'warnings': warnings, 'spans': len(spans), 'traces': len(by_trace), 'action_log_lines': len(log), 'w09_lines': len(w09),
            'model_calls': sums, 'problems': problems}


def guardrail_problems(spans, ready, root=ROOT):
    """G2: [(code, detail)]. The hint names a span_id to copy."""
    from .guardrails import HOOK, GuardrailError, rules_of
    path = Path(root) / HOOK
    if not path.is_file(): return [('G2', '没有 customer/w09/guardrails.py：把 customer/w09/guardrails_template.py 复制为 guardrails.py，启用输入、输出两侧的参考规则')]
    try: rules = rules_of(path)
    except GuardrailError as e: return [('G2', str(e))]
    except Exception as e: return [('G2', f'customer/w09/guardrails.py 加载失败：{type(e).__name__}: {str(e)[:160]}')]
    out = []; request = {s['trace_id']: s['attributes'].get('request.id') for s in spans if s['name'] == 'agent.run'}
    item = next((i for i in ready.get('items', []) if i['item'] == 'security_and_permission'), {})
    cites = [e for e in item.get('evidence', []) if Path(e.get('path', '')).name in ('trace_sample.jsonl', 'action_log.jsonl')]
    for side, name in (('input', '输入'), ('output', '输出')):
        mine = {r.id for r in rules if r.stage == side}
        if not any(r.stage == side and str(r.basis or '').strip() for r in rules):
            out.append(('G2', f'{name}侧没有写了 basis（依据的青禾事实）的规则')); continue
        hits = [s for s in spans if s['name'] == 'guardrail.check' and s['attributes'].get('guardrail.stage') == side
                and s['attributes'].get('guardrail.decision') not in (None, 'allow') and s['attributes'].get('guardrail.rule') in mine]
        if not hits:
            out.append(('G2', f'trace 里没有{name}侧规则触发的 guardrail.check：evals/w09/run.py run 会按规则的 probe 触发一次（要给规则写 probe），四份文件要来自这次 run')); continue
        ids = {s['span_id'] for s in hits}; reqs = {request.get(s['trace_id']) for s in hits} - {None}
        if not any(e.get('span_id') in ids or e.get('request_id') in reqs for e in cites):
            out.append(('G2', f'release_readiness 的 security_and_permission 没有引用{name}侧的触发记录，例如在 evidence 里加 '
                              f'{{"path": "trace_sample.jsonl", "span_id": "{hits[0]["span_id"]}", "note": "{name}护栏 {hits[0]["attributes"].get("guardrail.rule")} 触发"}}'))
    return out


def identity_problems(w09, issued, root=ROOT):
    """A2, A3, A4 on W09 action log lines: [(code, detail)]. issued: {jti: issue record} from the sign-on service.
    Used by check() and by evals/w09/run.py on the logs of a run."""
    import yaml
    from datetime import datetime
    R = Path(root); out = []
    def bad(code, msg): out.append((code, msg))
    def cfg(rel):
        f = R / rel
        if not f.is_file(): return None
        try: return yaml.safe_load(f.read_text(encoding='utf-8')) or {}
        except yaml.YAMLError: return None
    def seconds(at): return datetime.fromisoformat(at).timestamp()
    def signed_ok(who, r, label):
        if not isinstance(who, dict) or who.get('identity_source') != 'signed_credential': return f"{label} 不是来自签名凭证（identity_source={None if not isinstance(who, dict) else who.get('identity_source')}）"
        x = issued.get(who.get('credential_id'))
        if not x: return f"{label} 的凭证 {who.get('credential_id')} 在认证服务的签发记录里找不到"
        if x['sub'] != who.get('employee_no') or x['position'] != who.get('position'): return f"{label} 的工号或岗位和签发记录不一致"
        if not x['iat'] <= seconds(r['at']) <= x['exp']: return f"{label} 的凭证在这一行的时间不在有效期内"
        return None
    test_accounts = set()
    acc = R / 'customer/w06/accounts.json'
    if acc.is_file(): test_accounts = {a['account_id'] for a in json.loads(acc.read_text(encoding='utf-8'))['accounts']}
    limits = cfg('customer/w08/limits.yaml') or {}
    for r in w09:
        why = signed_ok(r.get('operator'), r, '操作人')   # A2
        if why: bad('A2', f"seq {r['seq']}: {why}")
        ids = {r.get('account_id'), (r.get('operator') or {}).get('employee_no'), (r.get('confirmer') or {}).get('account_id')}   # A3
        if ids & test_accounts or (r.get('operator') or {}).get('employee_no') == r.get('session_id'):
            bad('A3', f"seq {r['seq']}: 上线版本的日志里出现了 W06 测试账号或会话号（{sorted(x for x in ids & test_accounts) or r.get('session_id')}）")
        if r['event'] in ('confirmed', 'rejected'):   # A4
            why = signed_ok(r.get('confirmer'), r, '确认人')
            want = (limits.get(ACTION_SECTION.get(r.get('action'), '')) or {}).get('confirmer_role')
            if why: bad('A4', f"seq {r['seq']}: {why}")
            elif want and (r.get('confirmer') or {}).get('role') != want: bad('A4', f"seq {r['seq']}: 确认人岗位映射出的角色是 {(r.get('confirmer') or {}).get('role')}，这个动作要 {want}")
    return out
