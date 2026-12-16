"""v2 全历史台账：直接读五批真实输入（attempt1 export、attempt2 磁盘重建、误杀批重建、resume1 export、
resume2 export），不经过 merged 去重，逐键列出全部轮次、run_error 分类、输出哈希、批次来源与选择理由
（每键首条有效行优先，补跑只替换运行错误行）。
attempt1 的输出目录在 export 之后被移存到 attempt1/cases：台账解析移存位置读真实文件，
同时保留 original_output_dir（export 原始路径）不改动原 export。
30 条 EVALUATION_SOURCE_CHANGED 准入拒绝占位显式标记为「未跑模型」，与 provider crash 区分。
用法：python work/recalibration/v2_inventory.py <输出清单.json>。不调模型。"""
import hashlib
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path.cwd() / 'platform'), str(Path.cwd() / 'evals')]
from w07.harness import run_error  # noqa: E402

BATCHES = [
    ('attempt1', 'work/promptfoo-w08-v2-attempt1/export.json', 'work/promptfoo-w08-v2-attempt1/cases'),
    ('attempt2-rebuilt', 'work/promptfoo-w08-v2-attempt2/disk-rebuilt-export.json', None),
    ('misfire-rebuilt', 'work/promptfoo-w08-v2/misfire-rebuilt-export.json', None),
    ('resume1', 'work/promptfoo-w08-v2-resume/export.json', None),
    ('resume2', 'work/promptfoo-w08-v2-resume2/export.json', None),
]
MOVED_PREFIX = str(Path('work/promptfoo-w08-v2/cases').resolve()) + '/'  # attempt1 export 里记录的搬迁前路径（绝对形式）

def resolve_dir(row, moved_cases_dir):
    """解析行的真实输出目录：export 原路径存在用原路径；否则查 attempt1 移存目录。"""
    if not row.get('response'):
        return None, None
    o = json.loads(row['response']['output'])
    original = o.get('_output_dir')
    actual = original
    if moved_cases_dir and original and original.startswith(MOVED_PREFIX):
        candidate = Path(moved_cases_dir) / Path(original).name
        if (candidate / 'output.json').exists():
            actual = str(candidate)
    return original, actual

def classify(row):
    if not row.get('response'):
        reason = str(row.get('error') or '')
        if 'EVALUATION_SOURCE_CHANGED' in reason:
            return 'admission-refused', None, '准入拒绝，未跑模型'
        return 'no-response-crash', None, None
    o = json.loads(row['response']['output'])
    if o.get('error_code') == 'PROVIDER_CRASH' or o.get('origin') == 'provider_exception':
        return 'provider-crash', o, None
    err = run_error(o)
    if err:
        return f'run_error:{err}', o, None
    return 'valid', o, None

def main():
    receipt = json.loads(Path('work/promptfoo-w08-v2/prepared.json').read_text())
    expected = {(c['id'], rep) for c in receipt['cases'] for rep in range(1, c.get('repeat', 1) + 1)}
    ledger, selection = [], {}
    for batch, path, moved in BATCHES:
        rows = json.loads(Path(path).read_text())['results']['results']
        for row in rows:
            case = json.loads(row['vars']['case'])
            rep = row['vars'].get('repeat_index', 1)
            key = f'{case["id"]}-r{rep}'
            kind, o, note = classify(row)
            entry = {'batch': batch, 'kind': kind, 'output_sha256': None,
                     'original_output_dir': None, 'resolved_output_dir': None,
                     'tokens': 0, 'seconds': None, 'note': note}
            if o:
                original, actual = resolve_dir(row, moved)
                disk = Path(actual) / 'output.json' if actual else None
                entry.update({'output_sha256': hashlib.sha256(disk.read_bytes()).hexdigest() if disk and disk.exists() else None,
                              'original_output_dir': original,
                              'resolved_output_dir': actual,
                              'tokens': (o.get('usage') or {}).get('total_tokens', 0),
                              'seconds': o.get('seconds')})
                if moved and actual != original:
                    entry['note'] = '输出目录已移存到 attempt1/cases；original_output_dir 为 export 原始路径'
            ledger.append({'key': key, **entry})
            prev = selection.get(key)
            if prev is None:
                selection[key] = {'selected': entry, 'reason': f'first row in ledger ({batch}, {kind})'}
            elif prev['selected']['kind'] == 'valid':
                selection[key]['reason'] += f'; {batch} {kind} not used (first valid kept)'
            elif kind == 'valid':
                selection[key] = {'selected': entry, 'reason': f'{batch} valid replaces earlier error ({prev["selected"]["kind"]})'}
            else:
                selection[key]['reason'] = selection[key].get('reason', '') + f'; {batch} {kind} replaces earlier error'
    keys = sorted(selection)
    present_keys = {(k.rsplit('-r', 1)[0], int(k.rsplit('-r', 1)[1])) for k in keys}
    missing = sorted(f'{c}-r{r}' for c, r in expected - present_keys)
    out = {'inputs_total': len(ledger),
           'batches': {b: sum(1 for x in ledger if x['batch'] == b) for b, _, _ in BATCHES},
           'keys_expected': len(expected), 'keys_present': len(keys), 'missing': missing,
           'not_run_model_count': sum(1 for x in ledger if x['kind'] == 'admission-refused'),
           'summary': {'valid_keys': sum(1 for v in selection.values() if v['selected']['kind'] == 'valid'),
                       'error_keys': sum(1 for v in selection.values() if v['selected']['kind'] != 'valid')},
           'ledger': ledger,
           'per_key': {k: {'rounds': [x for x in ledger if x['key'] == k], **selection[k]} for k in keys}}
    Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({'inputs': len(ledger), 'batches': out['batches'], 'keys': len(keys),
                      'missing': missing, 'not_run_model': out['not_run_model_count'], **out['summary']}, ensure_ascii=False))

if __name__ == '__main__':
    main()
