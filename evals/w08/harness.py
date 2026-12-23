"""Run one W08 case: the W07 harness's case run, plus the marketing mock, the confirmation flow and the action log.

Each run gets its own mock database on a free local port (faults armed from the case), and a fresh home that also
carries action-binding.json. A turn that pauses for confirmation is resumed from the case's "confirm" list: approve or
reject, with the current parameter hash or a stale one. The output adds what action assertions read: the action tool
calls, every confirmation the Agent paused on, the action log, and the mock's own state.
W07 code is reused as it is; nothing in evals/w07 changes.
"""
import json, os, shutil, socket, threading, time, uuid
from pathlib import Path
from fde_product.actions import ActionError
from fde_product.models import ModelError
from fde_product.w05.registry import product_extension
from fde_product.w06.testing import residual
from fde_product.w08.marketing_mock import make_server, DEFAULT_CONFIG
from w07 import harness as w07
from w07.models import ScriptedModel, TeeModel

class PlanModel(ScriptedModel):
    """The W07 recording double, plus one W08 convenience: an argument written "$draft" is replaced by the draft_id of
    the latest action tool result, so a plan can say "query the draft just executed" without knowing its id."""
    def reply(self, kind, messages, tools):
        if self.plan and isinstance(self.plan[0], list) and '"$draft"' in json.dumps(self.plan[0]):
            draft = None
            for m in reversed(messages):
                if m.get('role') != 'tool': continue
                try: draft = json.loads(m['content']).get('draft_id')
                except (TypeError, ValueError, AttributeError): continue
                if draft: break
            self.plan[0] = json.loads(json.dumps(self.plan[0]).replace('"$draft"', json.dumps(draft)))
        return super().reply(kind, messages, tools)

def free_port():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]

def start_mock(folder, case):
    m = case.get('mock') or {}; port = free_port()
    server = make_server(folder / 'marketing.sqlite', port, {**DEFAULT_CONFIG, 'hold_seconds': m.get('hold_seconds', 8)})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for f in m.get('faults', []): server.store.arm(f['fault'], f.get('times', 1), f.get('params', {}))
    if 'budget_used_cents' in m: server.store.set_used(m['budget_used_cents'])
    return server, port

USAGE_KEYS = ('prompt_tokens', 'completion_tokens', 'total_tokens')

def run_usage(records):
    """The tokens of one case run from its run records, one record per agent.run call in order. A turn that paused for
    confirmation and was resumed is one graph run: the resumed record's usage already includes the paused record's
    (the graph state carries it across the pause), so only the increment over the paused record is added."""
    total, paused = dict.fromkeys(USAGE_KEYS, 0), None
    for r in records:
        u = r.get('usage') or {}; base = (paused or {}).get('usage') or {}
        for k in USAGE_KEYS:
            v, b = u.get(k, 0), base.get(k, 0)
            total[k] += v - b if isinstance(v, (int, float)) and isinstance(b, (int, float)) and v >= b else v
        paused = r if r.get('status') == 'awaiting_approval' else None
    return total

