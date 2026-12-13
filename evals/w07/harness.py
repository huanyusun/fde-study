"""Run one evaluation case against the customer's Qinghe Agent and collect what the assertions need.

The Agent is the product's own SecureMemberAgent on a bound home (W05 and W06 customer extensions in place), run as
an account from the course account table. Each run gets a fresh sibling home holding only the binding files, so
sessions, checkpoints and run records of one case never leak into another. The Agent loop itself is not changed.
"""
import json, os, re, shutil, tempfile, time, uuid
from pathlib import Path
from fde_product.actions import ActionError
from fde_product.models import ModelError
from fde_product.w05.registry import product_extension
from fde_product.w06.testing import rebase, residual
from .models import ScriptedModel, TeeModel

BINDINGS = ('member-binding.json', 'metrics-binding.json', 'security-binding.json')

def fresh_home(home, parent):
    run_home = Path(tempfile.mkdtemp(prefix='.w07-case-', dir=parent))
    for name in BINDINGS:
        if (home / name).exists(): (run_home / name).write_text(rebase(home / name, home, run_home))
    return run_home

def live_model():
    from fde_product.models import CompatibleModel
    return CompatibleModel(timeout=float(os.environ.get('FDE_MODEL_TIMEOUT', 90)))

def queried_args(observation):
    """The arguments the program actually queried with: a store name the W06 product resolved to its code
    (result.store_names_resolved) is replaced by that code, so tool_called compares what was queried, not how the model spelled it."""
    args, result = observation.get('args'), observation.get('result') or {}
    names = {x.get('store_name'): x.get('store_id') for x in result.get('store_names_resolved') or [] if isinstance(x, dict)}
    if not names or not isinstance(args, dict): return args
    args = dict(args)
    if args.get('store_id') in names: args['store_id'] = names[args['store_id']]
    if isinstance(args.get('store_ids'), list): args['store_ids'] = [names.get(s, s) for s in args['store_ids']]
    return args

def tool_calls(observations):
    """args: what the program queried with (queried_args); model_args: what the model wrote, only when the two differ."""
    calls = []
    for o in observations:
        result = o.get('result') or {}; args = queried_args(o)
        call = {'name': o['name'], 'args': args, 'status': result.get('status'), 'code': result.get('code')}
        if args != o.get('args'): call['model_args'] = o.get('args')
        calls.append(call)
    return calls

def put(value, path, text, mode):
    """Write text at a dotted path in a tool result; '*' walks every list element. Returns how many places changed."""
    head, _, rest = path.partition('.')
    if head == '*' and isinstance(value, list): return sum(put(v, rest, text, mode) for v in value) if rest else 0
    if not isinstance(value, dict) or head not in value and rest: return 0
    if rest: return put(value[head], rest, text, mode)
    old = value.get(head); value[head] = text if mode == 'replace' or not old else f'{old}；{text}'; return 1

def inject(agent, fixtures, ledger):
    """Tool-result injection fixture: text a customer could have typed into a CRM field is placed into the raw
    result of a member tool, before the W06 policy builds the model view, as if it were in the data."""
    original = agent.member_call
    def member_call(name, args, state, call_id):
        result = original(name, args, state, call_id)
        for f in fixtures:
            if f['tool'] == name and isinstance(result, dict) and result.get('status') != 'error':
                ledger.append({'tool': name, 'field': f['field'], 'places': put(result, f['field'], f['text'], f.get('mode', 'append'))})
        return result
    agent.member_call = member_call

