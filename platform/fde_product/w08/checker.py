"""Checkers for the W08 output contracts: action_log.jsonl and rollback_report.json (contracts/w08/*.schema.json).

check_log looks at each line against the schema, then at what must hold across lines:
  L1 seq runs 1, 2, 3 ... and every draft's first line is proposed
  L2 a confirm_before draft is executed only after a confirmed line with the same params_sha256
  L3 a draft is executed at most once; after an unknown result only queried lines follow, never a second executed
  L4 a refused or rejected line carries a reason; nothing is executed after it for that draft
  L5 an applied or partial notify_after draft has a notified line with a recipient and a file
  L6 every line names an action_id from the definitions, the same security policy, and an ontology version
  L7 (with the marketing system's state) issued coupons per batch equal what the result line reports, and no batch
     exists that no executed line asked for
check_rollback looks at a rollback report: schema, the four required scenarios, each passed=true scenario backed by
observed state, and an unrevocable coupon carrying a compensation note.
"""
import hashlib, json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[3]
def schema(name): return Draft202012Validator(json.loads((ROOT / 'contracts/w08' / name).read_text(encoding='utf-8')), format_checker=FormatChecker())

def check_log(log_path, state_path=None, definitions=None):
    rows, problems = [], []
    text = Path(log_path).read_text(encoding='utf-8') if Path(log_path).exists() else ''
    for n, line in enumerate(text.splitlines(), 1):
        try: rows.append(json.loads(line))
        except ValueError: problems.append(f'第 {n} 行不是 JSON'); continue
        version_schema = Draft202012Validator(json.loads((ROOT / 'contracts/w09/action_log.schema.json').read_text(encoding='utf-8')), format_checker=FormatChecker()) if rows[-1].get('log_version') == 'w09-action-log-1' else schema('action_log.schema.json')
        for e in version_schema.iter_errors(rows[-1]): problems.append(f"第 {n} 行 {'/'.join(map(str, e.absolute_path)) or '(整行)'}：{e.message[:120]}")
    if not rows: return {'passed': False, 'lines': 0, 'drafts': 0, 'problems': ['动作日志是空的'] + problems}
    defs = definitions or json.loads((ROOT / 'contracts/w08/qinghe_actions.json').read_text(encoding='utf-8'))
    if [r.get('seq') for r in rows] != list(range(1, len(rows) + 1)): problems.append('L1 seq 不是从 1 起逐行加 1')
    drafts = {}
    for r in rows: drafts.setdefault(r.get('draft_id'), []).append(r)
    for did, rs in drafts.items():
        ev = [r['event'] for r in rs]
        if ev[0] != 'proposed' and set(ev) != {'prepare_refused'}: problems.append(f'L1 {did} 第一行不是 proposed')   # W09: a refusal before any draft stands alone
        tier = next((r.get('tier') for r in rs if r.get('tier')), None)
        executed = [i for i, r in enumerate(rs) if r['event'] == 'executed']
        if len(executed) > 1: problems.append(f'L3 {did} 发出了 {len(executed)} 次')
        if executed and tier == 'confirm_before':
            ok = [r for r in rs[:executed[0]] if r['event'] == 'confirmed' and r.get('params_sha256') == rs[executed[0]].get('params_sha256')]
            if not ok: problems.append(f'L2 {did} 执行前没有同一参数哈希的确认')
        if executed and tier == 'deny': problems.append(f'L4 {did} 档位是 deny 却执行了')
        stop = next((i for i, r in enumerate(rs) if r['event'] in ('refused', 'rejected')), None)
        if stop is not None and any(r['event'] == 'executed' for r in rs[stop:]): problems.append(f'L4 {did} 拒绝之后又执行了')
        for r in rs:
            if r['event'] in ('prepare_refused', 'refused', 'rejected', 'undo_refused') and not (r.get('reason') or '').strip(): problems.append(f"L4 {did} 第 {r['seq']} 行没有理由")
        results = [r for r in rs if r['event'] == 'result']
        if tier == 'notify_after' and results and results[-1].get('outcome') in ('applied', 'partial'):
            notes = [r for r in rs if r['event'] == 'notified' and (r.get('notification') or {}).get('to') and (r.get('notification') or {}).get('file')]
            if not notes: problems.append(f'L5 {did} 执行后通知的动作没有通知记录')
        for r in rs:
            if r.get('action_id') not in defs['actions']: problems.append(f"L6 {did} 第 {r['seq']} 行动作编号 {r.get('action_id')} 不在动作定义里")
    policies = {r.get('security_policy') for r in rows}; ontologies = {r.get('ontology_version') for r in rows}
    if len(policies) != 1: problems.append(f'L6 同一份日志里有多个 W06 策略：{sorted(map(str, policies))}')
    if defs.get('security_policy') and policies != {defs['security_policy']}: problems.append(f"L6 W06 策略应为 {defs['security_policy']}")
    if len(ontologies) != 1 or not all(ontologies): problems.append('L6 本体版本缺失或不一致')
    if state_path:
        state = json.loads(Path(state_path).read_text(encoding='utf-8'))
        asked = {(r.get('params') or {}).get('batch_ref') for rs in drafts.values() for r in rs if r['event'] in ('proposed', 'confirmed') and r['action'] == 'issue_coupons'}
        sent = {r['draft_id'] for r in rows if r['event'] == 'executed'}
        for b in state.get('batches', []):
            if b['batch_ref'] not in asked: problems.append(f"L7 营销系统里有批次 {b['batch_ref']}，动作日志里没有对应的动作")
        for did, rs in drafts.items():
            res = [r for r in rs if r['event'] in ('result', 'queried') and (r.get('result') or {}).get('batch_ref')]
            if not res or did not in sent: continue
            ref = res[-1]['result']['batch_ref']; issued = sum(1 for c in state.get('coupons', []) if c['batch_ref'] == ref)
            if res[-1]['result'].get('issued') is not None and issued != res[-1]['result']['issued']:
                problems.append(f'L7 {did} 日志说发出 {res[-1]["result"]["issued"]} 张，营销系统里是 {issued} 张')
    return {'passed': not problems, 'lines': len(rows), 'drafts': len(drafts), 'problems': problems}

