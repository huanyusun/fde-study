"""补充原始批次、预算和审查期间变动的只读核验。"""
import datetime, hashlib, importlib.util, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT=Path.cwd(); OUT=ROOT/'work/audit-independent-20261215'
sys.path[:0]=[str(ROOT/'platform'),str(ROOT/'evals')]
from w08.run import run_error,grade
from w07.oracle import Oracle
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
data={'at':datetime.datetime.now().astimezone().isoformat()}
data['manifest_customer']={}
for label,folder in [('baseline','work/promptfoo-w08-baseline'),('v1','work/promptfoo-w08-v1'),('v2','work/promptfoo-w08-v2')]:
 a=read(folder+'/prepared.json')['source_manifest']['code']['customer']; b=read('artifacts/w08/runs/'+label+'/run.json')['manifest']['code']['customer']
 data['manifest_customer'][label]={'prepared':a,'imported':b}
spec=importlib.util.spec_from_file_location('audit_conf',ROOT/'customer/w08/confirmation.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
data['budget_existing_3x10_yuan_used_cents']=m._used_coupon_cents({'home':'work/scenarios/duplicate_request'},{'QH-MJ-10':10})
data['action_log_sha256']=sha('artifacts/w08/action_log.jsonl')
data['scenario_log_identical']=Path('artifacts/w08/action_log.jsonl').read_bytes()==Path('work/scenarios/action_log.jsonl').read_bytes()
oracle=Oracle('work/w08-home');receipt=read('work/promptfoo-w08-v2/prepared.json');by_id={c['id']:c for c in receipt['cases']}
data['unexported_earlier_outputs']=[]
selected={ (r['case_id'],r['repeat_index']):r for r in read('artifacts/w08/runs/v2/run.json')['results']}
for stem in ['E8-01-r1-0d011a46','E8-02-r1-83839f18','E8-03-r1-96617f71']:
 p=Path('work/promptfoo-w08-v2/cases')/stem/'output.json';o=read(p);err=run_error(o)
 g=grade(by_id[o['case_id']],o,oracle,1)
 data['unexported_earlier_outputs'].append({'path':str(p),'sha256':sha(p),'run_error':err,'pass':g['pass'],'selected_pass':selected[(o['case_id'],1)]['pass'],'tokens':o['usage']['total_tokens']})
window=[];n=0
for folder in Path('work').glob('promptfoo-w08-*'):
 for p in (folder/'cases').glob('*/requests/*.json'):
  n+=1;t=datetime.datetime.fromtimestamp(p.stat().st_mtime,ZoneInfo('Asia/Shanghai'))
  if 14<=t.hour<18:window.append({'path':str(p),'mtime':t.isoformat()})
data['request_mtime_check']={'files':n,'forbidden_window_matches':window,'limit':'文件时间支持排期核对，不能证明被删除或未留档的请求不存在。'}
frozen=read(OUT/'frozen-hashes.json')['files']
data['changed_since_start']=[{'path':p,'initial':h,'current':sha(p) if Path(p).exists() else None} for p,h in frozen.items() if not Path(p).exists() or sha(p)!=h]
data['formal_limits_equal']=Path('customer/w08/limits.yaml').read_bytes()==Path('work/drafts/limits.formal.yaml').read_bytes()
(OUT/'supplement.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
print(json.dumps(data,ensure_ascii=False,indent=2))
