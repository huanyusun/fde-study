"""Promptfoo provider using W08's isolated marketing Mock and confirmation harness."""
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import versions
from w08.harness import run_case
from w08.promptfoo import load_prepared


def call_api(prompt, options, context):
    config = options['config']
    receipt = load_prepared(config['prepared'])
    case = json.loads(context['vars']['case'])
    if case not in receipt['cases']:
        raise ValueError('CASE_NOT_PREPARED')
    repeat = context['vars'].get('repeat_index', 1)
    if not isinstance(repeat, int) or not 1 <= repeat <= case.get('repeat', 1):
        raise ValueError('REPEAT_NOT_PREPARED')
    script = None
    if config.get('script'):
        path = Path(config['script'])
        if versions.sha_bytes(path.read_bytes()) != receipt['script_sha256']:
            raise ValueError('SCRIPT_CHANGED')
        script = json.loads(path.read_text())[case['id']]
    elif receipt['script_sha256'] is not None:
        raise ValueError('SCRIPT_REQUIRED: refusing to fall back to live requests')
    target = Path(config['out']) / f"{case['id']}-r{repeat}-{uuid.uuid4().hex[:8]}"
    output = run_case(receipt['home'], case, target, script=script)
    output['_evaluation_source'] = receipt['source_manifest']
    output['_output_dir'] = str(target.resolve())
    usage = output['usage']
    return {'output': json.dumps(output, ensure_ascii=False),
            'tokenUsage': {'total': usage['total_tokens'], 'prompt': usage['prompt_tokens'],
                           'completion': usage['completion_tokens']},
            'metadata': {'case_id': case['id'], 'repeat_index': repeat, 'output_dir': str(target.resolve())}}
