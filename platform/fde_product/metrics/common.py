"""Shared file and model IO; no instructor configuration discovery."""
import hashlib,json,re,time
from pathlib import Path
from ..models import CompatibleModel,ModelError

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def dump(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False,default=str)+'\n',newline='\n')
def read(path):return json.loads(Path(path).read_text())
def library_digest(folder):
 # Recorded in dataset.json at load and returned as catalog_sha256 with every executed query.
 folder=Path(folder);return hashlib.sha256(json.dumps({f.name:digest(f) for f in sorted(folder.iterdir()) if f.suffix in ['.json','.yml','.sql']},sort_keys=True).encode()).hexdigest()
def new_output(path):
 # Checked before any work so that a failed precheck never takes the output name.
 path=Path(path).resolve()
 if path.exists():raise ValueError('OUTPUT_ALREADY_EXISTS: '+str(path)+'; use a new version path')
 return path
def configured_model(budget=8192):return CompatibleModel(max_tokens=budget,retry_max_tokens=budget*2,timeout=180,retry_timeout=240)
def _call_span(purpose):
 """W09: inside an agent.run turn, a model.call span on the turn's tracer, so a metric agent request is counted in the
 trace like an Agent request (cost tool, checker C1). Outside a turn (W03 builder, metric CLI, tests) nothing is opened."""
 import contextlib
 try:from ..w09_observe import TURN
 except ImportError:return contextlib.nullcontext(None)
 turn=TURN.get()
 if not turn or turn.get('tracer') is None:return contextlib.nullcontext(None)
 return turn['tracer'].start_as_current_span('model.call')
def _record_call(span,model,usage,error=None):
 if span is None:return
 from ..w09_observe import usage_attributes,set_all
 span.set_attribute('model.name',getattr(model,'model','scripted') if model is not None else 'unconfigured')
 attempts=len((getattr(model,'last_call',None) or {}).get('attempts',[])) or 1
 set_all(span,usage_attributes(usage or {},attempts))
 if error:span.set_attribute('error.code',str(error))
 for k in ('tokens.cache_read','tokens.cache_write'):
  if (getattr(span,'attributes',None) or {}).get(k) is None:span.set_attribute(k+'.known',False)
def call_json(system,payload,trace,*,model=None,budget=8192,purpose='metrics'):
 messages=[{'role':'system','content':system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}]
 start=time.monotonic();record={'messages':messages,'model':getattr(model,'model','test-double') if model is not None else None}
 with _call_span(purpose) as span:
  if span is not None:span.set_attribute('model.purpose',purpose)
  try:
   # Constructed inside try: a configuration failure is still written to the trace.
   if model is None:model=configured_model(budget);record['model']=getattr(model,'model','test-double')
   reply,usage=model.complete(messages,[]);content=reply.get('content','').strip()
   record.update(reply={k:reply[k] for k in ('role','content') if k in reply},usage=usage)
   if content.startswith('```'):content=re.sub(r'^```(?:json)?\s*|\s*```$','',content)
   result=json.loads(content)
   if not isinstance(result,dict):raise ValueError('MODEL_JSON_OBJECT_REQUIRED')
   return result
  except Exception as exc:
   record['error']=getattr(exc,'code',type(exc).__name__);raise
  finally:
   record.update(seconds=round(time.monotonic()-start,3),call=getattr(model,'last_call',{}));dump(trace,record)
   _record_call(span,model,record.get('usage'),record.get('error'))
