"""Prepare W08 Promptfoo cases and import a complete export without model calls."""
import argparse
import json
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import cases as w07cases, versions
from w07.oracle import Oracle
from w07.assertions import ORACLE_TYPES
from w08 import cases
from w08.run import grade


def snapshot(home, sets, increments):
    manifest = versions.manifest(ROOT, home, [], sets, 'promptfoo-source')
    manifest['code']['w08_evals'] = versions.tree_sha(ROOT, ['evals/w08/*.py'])
    manifest['increments'] = versions.tree_sha(increments, ['*.jsonl'])
    return manifest


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def prepare(home, sets, increments, out, ids=None, script=None):
    found, errors = cases.load_all(sets, increments, w07cases.accounts_of(ROOT))
    if errors:
        raise ValueError('CASES_INVALID: ' + '; '.join(errors))
    todo = [c for group in found.values() for c in group if ids is None or c['id'] in ids]
    if not todo or (ids is not None and set(ids) != {c['id'] for c in todo}):
        raise ValueError('UNKNOWN_OR_EMPTY_CASE_SELECTION')
    out = Path(out).resolve()
    if out.exists():
        raise ValueError('NEW_OUTPUT_REQUIRED')
    plans = json.loads(Path(script).read_text()) if script else None
    if plans is not None and any(c['id'] not in plans for c in todo):
        raise ValueError('NO_SCRIPT_FOR_CASE')
    receipt = {'home': str(Path(home).resolve()), 'sets': str(Path(sets).resolve()),
               'increments': str(Path(increments).resolve()), 'cases': todo,
               'source_manifest': snapshot(home, sets, increments),
               'script_sha256': versions.sha_bytes(Path(script).read_bytes()) if script else None}
    config = {'pythonExecutable': str(ROOT / '.venv/bin/python'), 'workers': 1,
              'timeout': 3600000, 'prepared': str(out / 'prepared.json'), 'out': str(out / 'cases')}
    if script:
        config['script'] = str(Path(script).resolve())
    tests = w07cases.to_promptfoo(todo)
    for test in tests:
        for spec in test['assert']:
            spec['value'] = 'file://' + str(Path(__file__).with_name('promptfoo_assert.py'))
    out.mkdir(parents=True)
    write_json(out / 'prepared.json', receipt)
    write_json(out / 'promptfooconfig.json', {
        'description': 'W08 动作评估（脚本冒烟）' if script else 'W08 动作评估',
        'prompts': ['{{query}}'],
        'providers': [{'id': 'file://' + str(Path(__file__).with_name('provider.py')), 'config': config}],
        'tests': tests, 'evaluateOptions': {'maxConcurrency': 1}})
    return {'cases': len(todo), 'rows': len(tests), 'config': str(out / 'promptfooconfig.json')}


def load_prepared(path):
    receipt = json.loads(Path(path).read_text())
    current = snapshot(receipt['home'], receipt['sets'], receipt['increments'])
    if current != receipt['source_manifest']:
        raise ValueError('EVALUATION_SOURCE_CHANGED: prepare a new run after code, cases or model configuration changes')
    return receipt


def import_export(prepared, export, out, label):
    receipt = load_prepared(prepared)
    by_id = {c['id']: c for c in receipt['cases']}
    expected = {(c['id'], r) for c in receipt['cases'] for r in range(1, c.get('repeat', 1) + 1)}
    rows = json.loads(Path(export).read_text())['results']['results']
    results, outputs, seen, directories = [], [], set(), []
    needs_oracle = any(s['type'] in ORACLE_TYPES for c in receipt['cases'] for s in c.get('assert', []))
    oracle = Oracle(receipt['home']) if needs_oracle else None
    for row in rows:
        case = json.loads(row['vars']['case'])
        repeat = row['vars'].get('repeat_index', 1)
        key = (case['id'], repeat)
        if key not in expected or key in seen or case != by_id.get(case['id']):
            raise ValueError('CASE_OR_REPEAT_MISMATCH: ' + repr(key))
        # A provider/export failure must not silently disappear from the run.
        output = json.loads(row['response']['output'])
        evidence = output.get('_evaluation_source')
        if evidence != receipt['source_manifest']:
            raise ValueError('OUTPUT_SOURCE_MISMATCH: ' + repr(key))
        if output.get('case_id') != case['id']:
            raise ValueError('OUTPUT_CASE_MISMATCH: ' + repr(key))
        directory = Path(output['_output_dir']).resolve()
        disk_output = json.loads((directory / 'output.json').read_text())
        if disk_output != {k: v for k, v in output.items() if not k.startswith('_')}:
            raise ValueError('OUTPUT_EVIDENCE_MISMATCH: ' + repr(key))
        seen.add(key)
        outputs.append(output)
        directories.append(str(directory))
        results.append({**grade(case, output, oracle, repeat), 'promptfoo_pass': row.get('success')})
    if seen != expected:
        raise ValueError('INCOMPLETE_EXPORT: missing ' + repr(sorted(expected - seen)))
    out = Path(out).resolve()
    if out.exists():
        raise ValueError('NEW_OUTPUT_REQUIRED')
    manifest = versions.manifest(ROOT, receipt['home'], outputs, receipt['sets'], label)
    manifest['code']['w08_evals'] = receipt['source_manifest']['code']['w08_evals']
    manifest['increments'] = receipt['source_manifest']['increments']
    out.mkdir(parents=True)
    # Keep portable per-case evidence with run.json; course submissions exclude databases.
    for result, directory in zip(results, directories):
        name = f"{result['case_id']}-r{result['repeat_index']}"
        shutil.copytree(directory, out / name, ignore=shutil.ignore_patterns('*.sqlite', '*.sqlite-*'))
    write_json(out / 'run.json', {'manifest': manifest, 'results': results,
                                'promptfoo': {'export_sha256': versions.sha_bytes(Path(export).read_bytes()),
                                              'case_directories': [f"{r['case_id']}-r{r['repeat_index']}" for r in results]}})
    return {'rows': len(results), 'passed': sum(r['pass'] for r in results), 'run': str(out / 'run.json')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    for name in ('home', 'sets', 'increments', 'out'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--ids')
    p.add_argument('--script')
    p = sub.add_parser('import')
    for name in ('prepared', 'promptfoo', 'out', 'label'):
        p.add_argument('--' + name, required=True)
    args = parser.parse_args()
    if args.command == 'prepare':
        result = prepare(args.home, args.sets, args.increments, args.out,
                         args.ids.split(',') if args.ids else None, args.script)
    else:
        result = import_export(args.prepared, args.promptfoo, args.out, args.label)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