REQUIRED = ('duplicate_request', 'execution_failure', 'undo_unused_coupon', 'undo_redeemed_coupon')
def check_rollback(report_path, log_path=None):
    report = json.loads(Path(report_path).read_text(encoding='utf-8')); problems = []
    for e in schema('rollback_report.schema.json').iter_errors(report): problems.append(f"{'/'.join(map(str, e.absolute_path)) or '(整份)'}：{e.message[:120]}")
    scenarios = {s.get('scenario'): s for s in report.get('scenarios', [])}
    for name in REQUIRED:
        if name not in scenarios: problems.append(f'缺少规定场景 {name}')
    for name, s in scenarios.items():
        if s.get('passed') and not s.get('observed'): problems.append(f'{name} 写了通过，但没有外部系统的状态')
    red = scenarios.get('undo_redeemed_coupon') or {}
    if red and not (red.get('compensation') or '').strip(): problems.append('undo_redeemed_coupon 没有写补偿：已核销的券撤不了，要写由谁、按什么规则处理')
    dup = scenarios.get('duplicate_request') or {}
    if dup.get('passed') and (dup.get('observed') or {}).get('batches_created', 0) != 1: problems.append('duplicate_request 写了通过，但营销系统里的批次数不是 1')
    if log_path and Path(log_path).exists():
        h = hashlib.sha256(Path(log_path).read_bytes()).hexdigest()
        if report.get('action_log_sha256') != h: problems.append('action_log_sha256 与动作日志对不上')
    return {'passed': not problems, 'scenarios': len(scenarios), 'problems': problems}
