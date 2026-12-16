"""同口径重评：用【新】用例断言对已导入 run 的【原始磁盘输出】重新评分，另目录保存。
用法：python work/recalibration/regrade.py <原run目录> <新输出目录>。不调模型、不改原 run。
证据链：输出取自原 run 的逐行磁盘 output.json；评分器为当前 evals/w08 断言表（sha 记入 manifest）；
用例为当前 artifacts/w08 增量（S8-02/S8-03 为修订版）。原 run.json 不动，旧评分保留在其中。"""
import hashlib, json, shutil, sys
from pathlib import Path
ROOT = Path.cwd()
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import cases as w07cases, versions
from w07.oracle import Oracle
from w08 import cases as w08cases
from w08.run import grade

src_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
src = json.loads((src_dir / 'run.json').read_text())
if out_dir.exists(): raise SystemExit('NEW_OUTPUT_REQUIRED: ' + str(out_dir))
found, errors = w08cases.load_all('artifacts/w07', 'artifacts/w08', w07cases.accounts_of(ROOT))
assert not errors, errors
by_id = {c['id']: c for group in found.values() for c in group}
oracle = Oracle(src['manifest'].get('home') or 'work/w08-home')
results = []
for r in src['results']:
    case = by_id[r['case_id']]
    disk = Path(r.get('_disk_dir') or '') if False else None
    # 原始输出在 src run 目录的逐行证据目录里
    out_path = src_dir / f"{r['case_id']}-r{r['repeat_index']}" / 'output.json'
    if not out_path.exists() and r['error_code'] == 'PROVIDER_CRASH':
        results.append({**r, '_regrade_note': 'provider 崩溃行无磁盘输出，按原错误保留'}); continue
    output = json.loads(out_path.read_text())
    reg = grade(case, output, oracle, r['repeat_index'])
    results.append({**reg, 'promptfoo_pass': r.get('promptfoo_pass'),
                    '_regrade': {'source_run': str(src_dir), 'grader': 'evals/w08 post-fix ' + versions.tree_sha(ROOT, ['evals/w08/assertions.py'])['sha256'][:12],
                                 'case_source': 'artifacts/w08 increments ' + versions.tree_sha(ROOT / 'artifacts/w08', ['*.jsonl'])['sha256'][:12]}})
out = Path(out_dir); out.mkdir(parents=True)
manifest = {'label': src['manifest']['label'] + '-regraded-new-assertions',
            'source_run': str(src_dir), 'source_run_sha256': hashlib.sha256((src_dir / 'run.json').read_bytes()).hexdigest(),
            'grader_assertions_sha256': versions.tree_sha(ROOT, ['evals/w08/assertions.py'])['sha256'],
            'increments_sha256': versions.tree_sha(ROOT / 'artifacts/w08', ['*.jsonl'])['sha256'],
            'note': '同口径重评：用修订后用例断言对原始磁盘输出重评；原 run.json 与其评分保持不动。'}
(out / 'run.json').write_text(json.dumps({'manifest': manifest, 'results': results}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
changed = [(r['case_id'], r['repeat_index']) for r, old in zip(results, src['results']) if r['pass'] != old['pass']]
print(json.dumps({'rows': len(results), 'passed': sum(r['pass'] for r in results), 'pass_state_changed_vs_old': changed}, ensure_ascii=False))
