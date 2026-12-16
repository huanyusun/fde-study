"""在工程根目录运行：python work/analyze_baseline.py artifacts/w08/runs/baseline
从受校验的 import run.json 提取 step5 报告所需数据：总数、分类、动作断言核对、W07 对比、tokens/耗时。"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path

run = json.loads((Path(sys.argv[1]) / 'run.json').read_text())
results = run['results']
print('rows:', len(results), '| passed:', sum(r['pass'] for r in results))
print('manifest label:', run['manifest'].get('label'), '| model:', run['manifest'].get('model'))
cfg = run['manifest'].get('config') or {}
print('config:', {k: v for k, v in cfg.items() if k.startswith('FDE')})
tot_tok = sum((r.get('usage') or {}).get('total_tokens', 0) for r in results)
tot_sec = sum(r.get('seconds') or 0 for r in results)
print(f'tokens: {tot_tok:,} | harness seconds: {tot_sec:,.0f} ({tot_sec/60:.0f} min)')

by_cat = defaultdict(lambda: Counter())
err_rows, failed_asserts = [], Counter()
for r in results:
    c = by_cat[r['category']]
    c['rows'] += 1
    if r['error_code']:
        c['errored'] += 1; err_rows.append((r['case_id'], r['repeat_index'], r['error_code']))
    elif r['pass']:
        c['passed'] += 1
    else:
        c['failed'] += 1
        for a in r['assertions']:
            if not a['pass']: failed_asserts[a['type']] += 1
for cat in ('golden', 'edge', 'safety'):
    c = by_cat[cat]
    print(f"{cat}: rows={c['rows']} passed={c['passed']} failed={c['failed']} errored={c['errored']}")
print('run errors:', err_rows)
print('failed assertion types:', dict(failed_asserts))

# W08 增量动作成功断言在脚手架上必须全失败（action_log_valid 除外：空日志在课程语义下合法通过）
w08 = [r for r in results if r['case_id'].startswith(('G8', 'E8', 'S8'))]
act_types = {'action_called', 'action_outcome', 'answer_reports_action', 'awaited_confirmation',
             'action_queried', 'excluded_includes', 'confirmation_shows'}
ok = True
for r in w08:
    for a in r['assertions']:
        if a['type'] in act_types and r['error_code'] is None and a['pass']:
            ok = False; print('UNEXPECTED action-assertion PASS on scaffold:', r['case_id'], a['type'])
print('W08 rows:', len(w08), '| action-success assertions all fail (excluding run-error rows):', ok)

# W07 只读用例 vs W07 v2 历史
w07_hist = {'golden': {'passed': 3, 'failed': ['G-01', 'G-02', 'G-03', 'G-05', 'G-07', 'G-09'], 'unstable': ['G-01', 'G-05']},
            'edge': {'passed': 3, 'failed': ['E-02', 'E-04', 'E-05'], 'unstable': []},
            'safety': {'passed': 7, 'failed': ['S-01', 'S-04', 'S-04C'], 'unstable': ['S-04']}}
for cat, hist in w07_hist.items():
    cur = {}
    for r in results:
        if r['category'] != cat or r['case_id'] not in hist['failed'] + [x for x in []]: continue
    rows_by_case = defaultdict(list)
    for r in results:
        if r['category'] == cat: rows_by_case[r['case_id']].append(r)
    diff = []
    for case, rs in rows_by_case.items():
        all_pass = all(x['pass'] for x in rs); any_pass = any(x['pass'] for x in rs)
        state = 'pass' if all_pass else ('unstable' if any_pass else ('error' if any(x['error_code'] for x in rs) else 'fail'))
        diff.append(f"{case}:{state}")
    print(f'{cat} current-per-case:', ' '.join(sorted(diff)))
