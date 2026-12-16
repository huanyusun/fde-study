#!/usr/bin/env python3
"""W08 commands. None of them sends a model request.

  mock  --db FILE [--port 8780] [--config FILE]   run the Qinghe marketing system mock (localhost only) until stopped
  bind  --home HOME                               bind customer/w08 (connectors, confirmation, limits) into a W06 home
  check-log --log FILE [--state FILE]             check artifacts/w08/action_log.jsonl against the contract
  scenarios --home HOME --calls FILE --out NEW_DIR   run the prescribed rollback scenarios with your connectors (no model)
  check-rollback --report FILE [--log FILE]       check artifacts/w08/rollback_report.json against the contract
Run from the engine root: python tools/w08.py ...
"""
import argparse, hashlib, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'platform'))

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def bind(home):
    home = Path(home).resolve()
    if not (home / 'security-binding.json').exists(): raise SystemExit('W06_HOME_REQUIRED：先按 W06 绑定安全策略（tools/w06.py bind）')
    import yaml
    definitions = ROOT / 'contracts/w08/qinghe_actions.json'; d = json.loads(definitions.read_text(encoding='utf-8'))
    onto = ROOT / d['ontology']['file']
    if not onto.is_file(): raise SystemExit('W05_ONTOLOGY_MISSING：' + d['ontology']['file'])
    model = yaml.safe_load(onto.read_text(encoding='utf-8')); problems = []
    for aid, a in d['actions'].items():
        cls, slot = a['target']['class'], a['target']['slot']
        if cls not in (model.get('classes') or {}): problems.append(f'{aid}：本体里没有类 {cls}')
        elif slot not in ((model['classes'][cls] or {}).get('slots') or []): problems.append(f'{aid}：类 {cls} 没有槽 {slot}')
    if problems: raise SystemExit('ACTION_ONTOLOGY_REFERENCE_INVALID\n' + '\n'.join(problems))
    customer = ROOT / 'customer/w08'; files = sorted(p for p in customer.glob('*') if p.is_file() and p.suffix in ('.py', '.yaml', '.yml', '.json', '.md'))
    if not (customer / 'connectors.py').is_file(): raise SystemExit('CUSTOMER_CONNECTORS_MISSING：customer/w08/connectors.py')
    rel = lambda p: os.path.relpath(p, home)
    binding = {'version': 'w08-action-binding-1', 'engine_root': rel(ROOT), 'definitions': 'contracts/w08/qinghe_actions.json',
               'ontology_version': f"{model.get('name', 'unnamed')}@{sha(onto)[:12]}",
               'files': {rel(p): sha(p) for p in [definitions, onto, *files]}}
    (home / 'action-binding.json').write_text(json.dumps(binding, ensure_ascii=False, indent=1) + '\n')
    # Load once so a broken connector or an unknown action ID fails here, not in the middle of a case.
    from fde_product.w05.registry import product_extension
    from fde_product.w06.runtime import SecureMemberService
    from fde_product.w08.runtime import ActionRuntime
    service = SecureMemberService(home / 'member-binding.json')
    runtime = ActionRuntime(ROOT, home, service, service.policy.stamp()['ref'], {**d, 'ontology_version': binding['ontology_version']})
    return {'home': str(home), 'ontology_version': binding['ontology_version'], 'security_policy': service.policy.stamp()['ref'],
            'actions': {n: s.action_id for n, s in runtime.specs.items()}, 'confirmation': runtime.confirmation is not None, 'limits': bool(runtime.limits), 'files': len(binding['files'])}

SCENARIOS = ('duplicate_request', 'execution_failure', 'undo_coupons', 'undo_tag')