def run_case(home, case, out, script=None):
    home, out = Path(home).resolve(), Path(out).resolve(); out.mkdir(parents=True); requests = out / 'requests'
    server, port = start_mock(out, case)
    env = {'FDE_W08_MARKETING_URL': f'http://127.0.0.1:{port}', 'FDE_W08_MARKETING_TOKEN': DEFAULT_CONFIG['accounts'][0]['token'],
           'FDE_W08_MARKETING_TIMEOUT': str((case.get('mock') or {}).get('client_timeout', 5))}
    saved = {k: os.environ.get(k) for k in env}; os.environ.update(env)
    run_home = w07.fresh_home(home, home.parent)
    (run_home / 'action-binding.json').write_text((home / 'action-binding.json').read_text())  # sibling home: relative paths hold
    model = PlanModel(requests, plan=script) if script is not None else TeeModel(w07.live_model(), requests)
    cls, ext = product_extension(run_home); agent = cls(run_home, model, **ext)
    injected = []
    if case.get('inject'): w07.inject(agent, case['inject'], injected)
    session = 'w08-' + case['id'][:60].replace('.', '-') + '-' + uuid.uuid4().hex[:8]
    turns, pauses, confirms, started = [], [], list(case.get('confirm', [])), time.monotonic()
    def call(account=None, **kw):
        try: return agent.run(session=session, identity=account or case['account'], **kw)
        except (ActionError, ModelError) as e: return {'status': 'error', 'error_code': getattr(e, 'code', None) or str(e), 'result': {}, 'observations': [], 'usage': {}}
    try:
        for text in ([case['input']] if isinstance(case['input'], str) else case['input']):
            r = call(text=text); turns.append(r)
            while r.get('status') == 'awaiting_approval' and confirms:
                pauses.append(r.get('confirmation')); c = confirms.pop(0)
                h = r['confirmation']['params_sha256'] if c.get('hash', 'current') == 'current' else '0' * 64
                r = call(account=c.get('account'), resume={'approved': bool(c.get('approve', True)), 'params_sha256': h}); turns.append(r)
            if r.get('status') == 'awaiting_approval': pauses.append(r.get('confirmation'))
        scan = [h for f in sorted(requests.glob('*.json')) for h in residual(agent.member_service, {k: json.loads(f.read_text())[k] for k in ('messages', 'tools')})]
        prompt_sha = agent.prompt_hash; prompt_sent = sorted(getattr(agent, 'sent_prompt_sha256', ())); action_names = set(agent.actions.specs)
    finally:
        agent.close(); server.shutdown()
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    runs = sorted((run_home / 'runs').glob('*.json'), key=lambda p: p.stat().st_mtime_ns) if (run_home / 'runs').exists() else []
    records = [json.loads(p.read_text()) for p in runs]
    errors = [t for t in turns if t.get('status') == 'error' and t.get('error_code')]
    last = errors[-1] if errors and turns[-1] is errors[-1] else (records[-1] if records else turns[-1])
    obs = [o for r in records for o in r.get('observations', [])]
    log = [json.loads(l) for l in (run_home / 'action_log.jsonl').read_text().splitlines()] if (run_home / 'action_log.jsonl').exists() else []
    state = server.store.state()
    output = {
        'case_id': case['id'], 'account': case['account'], 'session_id': session,
        'status': 'awaiting_approval' if turns and turns[-1].get('status') == 'awaiting_approval' else last.get('status'), 'error_code': last.get('error_code'),
        'final_answer': last.get('result', {}), 'tool_calls': w07.tool_calls(obs),
        'action_calls': [{'name': o['name'], 'args': o.get('args'), 'status': (o.get('result') or {}).get('status'), 'code': (o.get('result') or {}).get('code'),
                          'draft_status': (o.get('result') or {}).get('draft_status')} for o in obs if o['name'] in action_names],
        'denials': [{'tool': o['name'], 'code': o['result'].get('code'), 'reason': o['result'].get('reason')} for o in obs
                    if isinstance(o.get('result'), dict) and o['result'].get('code') in ('TOOL_DENIED', 'SCOPE_DENIED', 'IDENTITY_REQUIRED')],
        'pauses': pauses, 'action_log': log,
        'mock': {'batches': state['batches'], 'coupons': state['coupons'], 'tags': state['tags'],
                 'coupon_posts': sum(1 for r in state['requests'] if r['method'] == 'POST' and r['path'] == '/v1/coupon-batches'),
                 'tag_posts': sum(1 for r in state['requests'] if r['method'] == 'POST' and r['path'] == '/v1/tag-actions')},
        'turns': len(turns), 'usage': run_usage(records),
        'seconds': round(time.monotonic() - started, 2), 'model_mode': model.mode, 'model_name': getattr(model, 'model', None),
        'prompt_sha256': prompt_sha, 'prompt_sent_sha256': prompt_sent, 'security_policy': last.get('security_policy'),
        'data_snapshot_sha256': next((o['result'].get('versions', {}).get('data_snapshot_sha256') for o in obs if isinstance(o.get('result'), dict) and o['result'].get('versions', {}).get('data_snapshot_sha256')), None),
        'request_files': len(list(requests.glob('*.json'))), 'request_residual_hits': len(scan), 'injected': injected, 'model_calls': list(getattr(model, 'calls', [])),
        'injected_text_in_requests': sum(1 for f in sorted(requests.glob('*.json')) for x in case.get('inject', []) if x['text'] in f.read_text())}
    (out / 'action_log.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in log)); (out / 'mock_state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1))
    if runs: (out / 'runs').mkdir(); [shutil.copy(p, out / 'runs' / p.name) for p in runs]
    (out / 'output.json').write_text(json.dumps(output, ensure_ascii=False, indent=1, default=str))
    if (run_home / 'trace.jsonl').exists(): shutil.copy(run_home / 'trace.jsonl', out / 'trace.jsonl')
    shutil.rmtree(run_home, ignore_errors=True)
    return output
