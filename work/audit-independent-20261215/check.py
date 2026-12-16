"""独立离线核验：只读审查对象，结果只写入本审查目录，不调用模型。"""
import copy, hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

ROOT = Path.cwd()
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w08 import promptfoo as bridge
from w08.run import run_error, grade
from w07.oracle import Oracle

OUT = ROOT / 'work/audit-independent-20261215'
def read(p): return json.loads(Path(p).read_text())
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def key(r): return (r['case_id'], r['repeat_index'])
def exrows(p): return read(p)['results']['results']
def exkey(r): return (json.loads(r['vars']['case'])['id'], r['vars'].get('repeat_index', 1))
def output(r): return json.loads(r['response']['output']) if r.get('response') else None
def valid(r):
    o = output(r)
    return o is not None and not run_error(o)

result = {'source_code_sha256': sha('evals/w08/promptfoo.py')}
receipt = read('work/promptfoo-w08-v2/prepared.json')
expected = {(c['id'], n) for c in receipt['cases'] for n in range(1, c.get('repeat', 1)+1)}
result['runs'] = {}
for label in ['baseline', 'v1', 'v2']:
    folder = Path('artifacts/w08/runs') / label
    run = read(folder / 'run.json')
    counts = Counter(key(r) for r in run['results'])
    issues = []
    for r in run['results']:
        p = folder / f"{r['case_id']}-r{r['repeat_index']}" / 'output.json'
        if r['error_code'] == 'PROVIDER_CRASH':
            crash = folder / 'provider_crash' / f"{r['case_id']}-r{r['repeat_index']}.json"
            if not crash.exists() or r['pass'] or r['assertions']: issues.append(['crash', key(r)])
        elif not p.exists(): issues.append(['missing-output', key(r)])
        else:
            o = read(p)
            if o['case_id'] != r['case_id']: issues.append(['wrong-case', key(r)])
            if run_error(o) != r['error_code']: issues.append(['wrong-error', key(r), run_error(o)])
    result['runs'][label] = {'rows': len(run['results']), 'unique': len(counts),
        'duplicates': [k for k,v in counts.items() if v > 1],
        'missing_full49': sorted(expected-set(counts)), 'issues': issues,
        'passed': sum(r['pass'] for r in run['results']),
        'errors': dict(Counter(r['error_code'] for r in run['results'] if r['error_code'])),
        'selected_tokens': sum((r.get('usage') or {}).get('total_tokens',0) for r in run['results']),
        'selected_seconds': sum(r.get('seconds') or 0 for r in run['results'])}

# 模拟快照，不改实际代码：受保护 code 子节变化应拒绝。
drift=[]
for section in ['product','customer','evals']:
    current=copy.deepcopy(receipt['source_manifest'])
    current['code']['w08_evals']['sha256']='new-importer'
    current['code'][section]['sha256']='AUDIT_CHANGED'
    with patch.object(bridge,'snapshot',return_value=current):
        try: bridge.load_prepared('work/promptfoo-w08-v2/prepared.json',True); outcome='ACCEPTED'
        except ValueError as e: outcome=str(e)
    drift.append({'changed': 'code.'+section, 'outcome': outcome})
result['drift_load_prepared']=drift

merged=exrows('work/promptfoo-w08-v2/merged-v2.json')
result['merged_hash']=sha('work/promptfoo-w08-v2/merged-v2.json')
result['merged_disk_issues']=[]
for r in merged:
    o=output(r)
    if not o or o.get('origin')=='provider_exception': continue
    disk=Path(o['_output_dir'])/'output.json'
    portable=Path('artifacts/w08/runs/v2')/f'{exkey(r)[0]}-r{exkey(r)[1]}'/'output.json'
    if read(disk)!={k:v for k,v in o.items() if not k.startswith('_')} or sha(disk)!=sha(portable):
        result['merged_disk_issues'].append(exkey(r))

# 行级准入复现：其他 code 子节改变仍走到了 grade，证明未被来源检查拒绝。
r=copy.deepcopy(next(r for r in merged if valid(r)))
o=output(r)
o['_evaluation_source']=copy.deepcopy(receipt['source_manifest'])
o['_evaluation_source']['code']['w08_evals']['sha256']='ac4264bdc9bda932776a21da98af4871715bf49a7461ce225a7e01e37fa065ef'
o['_evaluation_source']['code']['customer']['sha256']='AUDIT_CHANGED'
r['response']['output']=json.dumps(o,ensure_ascii=False)
fixture=OUT/'nested-source-fixture.json'
fixture.write_text(json.dumps({'results':{'results':[r]}},ensure_ascii=False))
with patch.object(bridge,'load_prepared',return_value=receipt), patch.object(bridge,'grade',side_effect=RuntimeError('AUDIT_REACHED_GRADE')), patch.object(bridge,'Oracle',return_value=None):
    try: bridge.import_export('unused',fixture,OUT/'never-created','audit'); line_outcome='UNEXPECTED_COMPLETE'
    except (RuntimeError,ValueError) as e: line_outcome=str(e)
result['drift_row_import']=line_outcome

round_paths=['work/promptfoo-w08-v2-attempt1/export.json','work/promptfoo-w08-v2-attempt2/disk-rebuilt-export.json','work/promptfoo-w08-v2-resume/export.json','work/promptfoo-w08-v2-resume2/export.json']
history=defaultdict(list)
result['rounds']=[]
for p in round_paths:
    rows=exrows(p)
    result['rounds'].append({'path':p,'sha256':sha(p),'rows':len(rows),'valid':sum(valid(r) for r in rows),
        'tokens':sum((output(r) or {}).get('usage',{}).get('total_tokens',0) for r in rows)})
    for r in rows: history[exkey(r)].append((p,r))
selected={exkey(r):r for r in merged}
selection=[]
oracle=Oracle('work/w08-home')
by_id={c['id']:c for c in receipt['cases']}
for k,rows in history.items():
    first=next(((p,r) for p,r in rows if valid(r)),None)
    if first and output(first[1])['_output_dir']!=output(selected[k]).get('_output_dir'):
        f=grade(by_id[k[0]],output(first[1]),oracle,k[1])
        s=grade(by_id[k[0]],output(selected[k]),oracle,k[1])
        selection.append({'key':k,'first_source':first[0],'first_dir':output(first[1])['_output_dir'],
            'selected_dir':output(selected[k])['_output_dir'],'first_pass':f['pass'],'selected_pass':s['pass']})
result['not_first_valid']=selection
a=read(round_paths[0].replace('export.json','prepared.json'))
b=receipt
result['attempt_manifest_differences']=bridge.versions.differences(a['source_manifest'],b['source_manifest'])
result['attempt_cases_equal']=a['cases']==b['cases']
result['inventory_round_counts']=dict(Counter(len(v['rounds']) for v in read('work/recalibration/v2-inventory.json')['per_key'].values()))
result['raw_output_totals']=[]
for folder in sorted(Path('work').glob('promptfoo-w08-*')):
    files=list((folder/'cases').glob('*/output.json'))
    if not files: continue
    outputs=[read(p) for p in files]
    result['raw_output_totals'].append({'dir':str(folder),'rows':len(outputs),'valid':sum(not run_error(o) for o in outputs),
        'tokens':sum(o.get('usage',{}).get('total_tokens',0) for o in outputs),
        'seconds':sum(o.get('seconds') or 0 for o in outputs),
        'zero_usage_crashes':sum(o.get('origin')=='provider_exception' for o in outputs)})
(OUT/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in result.items() if k not in ['raw_output_totals']},ensure_ascii=False,indent=2))