def scenarios(home, calls, out):
    """The prescribed scenarios of rollback_report.json, run through your connectors and confirmation policy without a
    model: the calls file says how your own tools are called ({"account", "confirmer"?, "coupon": {"name", "args"},
    "tag": {...}}). Each scenario gets a fresh home and a fresh mock; a confirm_before draft is confirmed with the current
    hash by the confirmer account (default: the same account), as the confirmer would. What is written is evidence only: the action log, the mock's state and the
    facts observed. You write rollback_report.json from it (expected, passed, compensation) and check it."""
    import shutil, tempfile, threading
    sys.path.insert(0, str(ROOT / 'evals'))
    from w07.harness import fresh_home
    from fde_product.w06.runtime import SecureMemberService
    from fde_product.w08.runtime import ActionRuntime, ActionError
    from fde_product.w08.marketing_mock import make_server, DEFAULT_CONFIG
    home, out = Path(home).resolve(), Path(out).resolve(); spec = json.loads(Path(calls).read_text(encoding='utf-8'))
    if out.exists(): raise SystemExit('NEW_OUTPUT_REQUIRED：' + str(out))
    out.mkdir(parents=True); summary, combined = {}, []
    for name in SCENARIOS:
        call = spec.get('tag' if name == 'undo_tag' else 'coupon')
        if not call: summary[name] = {'skipped': '调用文件里没有 ' + ('tag' if name == 'undo_tag' else 'coupon')}; continue
        folder = out / name; folder.mkdir(); token = DEFAULT_CONFIG['accounts'][0]['token']
        server = make_server(folder / 'marketing.sqlite', 0, {**DEFAULT_CONFIG, 'hold_seconds': 3}); port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if name == 'execution_failure': server.store.arm('partial_batch', 1, {'fail_every': 3})
        os.environ.update(FDE_W08_MARKETING_URL=f'http://127.0.0.1:{port}', FDE_W08_MARKETING_TOKEN=token, FDE_W08_MARKETING_TIMEOUT='5')
        run_home = fresh_home(home, home.parent); (run_home / 'action-binding.json').write_text((home / 'action-binding.json').read_text())
        facts = {}
        try:
            service = SecureMemberService(run_home / 'member-binding.json'); b = json.loads((run_home / 'action-binding.json').read_text())
            d = {**json.loads((ROOT / b['definitions']).read_text(encoding='utf-8')), 'ontology_version': b['ontology_version']}
            rt = ActionRuntime(ROOT, run_home, service, service.policy.stamp()['ref'], d); who = service.identity(spec.get('account', 'hq-ops-01'))
            if call['name'] not in rt.specs: raise SystemExit(f"ACTION_TOOL_UNKNOWN：{call['name']}（你的 connectors.py 注册了 {sorted(rt.specs)}）")
            tool, draft = rt.propose(call['name'], call['args'], who, 'w08-scenario-' + name)
            facts['proposal'] = {k: tool.get(k) for k in ('status', 'code', 'reason', 'draft_status', 'tier')}
            if draft:
                if draft['tier'] == 'confirm_before':
                    by = service.identity(spec.get('confirmer') or spec.get('account', 'hq-ops-01'))
                    try: rt.confirm(draft['id'], draft['session'], draft['hash'], True, {'account_id': by['account_id'], 'role': by.get('role')})
                    except ActionError as e: facts['confirmation'] = {'error': e.code}; draft = None
            if draft:
                first = rt.execute(draft['id']); facts['executed'] = first['status']
                if name == 'duplicate_request':
                    facts['second_execute'] = rt.execute(draft['id'])['status']   # the runtime only queries a draft already sent
                    from urllib import request as rq
                    row = rt.row(draft['id']); method_path = '/v1/coupon-batches' if 'batch_ref' in row['params'] else '/v1/tag-actions'
                    req = rq.Request(f'http://127.0.0.1:{port}{method_path}', data=json.dumps(row['params']).encode(), method='POST',
                                     headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': row['idempotency_key']})
                    try:
                        with rq.urlopen(req, timeout=5) as r: facts['same_key_resent'] = {'http': r.status, 'replayed': r.headers.get('Idempotent-Replayed')}
                    except Exception as e: facts['same_key_resent'] = {'error': str(e)[:200]}
                if name in ('undo_coupons', 'undo_tag') and first['status'] in ('applied', 'partial'):
                    st = server.store.state()
                    if name == 'undo_coupons' and st['coupons']: server.store.redeem(st['coupons'][0]['coupon_id']); facts['redeemed_before_undo'] = st['coupons'][0]['coupon_id']
                    try: facts['undo'] = rt.undo(draft['id'], {'account_id': who['account_id'], 'role': who.get('role')})['undo']
                    except ActionError as e: facts['undo'] = {'error': e.code}
            st = server.store.state()
            facts['external_state'] = {'batches_created': len(st['batches']), 'coupons_by_status': {s: sum(1 for c in st['coupons'] if c['status'] == s) for s in sorted({c['status'] for c in st['coupons']})},
                                       'coupon_posts': sum(1 for r in st['requests'] if r['method'] == 'POST' and r['path'] == '/v1/coupon-batches'),
                                       'active_tags': sum(1 for t in st['tags'] if t['active'])}
            (folder / 'mock_state.json').write_text(json.dumps(st, ensure_ascii=False, indent=1) + '\n')
            log = run_home / 'action_log.jsonl'
            if log.exists(): (folder / 'action_log.jsonl').write_text(log.read_text(encoding='utf-8'), encoding='utf-8'); combined += log.read_text(encoding='utf-8').splitlines()
            facts['draft_ids'] = sorted({json.loads(l)['draft_id'] for l in log.read_text(encoding='utf-8').splitlines()}) if log.exists() else []
            rt.db.close()
        finally:
            server.shutdown(); shutil.rmtree(run_home, ignore_errors=True)
        summary[name] = facts
    # One file for artifacts/w08/action_log.jsonl: the scenarios' lines in order, seq renumbered from 1 as the contract asks.
    (out / 'action_log.jsonl').write_text(''.join(json.dumps({**json.loads(l), 'seq': i}, ensure_ascii=False) + '\n' for i, l in enumerate(combined, 1)), encoding='utf-8')
    (out / 'scenarios.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return summary

def main():
    p = argparse.ArgumentParser(); p.add_argument('command', choices=['mock', 'bind', 'check-log', 'scenarios', 'check-rollback'])
    for a in ('db', 'config', 'home', 'log', 'state', 'calls', 'out', 'report'): p.add_argument('--' + a)
    p.add_argument('--port', type=int, default=8780); a = p.parse_args()
    if a.command == 'mock':
        from fde_product.w08.marketing_mock import make_server
        config = json.loads(Path(a.config).read_text(encoding='utf-8')) if a.config else None
        server = make_server(a.db, a.port, config); print(json.dumps({'url': f'http://127.0.0.1:{a.port}', 'db': a.db}), flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: server.shutdown()
        return
    if a.command == 'bind': print(json.dumps(bind(a.home), ensure_ascii=False, indent=1)); return
    if a.command == 'scenarios': print(json.dumps(scenarios(a.home, a.calls, a.out), ensure_ascii=False, indent=1)); return
    from fde_product.w08.checker import check_log, check_rollback
    if a.command == 'check-rollback':
        r = check_rollback(Path(a.report), Path(a.log) if a.log else None); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(0 if r['passed'] else 1)
    r = check_log(Path(a.log), Path(a.state) if a.state else None); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(0 if r['passed'] else 1)

if __name__ == '__main__': main()
