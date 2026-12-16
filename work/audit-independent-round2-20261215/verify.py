"""第二轮独立离线复验；审查对象只读，输出只写本目录。"""
import copy, hashlib, importlib.util, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

ROOT=Path.cwd(); OUT=ROOT/'work/audit-independent-round2-20261215'
sys.path[:0]=[str(ROOT/'platform'),str(ROOT/'evals')]
from w08 import promptfoo as bridge, provider
from w08.run import grade,run_error
from w07.oracle import Oracle
from w07 import regression
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rows(p):return read(p)['results']['results']
def key(r):return (json.loads(r['vars']['case'])['id'],r['vars'].get('repeat_index',1))
def output(r):return json.loads(r['response']['output']) if r.get('response') else None
def valid(r):return output(r) is not None and run_error(output(r)) is None
receipt=read('work/promptfoo-w08-v2/prepared.json')
base=receipt['source_manifest']
report={'code_sha256':{p:sha(p) for p in ['evals/w08/promptfoo.py','evals/w08/provider.py','customer/w08/connectors.py','customer/w08/confirmation.py']}}

# 直接测试真实准入函数；只替换其快照读取，不改源文件。
changes=[]
for section in ['product','customer','evals']:
 for kind in ['hash','missing','extra-field','type']:
  obj=copy.deepcopy(base)
  obj['code']['w08_evals']['sha256']='AUDIT_NEW_IMPORTER'
  if kind=='hash':obj['code'][section]['sha256']='AUDIT_CHANGED'
  elif kind=='missing':obj['code'].pop(section)
  elif kind=='extra-field':obj['code'][section]['audit_extra']=None
  else:obj['code'][section]=[]
  changes.append((f'code.{section}.{kind}',obj))
for name,mut in [('code.extra-null',lambda o:o['code'].update(audit_extra=None)),
                 ('manifest.extra-null',lambda o:o.update(audit_extra=None)),
                 ('increments.files',lambda o:o['increments'].update(files=999)),
                 ('increments.extra-null',lambda o:o['increments'].update(audit_extra=None)),
                 ('model.config',lambda o:o['config'].update(FDE_MODEL_TIMEOUT='999'))]:
 obj=copy.deepcopy(base);obj['code']['w08_evals']['sha256']='AUDIT_NEW_IMPORTER';mut(obj);changes.append((name,obj))
cases=[]
for name,manifest in changes:
 with patch.object(bridge,'snapshot',return_value=manifest):
  try:bridge.load_prepared('work/promptfoo-w08-v2/prepared.json',True);result='ACCEPT'
  except Exception as exc:result=type(exc).__name__+':'+str(exc).split(':')[0]
 cases.append({'change':name,'result':result})
report['prepared_negative_matrix']=cases

tinycase={'id':'AUDIT','category':'edge','split':'debug','assert':[]}
tinyreceipt={'home':'unused','sets':'unused','increments':'unused','cases':[tinycase],'source_manifest':base}
diskdir=OUT/'source-fixture';diskdir.mkdir(exist_ok=True)
disk={'case_id':'AUDIT','status':'incomplete','usage':{},'final_answer':{}}
(diskdir/'output.json').write_text(json.dumps(disk))
linecases=[]
for name,manifest in changes:
 # 行级比较的方向为旧来源→receipt；旧 W08 哈希必须是登记值。
 evidence=copy.deepcopy(manifest);evidence['code']['w08_evals']['sha256']='ac4264bdc9bda932776a21da98af4871715bf49a7461ce225a7e01e37fa065ef'
 returned={**disk,'_evaluation_source':evidence,'_output_dir':str(diskdir)}
 fixture=OUT/'source-fixture-export.json';fixture.write_text(json.dumps({'results':{'results':[{'vars':{'case':json.dumps(tinycase),'repeat_index':1},'response':{'output':json.dumps(returned)}}]}}))
 with patch.object(bridge,'load_prepared',return_value=tinyreceipt),patch.object(bridge,'grade',side_effect=RuntimeError('AUDIT_REACHED_GRADE')):
  try:bridge.import_export('unused',fixture,OUT/'never-written','audit');result='UNEXPECTED_COMPLETE'
  except Exception as exc:result=str(exc).split(':')[0]
 linecases.append({'change':name,'result':result})
report['row_negative_matrix']=linecases

calls=[]
def stop_prepared(*args,**kwargs):
 calls.append({'args':list(args),'kwargs':kwargs});raise ValueError('AUDIT_STOP_BEFORE_HARNESS')
with patch.object(provider,'load_prepared',side_effect=stop_prepared):
 try:provider.call_api('',{'config':{'prepared':'audit'}},{})
 except ValueError:pass
report['provider_default_calls']=calls

