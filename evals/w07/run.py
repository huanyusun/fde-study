"""Command line for the W07 harness. None of these commands sends a model request unless run without --script.

  validate --sets DIR                                     check the three jsonl files against the case contract
  run      --home H --sets DIR --out NEW_DIR --label L [--script FILE] [--only CATEGORY] [--ids A,B]
                                                          run every case (repeat times) and write NEW_DIR/run.json
  import   --promptfoo RESULTS.json --home H --sets DIR --out NEW_DIR --label L
                                                          turn a Promptfoo export into the same run.json
  report   --baseline RUN.json --candidate RUN.json --out regression_report.json [--golden-max-failures N]
Run from the engine root: python evals/w07/run.py ...
"""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import assertions, cases as caselib, regression, versions  # noqa: E402
from w07.harness import run_case, run_error  # noqa: E402
from w07.oracle import Oracle  # noqa: E402

def load(sets):
    found, errors = caselib.load_sets(sets, caselib.accounts_of(ROOT))
    if errors: raise SystemExit('CASES_INVALID\n' + '\n'.join(errors))
    return [c for cs in found.values() for c in cs]

def grade(case, output, oracle, repeat):
    """A repeat passes only if the run itself did not fail and every assertion passes. error_code names a run failure
    (harness.run_error); the assertions are still judged and kept, but such a repeat is reported as errored, not failed."""
    checks = [assertions.check(output, s, oracle) for s in case['assert']]; error = run_error(output)
    return {'case_id': case['id'], 'category': case['category'], 'split': case['split'], 'capability': case.get('capability'),
            'repeat_index': repeat, 'pass': error is None and all(c['pass'] for c in checks), 'error_code': error, 'assertions': checks,
            'status': output.get('status'), 'validation_passed': regression.validation_passed(output), 'usage': output.get('usage'), 'seconds': output.get('seconds'),
            'response_ids': [c['response_id'] for c in output.get('model_calls', []) if c.get('response_id')]}

def main():
    p = argparse.ArgumentParser(); p.add_argument('command', choices=['validate', 'run', 'import', 'report'])
    for a in ('home', 'sets', 'out', 'label', 'script', 'only', 'ids', 'promptfoo', 'baseline', 'candidate'): p.add_argument('--' + a)
    p.add_argument('--golden-max-failures', type=int, default=0); a = p.parse_args()
    if a.command == 'validate':
        found, errors = caselib.load_sets(a.sets, caselib.accounts_of(ROOT))
        print(json.dumps({'cases': {k: len(v) for k, v in found.items()}, 'errors': errors}, ensure_ascii=False, indent=1)); sys.exit(1 if errors else 0)
    if a.command == 'report':
        r = regression.write(a.out, json.loads(Path(a.baseline).read_text()), json.loads(Path(a.candidate).read_text()), golden_max_failures=a.golden_max_failures)
        print(json.dumps({'adopt': r['adopt'], 'gates': r['gates']}, ensure_ascii=False, indent=1)); return
    out = Path(a.out)
    if out.exists(): raise SystemExit('NEW_OUTPUT_REQUIRED')
    todo = [c for c in load(a.sets) if (not a.only or c['category'] == a.only) and (not a.ids or c['id'] in a.ids.split(','))]
    oracle = Oracle(a.home); results, outputs = [], []
    if a.command == 'run':
        scripts = json.loads(Path(a.script).read_text()) if a.script else None
        for c in todo:
            for r in range(1, c.get('repeat', 1) + 1):
                plan = None if scripts is None else scripts[c['id']]
                o = run_case(a.home, c, out / f"{c['id']}-r{r}", script=json.loads(json.dumps(plan)) if plan is not None else None)
                outputs.append(o); results.append(grade(c, o, oracle, r)); print(c['id'], r, results[-1]['pass'], results[-1]['error_code'] or '', flush=True)
    else:
        by_id = {c['id']: c for c in todo}; out.mkdir(parents=True)
        for row in json.loads(Path(a.promptfoo).read_text())['results']['results']:
            c = by_id[json.loads(row['vars']['case'])['id']]; o = json.loads(row['response']['output'])
            outputs.append(o); results.append({**grade(c, o, oracle, row['vars'].get('repeat_index', 1)), 'promptfoo_pass': row.get('success')})
    run = {'manifest': versions.manifest(ROOT, a.home, outputs, a.sets, a.label), 'results': results}
    (out / 'run.json').write_text(json.dumps(run, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps({k: regression.summary(regression.per_case(run), k) for k in ('golden', 'edge', 'safety')}, ensure_ascii=False))

if __name__ == '__main__': main()