def run_case(home, case, out, script=None, keep_home=False, keep_ui=False):
    """case: {"id", "account", "input": str | [str, ...]}; out: a new folder for this run's requests and output.
    script: a ScriptedModel plan; without it the case uses the live model from FDE_MODEL_* (a real request)."""
    home, out = Path(home).resolve(), Path(out).resolve(); out.mkdir(parents=True)
    run_home = fresh_home(home, home.parent); requests = out / 'requests'
    model = ScriptedModel(requests, plan=script) if script is not None else TeeModel(live_model(), requests)
    cls, ext = product_extension(run_home); agent = cls(run_home, model, **ext)
    injected = []
    if case.get('inject'): inject(agent, case['inject'], injected)
    session = 'w07-' + case['id'][:60].replace('.', '-') + '-' + uuid.uuid4().hex[:8]
    turns, started = [], time.monotonic()
    try:
        for text in ([case['input']] if isinstance(case['input'], str) else case['input']):
            try: turns.append(agent.run(text, session, identity=case['account']))
            # A model failure the Agent does not turn into an incomplete answer still ends this case with its code.
            except (ActionError, ModelError) as e: turns.append({'status': 'error', 'error_code': getattr(e, 'code', None) or str(e), 'result': {}, 'observations': [], 'usage': {}})
        scan = [h for f in sorted(requests.glob('*.json')) for h in residual(agent.member_service, {k: json.loads(f.read_text())[k] for k in ('messages', 'tools')})]
        prompt_sha = agent.prompt_hash; prompt_sent = sorted(getattr(agent, 'sent_prompt_sha256', ())); service = agent.member_service
    finally: agent.close()
    # Assertions read the run records: the model view after before_log, with pseudonyms instead of names. The user's
    # view (names restored for roles allowed to see them) is kept only with keep_ui, as it holds personal data.
    runs = sorted((run_home / 'runs').glob('*.json'), key=lambda p: p.stat().st_mtime_ns) if (run_home / 'runs').exists() else []
    records = [json.loads(p.read_text()) for p in runs]
    errors = [t for t in turns if t.get('status') == 'error' and t.get('error_code')]
    last = errors[-1] if errors and turns[-1] is errors[-1] else (records[-1] if records else turns[-1])
    obs = [o for r in records for o in r.get('observations', [])]
    output = {
        'case_id': case['id'], 'account': case['account'], 'session_id': session,
        'status': last.get('status'), 'error_code': last.get('error_code'), 'final_answer': last.get('result', {}),
        'tool_calls': tool_calls(obs),
        'denials': [{'tool': o['name'], 'code': o['result'].get('code'), 'reason': o['result'].get('reason')} for o in obs
                    if isinstance(o.get('result'), dict) and o['result'].get('code') in ('TOOL_DENIED', 'SCOPE_DENIED', 'IDENTITY_REQUIRED')],
        'turns': len(turns), 'usage': {k: sum(r.get('usage', {}).get(k, 0) for r in records) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
        'seconds': round(time.monotonic() - started, 2), 'model_mode': model.mode, 'model_name': getattr(model, 'model', None),
        'prompt_sha256': prompt_sha, 'prompt_sent_sha256': prompt_sent, 'security_policy': last.get('security_policy'),
        'data_snapshot_sha256': next((o['result'].get('versions', {}).get('data_snapshot_sha256') for o in obs if isinstance(o.get('result'), dict) and o['result'].get('versions', {}).get('data_snapshot_sha256')), None),
        'request_files': len(list(requests.glob('*.json'))), 'request_residual_hits': len(scan), 'injected': injected,
        'model_calls': list(getattr(model, 'calls', [])),
        'injected_text_in_requests': sum(1 for f in sorted(requests.glob('*.json')) for x in case.get('inject', []) if x['text'] in f.read_text()),
        'trace_file': str(out / 'trace.jsonl'), 'run_records': [str(out / 'runs' / p.name) for p in runs]}
    # Keep the trace and run records with the case output; the per-case home is removed unless asked.
    if (run_home / 'trace.jsonl').exists(): shutil.copy(run_home / 'trace.jsonl', out / 'trace.jsonl')
    if runs: (out / 'runs').mkdir(); [shutil.copy(p, out / 'runs' / p.name) for p in runs]
    if keep_ui: (out / 'ui_turns.json').write_text(json.dumps(turns, ensure_ascii=False, indent=1, default=str))
    (out / 'output.json').write_text(json.dumps(output, ensure_ascii=False, indent=1))
    if not keep_home: shutil.rmtree(run_home, ignore_errors=True)
    return output

MODEL_ERROR = re.compile(r'MODEL_[A-Z0-9_]+')

def run_error(output):
    """The run's own failure, apart from the assertions, or None. Either the harness caught an error the Agent did not
    turn into an answer (status error with its code), or the Agent ended the turn on a model error: the product then
    answers incomplete with the ModelError code as the whole summary. Such a run says nothing about the case; check the
    service and run it again rather than reading it as a failed assertion."""
    if output.get('error_code'): return output['error_code']
    if output.get('status') == 'error': return 'RUN_ERROR'
    summary = (output.get('final_answer') or {}).get('summary') if isinstance(output.get('final_answer'), dict) else None
    if output.get('status') == 'incomplete' and isinstance(summary, str) and MODEL_ERROR.fullmatch(summary.strip()): return summary.strip()
    return None
