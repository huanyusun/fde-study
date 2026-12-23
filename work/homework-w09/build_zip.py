"""按任务书第四节打 W09 提交 zip：原路径、不含密钥/认证数据目录/.venv/课程原始材料/未改动工程文件。"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ZIP = ROOT / 'deliveries/qinghe-w09-2026-12-23.zip'

FILES = [
    'SUBMISSION.md',
    'artifacts/w09/action_log.jsonl',
    'artifacts/w09/trace_sample.jsonl',
    'artifacts/w09/marketing_state.json',
    'artifacts/w09/sso_issued.jsonl',
    'artifacts/w09/identity_check.json',
    'artifacts/w09/guardrail_probe.json',
    'artifacts/w09/regression_report.json',
    'artifacts/w09/login_checks.json',
    'artifacts/w09/cost_report.json',
    'artifacts/w09/release_readiness.json',
    'customer/w08/connectors.py',
    'customer/w08/limits.yaml',
    'customer/w09/position_roles.yaml',
    'customer/w09/audit.py',
    'customer/w09/deploy.yaml',
    'customer/w09/guardrails.py',
    'customer/w09/cost_inputs.yaml',
    'customer/w09/sso_public_key.pem',
    'customer/w09/eval_identities.json',
    'contracts/w08/qinghe_actions.json',
    'tests/test_w09_position_mapping.py',
    'tests/test_w09_customer_guardrails.py',
    'docs/w09/proposal_draft.md',
    'docs/w09/launch_checklist.md',
]
ROOTED = {'SUBMISSION.md': ROOT / 'work/homework-w09/SUBMISSION.md'}
FILES += sorted(f'artifacts/w09/interviews/{p.name}' for p in (ROOT / 'artifacts/w09/interviews').iterdir() if p.is_file())
FILES += sorted(f'artifacts/w09/recovery/{p.name}' for p in (ROOT / 'artifacts/w09/recovery').iterdir() if p.is_file())

ZIP.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as z:
    for rel in FILES:
        src = ROOTED.get(rel) or ROOT / rel
        if not src.is_file(): raise SystemExit(f'缺文件: {rel}')
        z.write(src, rel)
print(f'{ZIP}  {ZIP.stat().st_size} bytes, {len(FILES)} files')
