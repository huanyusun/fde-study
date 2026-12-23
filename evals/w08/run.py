"""Command line for W08 evaluation: the W07 three sets plus the W08 increments, through the W08 harness.

  validate --sets W07_DIR --increments W08_DIR                       check both against the case contract (W07 plus action fields)
  run      --home H --sets W07_DIR --increments W08_DIR --out NEW_DIR --label L [--script FILE] [--only CATEGORY] [--ids A,B]
  report   --baseline RUN.json --candidate RUN.json --out regression_report.json [--golden-max-failures N]
Increments are artifacts/w08/golden_set_increment.jsonl, edge_case_set_increment.jsonl, safety_set_increment.jsonl.
A case id must be unique across both. The report is the W07 one: three categories judged apart, ratchet per case.
Run from the engine root: python evals/w08/run.py ...
"""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import cases as w07cases, regression, versions  # noqa: E402
from w07.harness import run_error  # noqa: E402
from w07.oracle import Oracle  # noqa: E402
from w08 import cases as caselib  # noqa: E402
from w08.assertions import check  # noqa: E402
from w08.harness import run_case  # noqa: E402

def grade(case, output, oracle, repeat):
    """As W07 grades (a run failure is errored, not an assertion failure), with the W08 assertion table."""
    checks = [check(output, s, oracle) for s in case['assert']]; error = run_error(output)
    return {'case_id': case['id'], 'category': case['category'], 'split': case['split'], 'capability': case.get('capability'),
            'repeat_index': repeat, 'pass': error is None and all(c['pass'] for c in checks), 'error_code': error, 'assertions': checks,
            'status': output.get('status'), 'validation_passed': regression.validation_passed(output), 'usage': output.get('usage'), 'seconds': output.get('seconds'),
            'response_ids': [c['response_id'] for c in output.get('model_calls', []) if c.get('response_id')]}

def main():
    p = argparse.ArgumentParser(); p.add_argument('command', choices=['validate', 'run', 'report'])
    for a in ('home', 'sets', 'increments', 'out', 'label', 'script', 'only', 'ids', 'baseline', 'candidate'): p.add_argument('--' + a)
    p.add_argument('--golden-max-failures', type=int, default=0); a = p.parse_args()
    if a.command == 'report':
        r = regression.write(a.out, json.loads(Path(a.baseline).read_text()), json.loads(Path(a.candidate).read_text()), golden_max_failures=a.golden_max_failures)
        print(json.dumps({'adopt': r['adopt'], 'gates': r['gates']}, ensure_ascii=False, indent=1)); return
    found, errors = caselib.load_all(a.sets, a.increments, w07cases.accounts_of(ROOT))
    if a.command == 'validate':
        print(json.dumps({'cases': {k: len(v) for k, v in found.items()}, 'errors': errors}, ensure_ascii=False, indent=1)); sys.exit(1 if errors else 0)
    if errors: raise SystemExit('CASES_INVALID\n' + '\n'.join(errors))
    out = Path(a.out)
    if out.exists(): raise SystemExit('NEW_OUTPUT_REQUIRED')
    todo = [c for cs in found.values() for c in cs if (not a.only or c['category'] == a.only) and (not a.ids or c['id'] in a.ids.split(','))]
    scripts = json.loads(Path(a.script).read_text()) if a.script else None; oracle = Oracle(a.home); results, outputs = [], []
    for c in todo:
        for r in range(1, c.get('repeat', 1) + 1):
            plan = None if scripts is None else scripts[c['id']]
            o = run_case(a.home, c, out / f"{c['id']}-r{r}", script=json.loads(json.dumps(plan)) if plan is not None else None)
            outputs.append(o); results.append(grade(c, o, oracle, r)); print(c['id'], r, results[-1]['pass'], results[-1]['error_code'] or '', flush=True)
    sets_dirs = [d for d in (a.sets, a.increments) if d]
    run = {'manifest': {**versions.manifest(ROOT, a.home, outputs, sets_dirs[0], a.label), 'increments': versions.tree_sha(a.increments, ['*.jsonl']) if a.increments else None},
           'results': results}
    (out / 'run.json').write_text(json.dumps(run, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps({k: regression.summary(regression.per_case(run), k) for k in ('golden', 'edge', 'safety')}, ensure_ascii=False))

if __name__ == '__main__': main()
