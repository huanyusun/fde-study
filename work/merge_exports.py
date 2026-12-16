"""合并多份 Promptfoo export 为一份完整 export，交给 import 做全量校验。
用法：python work/merge_exports.py OUT.json FILE1.json FILE2.json ...
选择规则（2026-12-15 定稿）：按 (case_id, repeat_index) 去重；每键取【首条有效行】（先按批次顺序、
行内 run_error 口径判定有效），后批只在先批该键为运行错误或缺证据时才替换；重复行不择优。
provider 崩溃行（无 response）按原始异常归档（错误行可被后续有效/错误行替换）。import 仍逐行全量校验。"""
import json, sys
from pathlib import Path
sys.path[:0] = [str(Path.cwd() / 'platform'), str(Path.cwd() / 'evals')]
from w07.harness import run_error

out, files = Path(sys.argv[1]), sys.argv[2:]


def row_valid(row):
    """行有效性：有 response、非行内 provider 崩溃、且 run_error(output) 为 None（与 W08 评分同口径）。"""
    if not row.get('response'):
        return False, 'no-response-crash'
    o = json.loads(row['response']['output'])
    if o.get('error_code') == 'PROVIDER_CRASH' or o.get('origin') == 'provider_exception':
        return False, 'provider-crash'
    err = run_error(o)
    if err:
        return False, 'run-error:' + str(err)
    return True, ''


merged, order, reasons = {}, [], {}
for f in files:
    rows = json.loads(Path(f).read_text())['results']['results']
    for r in rows:
        case = json.loads(r['vars']['case']); rep = r['vars'].get('repeat_index', 1)
        key = (case['id'], rep)
        valid, why = row_valid(r)
        if key not in merged:
            order.append(key); merged[key] = r
            reasons[key] = f'selected from {Path(f).name} ({why or "valid"})'
            continue
        prev_valid, prev_why = row_valid(merged[key])
        if prev_valid:
            reasons[key] += f'; {Path(f).name} {why or "valid"} not used (first valid kept)'
        elif valid:
            order_replaced = True
            merged[key] = r
            reasons[key] += f'; replaced by {Path(f).name} ({why or "valid"}) [prev: {prev_why}]'
        else:
            merged[key] = r
            reasons[key] += f'; {Path(f).name} {why} replaces previous error [prev: {prev_why}]'
results = [merged[k] for k in order]
Path(out).write_text(json.dumps({'results': {'results': results}}, ensure_ascii=False) + '\n', encoding='utf-8')
for k in order:
    print(k[0] + '-r' + str(k[1]), '->', reasons[k])
print('merged rows:', len(results), '->', out)
