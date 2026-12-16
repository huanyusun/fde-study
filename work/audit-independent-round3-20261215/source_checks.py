"""第二轮独立离线复验；审查对象只读，输出只写本目录。"""
import copy, hashlib, importlib.util, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

ROOT=Path.cwd(); OUT=ROOT/'work/audit-independent-round3-20261215'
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


(OUT/'matrix.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False,indent=2))
