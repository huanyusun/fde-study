"""Promptfoo Python provider: runs one W07 case on the customer's Qinghe Agent and returns the harness output.

Config (promptfooconfig.yaml, providers[].config): home (the bound W06 home), out (a folder for run outputs),
script (optional JSON file {case_id: plan} for the zero-request ScriptedModel; without it the live model in
FDE_MODEL_* is used, which sends real requests). The case itself travels in vars.case (cases.to_promptfoo).
"""
import json, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07.harness import run_case

def call_api(prompt, options, context):
    config = options.get('config', {}); case = json.loads(context['vars']['case'])
    base = Path(config.get('base', ROOT)); home = (base / config['home']).resolve(); out = (base / config['out']).resolve()
    script = json.loads((base / config['script']).read_text()).get(case['id']) if config.get('script') else None
    if config.get('script') and script is None: return {'error': 'NO_SCRIPT_FOR_CASE:' + case['id']}
    target = out / f"{case['id']}-r{context['vars'].get('repeat_index', 1)}-{uuid.uuid4().hex[:6]}"
    result = run_case(home, case, target, script=script)
    u = result['usage']
    return {'output': json.dumps(result, ensure_ascii=False),
            'tokenUsage': {'total': u['total_tokens'], 'prompt': u['prompt_tokens'], 'completion': u['completion_tokens']},
            # Promptfoo's cache key does not cover the Agent code, and repeats carry no index of their own: run with
            # --no-cache and keep the case, category, repeat and versions here so the checker can group the results.
            'metadata': {'case_id': case['id'], 'category': case['category'], 'split': case['split'], 'repeat_index': context['vars'].get('repeat_index', 1),
                         'prompt_sha256': result['prompt_sha256'], 'prompt_sent_sha256': result.get('prompt_sent_sha256'), 'security_policy': (result.get('security_policy') or {}).get('ref'),
                         'model_name': result['model_name'], 'model_mode': result['model_mode'], 'seconds': result['seconds'], 'output_dir': str(target)}}