paths=['work/promptfoo-w08-v2-attempt1/export.json','work/promptfoo-w08-v2-attempt2/disk-rebuilt-export.json',
       'work/promptfoo-w08-v2/misfire-rebuilt-export.json','work/promptfoo-w08-v2-resume/export.json','work/promptfoo-w08-v2-resume2/export.json']
history=defaultdict(list);chosen={}
for p in paths:
 for r in rows(p):
  k=key(r);o=output(r);entry={'batch':p,'valid':valid(r),'error':run_error(o) if o else str(r.get('error'))[:80]}
  if o:
   source=Path(o['_output_dir'])/'output.json'
   if not source.exists() and 'attempt1' in p:source=Path('work/promptfoo-w08-v2-attempt1/cases')/Path(o['_output_dir']).name/'output.json'
   entry.update(path=str(source),sha256=sha(source),export_matches_disk=read(source)=={x:v for x,v in o.items() if not x.startswith('_')})
  history[k].append(entry)
  if k not in chosen or not valid(chosen[k]):chosen[k]=r
merged={key(r):r for r in rows('work/promptfoo-w08-v2/merged-v2.json')}
issues=[]
for k,r in chosen.items():
 a,b=output(r),output(merged[k])
 if a and b:
  if {x:v for x,v in a.items() if not x.startswith('_')}!={x:v for x,v in b.items() if not x.startswith('_')}:issues.append(k)
 elif a!=b:issues.append(k)
report['selection']={'keys':len(chosen),'mismatch_keys':issues,'history_entries':sum(map(len,history.values())),
                     'round_count_distribution':dict(Counter(map(len,history.values()))),
                     'selected_attempt1':sum('attempt1' in output(r).get('_output_dir','') for r in merged.values() if output(r))}
(OUT/'full-history.json').write_text(json.dumps({f'{k[0]}-r{k[1]}':v for k,v in history.items()},ensure_ascii=False,indent=2))
report['submitted_inventory_round_counts']=dict(Counter(len(v['rounds']) for v in read('work/recalibration/v2-inventory.json')['per_key'].values()))

# 本地 Oracle 只读已有数据；重算全部所选行，无模型、无外部营销调用。
oracle=Oracle('work/w08-home');byid={c['id']:c for c in receipt['cases']}
run=read('artifacts/w08/runs/v2/run.json');saved={(r['case_id'],r['repeat_index']):r for r in run['results']}
regraded=[];grade_issues=[]
for k,r in merged.items():
 o=output(r)
 if o and o.get('error_code')!='PROVIDER_CRASH':
  g=grade(byid[k[0]],o,oracle,k[1]);regraded.append(g)
  if any(g.get(f)!=saved[k].get(f) for f in ['pass','error_code','assertions','usage','seconds']):grade_issues.append(k)
 else:regraded.append(saved[k])
report['regrade']={'rows':len(regraded),'passed':sum(r['pass'] for r in regraded),'errors':dict(Counter(r['error_code'] for r in regraded if r['error_code'])),'mismatches':grade_issues,
                   'tokens':sum(r['usage']['total_tokens'] for r in regraded),'seconds':sum(r.get('seconds') or 0 for r in regraded)}
baseline=read('artifacts/w08/runs/baseline/run.json');rr=regression.report(baseline,{**run,'results':regraded})
submitted=read('artifacts/w08/regression_report.json')
report['regression']={'adopt':rr['adopt'],'gates':rr['gates'],'matches_submitted':all(rr[k]==submitted[k] for k in ['adopt','gates','groups','manifest_differences'])}

# 不恢复当前源文件，在内存用包内脚手架替换三文件计算历史树哈希。
pkg=ROOT/'downloads/w08/engine-staging/fde-student-w08-action-candidate-20261029.15'
h=hashlib.sha256();n=0
for p in sorted(p for p in ROOT.glob('customer/**/*') if p.is_file() and '__pycache__' not in p.parts):
 rel=p.relative_to(ROOT);src=pkg/rel if str(rel) in {'customer/w08/connectors.py','customer/w08/confirmation.py','customer/w08/limits.yaml'} else p
 h.update(rel.as_posix().encode()+b'\0'+src.read_bytes().replace(b'\r\n',b'\n')+b'\0');n+=1
report['baseline_package_reconstruction']={'sha256':h.hexdigest(),'files':n,'receipt':read('work/promptfoo-w08-baseline/prepared.json')['source_manifest']['code']['customer'],'imported':baseline['manifest']['code']['customer']}
report['manifest_receipt_matches']={}
for label,prepared in [('baseline','work/promptfoo-w08-baseline/prepared.json'),('v2','work/promptfoo-w08-v2/prepared.json')]:
 m=read('artifacts/w08/runs/'+label+'/run.json')['manifest'];expected=read(prepared)['source_manifest'];actual={k:v for k,v in m.items() if k not in ['label','importer']};expected={k:v for k,v in expected.items() if k!='label'}
 report['manifest_receipt_matches'][label]=actual==expected
(OUT/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False,indent=2))
