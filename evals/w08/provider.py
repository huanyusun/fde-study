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
    # 默认严格：源与 prepared 指纹任何差异都拒绝。审计迁移只在导入侧显式开启。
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
    try:
        output = run_case(receipt['home'], case, target, script=script)
    except Exception as exc:  # provider 侧崩溃：如实归档为错误行，不产出任何模型响应，也不写入任何成功断言。
        import traceback
        target.mkdir(parents=True, exist_ok=True)
        output = {'case_id': case['id'], 'account': case.get('account'), 'session_id': None,
                  'status': 'error', 'error_code': 'PROVIDER_CRASH', 'model_calls': [], 'action_calls': [], 'pauses': [],
                  'action_log': [], 'mock': {}, 'final_answer': None, 'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0},
                  'seconds': None, 'origin': 'provider_exception',
                  'provider_error': {'name': type(exc).__name__, 'message': str(exc)[:4000], 'traceback': traceback.format_exc()[:8000]}}
        (target / 'output.json').write_text(json.dumps(output, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    output['_evaluation_source'] = receipt['source_manifest']
    output['_output_dir'] = str(target.resolve())
    usage = output['usage']
    return {'output': json.dumps(output, ensure_ascii=False),
            'tokenUsage': {'total': usage['total_tokens'], 'prompt': usage['prompt_tokens'],
                           'completion': usage['completion_tokens']},
            'metadata': {'case_id': case['id'], 'repeat_index': repeat, 'output_dir': str(target.resolve())}}
