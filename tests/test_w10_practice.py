"""W10 practice package (练习数据包, examples/w10_practice) and the practice self-check (zero model requests).
Ships with the student package; the generator test runs only where instructor/ exists (the course repository).
Run: PY -m pytest tests/test_w10_practice.py -q"""
import copy, json, shutil, subprocess, sys
from pathlib import Path

import pytest

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D / 'platform'))
from fde_product.w10.checker import practice_check, practice_steps  # noqa: E402
from fde_product.w10.reconcile import reconcile  # noqa: E402

PR = D / 'examples/w10_practice'
GEN = D / 'instructor/w10_v3/practice_package.py'


def student(tmp_path, edit=None, assistant=0.5):
    """A student's two files that are right on every step: the published answers plus the two company blocks the package
    does not publish (any Agent value; the campaign block is whatever makes the three add up to the total change)."""
    art = tmp_path / 'art'; art.mkdir(parents=True)
    res = json.loads((PR / 'answers/attribution_result.json').read_text(encoding='utf-8')); chk = json.loads((PR / 'answers/attribution_checks.json').read_text(encoding='utf-8'))
    res.pop('note', None); cl = res['company_level']; cl.pop('note', None)
    total = cl['after']['value'] - cl['before']['value']; den = cl['decomposition'][0]['pp']
    cl['decomposition'] += [{'factor': 'assistant', 'pp': assistant}, {'factor': 'campaign_and_season', 'pp': round(total - den - assistant, 2)}]
    if edit: edit(res, chk)
    (art / 'attribution_result.json').write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8')
    (art / 'attribution_checks.json').write_text(json.dumps(chk, ensure_ascii=False), encoding='utf-8')
    return art


def test_practice_package_reconciles():
    r = reconcile(PR / 'v3'); assert r['passed'], r['problems']


def test_answers_pass_their_own_practice_check(tmp_path):
    r = practice_check(student(tmp_path), PR)
    assert r['passed'] and r['first_failed_step'] is None, (r['problems'], [s for s in r['steps'] if not s['passed']])
    assert [s['step'] for s in r['steps']] == list(range(1, 10)) and r['mode'] == 'practice'


def test_steps_do_not_publish_the_agent_or_campaign_block():
    text = (PR / 'answers').joinpath('steps.json').read_text(encoding='utf-8') + (PR / 'answers/attribution_result.json').read_text(encoding='utf-8')
    assert 'assistant' not in text and 'campaign_and_season' not in text and 'nov' not in text.lower()
    steps = json.loads((PR / 'answers/steps.json').read_text(encoding='utf-8'))
    assert [s['step'] for s in steps] == list(range(1, 10)) and steps[8]['values'] == {'three_blocks_minus_total_pp': 0.0}
    assert set(steps[7]['values']) == {f'{p}.{k}' for p in ('before', 'after') for k in ('value', 'numerator', 'denominator')} | {'total_change_pp', 'denominator_change.pp'}


@pytest.mark.parametrize('assistant', [-3.0, 0.0, 2.5])
def test_any_agent_value_passes_when_the_blocks_add_up(tmp_path, assistant):
    r = practice_check(student(tmp_path, assistant=assistant), PR); assert r['passed'], [s for s in r['steps'] if not s['passed']]


def test_blocks_that_do_not_add_up_fail_the_consistency_step(tmp_path):
    def edit(r, c): next(x for x in r['company_level']['decomposition'] if x['factor'] == 'campaign_and_season')['pp'] += 1.0
    r = practice_check(student(tmp_path, edit), PR)
    assert r['first_failed_step'] == 9 and r['steps'][8]['differences'][0]['field'] == 'three_blocks_minus_total_pp'


@pytest.mark.parametrize('edit,step,field', [
    (lambda r, c: r['groups']['comparison'].update(entries=r['groups']['comparison']['entries'] + 3), 1, 'comparison.entries'),
    (lambda r, c: r['estimates'].update(pre_period_gap_pp=r['estimates']['pre_period_gap_pp'] + 1), 2, 'pre_period_gap_pp'),
    (lambda r, c: r['estimates']['attributable'].update(ci95=[r['estimates']['attributable']['ci95'][0] + 2, r['estimates']['attributable']['ci95'][1]]), 6, 'ci95.low'),
    (lambda r, c: next(x for x in c['checks'] if x['id'] == 'contamination')['value'].update(comparison_entries_with_coupon_in_window=5), 7,
     'contamination.comparison_entries_with_coupon_in_window'),
    (lambda r, c: r['company_level']['decomposition'][0].update(pp=r['company_level']['decomposition'][0]['pp'] + 1), 8, 'denominator_change.pp'),
])
def test_practice_check_names_the_step_and_the_difference(tmp_path, edit, step, field):
    r = practice_check(student(tmp_path, edit), PR)
    assert not r['passed'] and r['first_failed_step'] == step
    bad = next(s for s in r['steps'] if s['step'] == step)['differences']
    assert [d['field'] for d in bad] == [field] and 'expected' in bad[0] and 'got' in bad[0]


def test_practice_check_still_runs_the_self_check(tmp_path):
    def edit(r, c): r['outcome']['source'] = 'redemptions'
    r = practice_check(student(tmp_path, edit), PR)
    assert 'L1' in {p['code'] for p in r['problems']} and not r['passed']


def test_tool_practice_exit_code(tmp_path):
    p = subprocess.run([sys.executable, '-B', 'tools/w10.py', 'check', '--practice', '--artifacts', str(student(tmp_path))], cwd=D, capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.startswith('练习数据包'), p.stdout[-500:]


@pytest.mark.skipif(not GEN.is_file(), reason='the generator is in the course repository only')
def test_generator_is_deterministic(tmp_path):
    p = subprocess.run([sys.executable, '-B', str(GEN), str(tmp_path / 'p')], cwd=D, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-2000:]
    a = sorted(x.relative_to(PR) for x in PR.rglob('*') if x.is_file()); b = sorted(x.relative_to(tmp_path / 'p') for x in (tmp_path / 'p').rglob('*') if x.is_file())
    assert a == b and all((PR / n).read_bytes() == (tmp_path / 'p' / n).read_bytes() for n in a)
