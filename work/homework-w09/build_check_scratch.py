"""tools/w09.py check 全套自测副本：全部用 artifacts/w09 真实产出物，仅给超时 model.call 补 tokens.*=null
（交付的 trace_sample 逐字原样）。跑两遍：原件（预期 SCHEMA 2 行中止）与副本（预期全绿）。"""
import json, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'artifacts/w09'
DST = ROOT / 'work/homework-w09/check-scratch'

FILES = ['action_log.jsonl', 'trace_sample.jsonl', 'marketing_state.json', 'sso_issued.jsonl', 'identity_check.json',
         'guardrail_probe.json', 'regression_report.json', 'login_checks.json', 'cost_report.json', 'release_readiness.json']
if DST.exists(): shutil.rmtree(DST)
DST.mkdir(parents=True)
for n in FILES: shutil.copy(SRC / n, DST / n)

fixed = 0
out = []
for l in (SRC / 'trace_sample.jsonl').read_text(encoding='utf-8').splitlines():
    if l.strip():
        s = json.loads(l)
        if s['name'] == 'model.call' and (s['attributes'].get('error.code') or '').startswith('MODEL_'):
            for k in ('tokens.input', 'tokens.output'):
                if k not in s['attributes']: s['attributes'][k] = None; fixed += 1
        out.append(json.dumps(s, ensure_ascii=False))
(DST / 'trace_sample.jsonl').write_text(''.join(s + '\n' for s in out), encoding='utf-8')
print(f'fixture: {DST} 补 token 键 {fixed} 处')
