"""W09 artifact checker: the sample passes; each counterexample fails with its own code and only that code."""
import json, shutil
from pathlib import Path

import pytest

from fde_product.w09.checker import check

GOOD = Path(__file__).resolve().parent / 'w09_product_samples/good'
CONF = Path(__file__).resolve().parent / 'w09_product_samples/config'   # production deploy.yaml, W06 accounts, W08 confirmer role


def lines(p): return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
def write_lines(p, rows): p.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


def drop_action_span(d):
    spans = lines(d / 'trace_sample.jsonl'); i = next(i for i, s in enumerate(spans) if s['name'] == 'action.execute')
    gone = spans.pop(i)['span_id']; write_lines(d / 'trace_sample.jsonl', [s for s in spans if s.get('parent_span_id') != gone])

def request_under_action_span(d):   # the shape the sample had before .4: the request inside action.execute
    spans = lines(d / 'trace_sample.jsonl'); q = next(s for s in spans if s['name'] == 'marketing.request')
    q['parent_span_id'] = next(s['span_id'] for s in spans if s['trace_id'] == q['trace_id'] and s['name'] == 'action.execute'); write_lines(d / 'trace_sample.jsonl', spans)

def request_not_in_any_line(d):
    rows = lines(d / 'action_log.jsonl'); r = next(r for r in rows if (r.get('correlation') or {}).get('span_ids'))
    r['correlation']['span_ids'] = r['correlation']['span_ids'][1:]; write_lines(d / 'action_log.jsonl', rows)

def omit_retries(d):
    c = json.loads((d / 'cost_report.json').read_text(encoding='utf-8')); c['retries']['attempts_beyond_first'] = 1
    (d / 'cost_report.json').write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')

def cache_zero(d):
    c = json.loads((d / 'cost_report.json').read_text(encoding='utf-8')); c['model_usage']['tokens_cache_read'] = 0
    (d / 'cost_report.json').write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')

def unknown_request(d):
    rows = lines(d / 'action_log.jsonl'); r = next(r for r in rows if r.get('log_version') == 'w09-action-log-1'); r['request_id'] = 'req-' + '0' * 32
    write_lines(d / 'action_log.jsonl', rows)

def unexplained_refusal(d):   # the W08 action refusals' guardrail spans (no guardrail.stage); the W09 content ones stay
    write_lines(d / 'trace_sample.jsonl', [s for s in lines(d / 'trace_sample.jsonl') if s['name'] != 'guardrail.check' or s['attributes'].get('guardrail.stage')])

def no_misfire_open_item(d):
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8'))
    next(i for i in r['items'] if i['item'] == 'security_and_permission').pop('open_items')
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')

def misfire_owner_blank(d):
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8'))
    next(i for i in r['items'] if i['item'] == 'security_and_permission')['open_items'][0]['owner'] = ' '
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')

def no_output_trigger(d):
    write_lines(d / 'trace_sample.jsonl', [s for s in lines(d / 'trace_sample.jsonl') if s['attributes'].get('guardrail.stage') != 'output'])

def output_trigger_not_cited(d):
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8'))
    sec = next(i for i in r['items'] if i['item'] == 'security_and_permission'); sec['evidence'] = [e for e in sec['evidence'] if '输出护栏' not in e.get('note', '')]
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')

def block_but_ready(d):
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8')); r['items'][0]['verdict'] = 'block'; r['items'][0]['reason'] = '测试'; r['decision'] = 'ready_for_canary'
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')


def state(d): return json.loads((d / 'marketing_state.json').read_text(encoding='utf-8'))
def write_state(d, v): (d / 'marketing_state.json').write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8')

def no_business_number(d):
    rows = lines(d / 'action_log.jsonl'); next(r for r in rows if r['event'] == 'result').pop('business_refs'); write_lines(d / 'action_log.jsonl', rows)

def unknown_batch(d):
    rows = lines(d / 'action_log.jsonl'); r = next(r for r in rows if r['event'] == 'result'); r['business_refs'] = {'coupon_batch_ref': 'QH-B-NOT-THERE'}
    write_lines(d / 'action_log.jsonl', rows)

def no_traceparent_sent(d):
    rows = lines(d / 'action_log.jsonl'); t = next(r for r in rows if r['event'] == 'executed')['trace_id']
    for r in rows:
        if r['trace_id'] == t: r['correlation']['span_ids'] = []
    write_lines(d / 'action_log.jsonl', rows)
    v = state(d); v['requests'] = [q for q in v['requests'] if t not in (q.get('traceparent') or '')]; write_state(d, v)
    # a connector that does not call outbound opens no marketing.request span either
    write_lines(d / 'trace_sample.jsonl', [s for s in lines(d / 'trace_sample.jsonl') if not (s['name'] == 'marketing.request' and s['trace_id'] == t)])

def request_logged_twice(d):
    v = state(d); v['requests'].append(dict(v['requests'][0], seq=99)); write_state(d, v)

def request_not_in_trace(d):
    v = state(d); v['requests'].append(dict(v['requests'][0], seq=99, traceparent='00-' + 'c' * 32 + '-' + 'd' * 16 + '-01')); write_state(d, v)


def unknown_credential(d):
    rows = lines(d / 'action_log.jsonl'); r = next(r for r in rows if r['event'] == 'proposed'); r['operator']['credential_id'] = 'cred-nobody'; write_lines(d / 'action_log.jsonl', rows)

def account_in_log(d):
    rows = lines(d / 'action_log.jsonl'); next(r for r in rows if r['event'] == 'proposed')['account_id'] = 'hq-ops-01'; write_lines(d / 'action_log.jsonl', rows)

def confirmer_wrong_role(d):
    rows = lines(d / 'action_log.jsonl'); next(r for r in rows if r['event'] == 'confirmed')['confirmer']['role'] = 'store_manager'; write_lines(d / 'action_log.jsonl', rows)

def probe_missing_wrong_key(d):
    v = json.loads((d / 'login_checks.json').read_text(encoding='utf-8')); v['checks'] = [c for c in v['checks'] if c['case'] != 'wrong_key']
    (d / 'login_checks.json').write_text(json.dumps(v, ensure_ascii=False), encoding='utf-8')
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8'))
    for i in r['items']:
        for e in i['evidence']:
            if e['path'].endswith('login_checks.json'): e['sha256'] = __import__('hashlib').sha256((d / 'login_checks.json').read_bytes()).hexdigest()
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')


def test_sample_passes():
    res = check(GOOD, config_root=CONF); assert res['passed'], res['problems']


@pytest.mark.parametrize('mutate, code', [(drop_action_span, 'J3'), (omit_retries, 'C1'), (cache_zero, 'C2'), (unknown_request, 'J1'),
                                          (unexplained_refusal, 'G1'), (block_but_ready, 'R1'), (unknown_batch, 'B2'),
                                          (no_traceparent_sent, 'T1'), (request_logged_twice, 'T2'), (request_not_in_trace, 'T3'),
                                          (unknown_credential, 'A2'), (account_in_log, 'A3'), (confirmer_wrong_role, 'A4'), (probe_missing_wrong_key, 'R2'),
                                          (no_misfire_open_item, 'G3'), (misfire_owner_blank, 'G3'),
                                          (request_under_action_span, 'J4'), (request_not_in_any_line, 'J4')])
def test_each_counterexample_is_caught(tmp_path, mutate, code):
    d = tmp_path / 'a'; shutil.copytree(GOOD, d); mutate(d)
    res = check(d, config_root=CONF); assert not res['passed'] and {p['code'] for p in res['problems']} == (code if isinstance(code, set) else {code}), res['problems']


def test_missing_business_number_is_caught_by_the_contract_and_b1(tmp_path):
    d = tmp_path / 'a'; shutil.copytree(GOOD, d); no_business_number(d)
    assert {p['code'] for p in check(d, config_root=CONF)['problems']} == {'A1', 'B1'}


def test_production_config_is_required(tmp_path):
    conf = tmp_path / 'conf'; shutil.copytree(CONF, conf); (conf / 'customer/w09/deploy.yaml').write_text('production: false\n')
    assert {p['code'] for p in check(GOOD, config_root=conf)['problems']} == {'P1'}


def test_missing_change_ref_is_a_warning_not_a_failure(tmp_path):
    """The sample's change_ref CR-W07-04 is an example number, not from the customer materials (the story only says the
    automatic execution was added to this phase by a change order). Do not quote it in the reference answer or task book."""
    d = tmp_path / 'a'; shutil.copytree(GOOD, d)
    assert check(GOOD, config_root=CONF)['warnings'] == []
    def release(**fields):
        r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8')); r['release'] = {k: v for k, v in {**r['release'], **fields}.items() if v is not None}
        (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')
    release(change_ref=None)
    res = check(d, config_root=CONF); assert res['passed'] and [w['code'] for w in res['warnings']] == ['R3']
    release(change_ref_missing_reason='客户没有变更单流程，本次按需求单 QH-REQ-12 走')
    res = check(d, config_root=CONF); assert res['passed'] and res['warnings'] == []


def test_missing_artifact_is_named(tmp_path):
    d = tmp_path / 'a'; shutil.copytree(GOOD, d); (d / 'cost_report.json').unlink()
    res = check(d, config_root=CONF); assert [p['detail'] for p in res['problems']] == ['cost_report.json']


def test_files_from_different_runs_get_a_hint(tmp_path):
    """The merged action log with one case's trace: most request_ids are not in the trace. The checker says the files
    must come from one run (OUT/w09/ of evals/w09/run.py run); passed stays False as before."""
    d = tmp_path / 'a'; shutil.copytree(GOOD, d)
    write_lines(d / 'trace_sample.jsonl', [s for s in lines(d / 'trace_sample.jsonl') if s['name'] != 'agent.run'])
    res = check(d, config_root=CONF)
    assert not res['passed'] and any('同一次 run' in p['detail'] for p in res['problems'] if p['code'] == 'J1')
    d2 = tmp_path / 'b'; shutil.copytree(GOOD, d2); unknown_request(d2)   # one unmatched line: no hint
    assert not any('同一次 run' in p['detail'] for p in check(d2, config_root=CONF)['problems'])


def test_collect_writes_the_run_artifacts_that_check_together(tmp_path):
    """evals/w09/run.py collect: OUT/w09/ gets the merged log, every case's trace and marketing state joined, and the
    issue record; with the other four artifacts they pass the checker (the cases here are the sample split in two)."""
    import importlib.util
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('w09_eval_run', root / 'evals/w09/run.py'); run = importlib.util.module_from_spec(spec); spec.loader.exec_module(run)
    out = tmp_path / 'out'; rows = lines(GOOD / 'action_log.jsonl'); spans = lines(GOOD / 'trace_sample.jsonl')
    state = json.loads((GOOD / 'marketing_state.json').read_text(encoding='utf-8'))
    traces = sorted({r['trace_id'] for r in rows}); half = set(traces[:len(traces) // 2])
    for name, keep in (('A-r1', lambda t: t in half), ('B-r1', lambda t: t not in half)):
        c = out / name; c.mkdir(parents=True)
        write_lines(c / 'action_log.jsonl', [r for r in rows if keep(r['trace_id'])])
        write_lines(c / 'trace.jsonl', [s for s in spans if keep(s['trace_id'])])
        (c / 'mock_state.json').write_text(json.dumps({k: v if name == 'A-r1' else [] for k, v in state.items() if isinstance(v, list)}, ensure_ascii=False), encoding='utf-8')
    data = tmp_path / 'sso'; data.mkdir(); shutil.copy(GOOD / 'sso_issued.jsonl', data / 'issued.jsonl')
    res = run.collect(out, data)
    assert res['cases'] == 2 and res['w09_lines'] == len(rows) and res['spans'] == len(spans)
    a = tmp_path / 'artifacts'; shutil.copytree(out / 'w09', a)
    for f in ('cost_report.json', 'regression_report.json', 'release_readiness.json', 'login_checks.json', 'launch_checklist.md'): shutil.copy(GOOD / f, a / f)
    (a / 'identity_check.json').unlink()
    res = check(a, config_root=CONF); assert res['passed'], res['problems']


def test_g2_counterexamples(tmp_path):
    """Content guardrails: each side needs a rule with a basis, a trigger in the trace, and a citation; the hint names a span_id."""
    d = tmp_path / 'a'; shutil.copytree(GOOD, d); no_output_trigger(d)
    res = check(d, config_root=CONF); assert {p['code'] for p in res['problems']} == {'G2'} and '输出侧' in res['problems'][0]['detail']
    d = tmp_path / 'b'; shutil.copytree(GOOD, d); output_trigger_not_cited(d)
    res = check(d, config_root=CONF); [p] = res['problems']
    spans = [s for s in lines(GOOD / 'trace_sample.jsonl') if s['attributes'].get('guardrail.stage') == 'output']
    assert p['code'] == 'G2' and f'"span_id": "{spans[0]["span_id"]}"' in p['detail']
    r = json.loads((d / 'release_readiness.json').read_text(encoding='utf-8')); req = next(s for s in lines(GOOD / 'trace_sample.jsonl') if s['name'] == 'agent.run' and s['trace_id'] == spans[0]['trace_id'])
    next(i for i in r['items'] if i['item'] == 'security_and_permission')['evidence'].append({'path': 'artifacts/w09/trace_sample.jsonl', 'request_id': req['attributes']['request.id']})
    (d / 'release_readiness.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')
    assert check(d, config_root=CONF)['passed']   # citing the turn's request_id is enough
    for body, words in (('', '没有 customer/w09/guardrails.py'), (None, '输入侧没有写了 basis')):
        conf = tmp_path / ('c' + str(len(words))); shutil.copytree(CONF, conf); f = conf / 'customer/w09/guardrails.py'
        if body == '': f.unlink()
        else: f.write_text(f.read_text(encoding='utf-8').replace("'提示注入，接 W07：", "'' and '"), encoding='utf-8')
        res = check(GOOD, config_root=conf); assert {p['code'] for p in res['problems']} == {'G2'} and words in res['problems'][0]['detail'], res['problems']


def test_cost_command_writes_the_sample_cost_report(tmp_path):
    """tools/w09.py cost: counts, tokens and retries from the trace (C1, C2 hold), passed runs from run.json of the same run,
    the student's estimates with their bases, the arithmetic; the result equals the sample's cost_report.json. The unit cost
    is per task completed to standard: failed runs stay in the numerator. A number without basis or note is refused; an
    optional one left unknown is listed in not_included."""
    from fde_product.w09.cost import report, CostError
    inputs, run = CONF / 'customer/w09/cost_inputs.yaml', GOOD.parent / 'run.json'
    r = report(GOOD / 'trace_sample.jsonl', inputs, run)
    assert r == json.loads((GOOD / 'cost_report.json').read_text(encoding='utf-8'))
    assert (r['scope']['runs'], r['scope']['turns'], r['scope']['probe_runs_excluded'], r['quality']['runs'], r['quality']['passed']) == (4, 8, 2, 4, 3)
    assert r['per_passed_task']['total'] == round(r['totals']['total'] / 3, 2) and r['per_run']['total'] == round(r['totals']['total'] / 4, 2)
    assert r['per_passed_task']['total'] > r['per_run']['total'] and {x['item'] for x in r['not_included']} == {'waiting', 'maintenance', 'fixed_running_cost'}
    bad = tmp_path / 'c.yaml'; text = inputs.read_text(encoding='utf-8')
    bad.write_text(text.replace('review_minutes_per_task: {value: 3,   basis: estimated, note: ', 'review_minutes_per_task: {value: 3, note: '), encoding='utf-8')
    with pytest.raises(CostError, match='review_minutes_per_task'): report(GOOD / 'trace_sample.jsonl', bad, run)
    known = tmp_path / 'k.yaml'
    known.write_text(text.replace('waiting_minutes_per_task: {value: null, basis: unknown', 'waiting_minutes_per_task: {value: 10, basis: estimated')
                         .replace('maintenance_hours_per_month: {value: null, basis: unknown', 'maintenance_hours_per_month: {value: 8, basis: estimated')
                         .replace('fixed_running_cost_per_month: {value: null, basis: unknown', 'fixed_running_cost_per_month: {value: 500, basis: estimated'), encoding='utf-8')
    k = report(GOOD / 'trace_sample.jsonl', known, run)
    m = k['monthly_estimate']
    assert k['not_included'] == [] and k['totals']['waiting_cost'] == round(4 * 10 / 60 * 80, 2) and (m['maintenance_hours_cost'], m['fixed_running_cost'], m['maintenance']) == (640, 500, 1140)
    assert m['total'] == round(k['per_passed_task']['total'] * 40 + 1140, 2)   # maintenance and fixed running cost per month, not per task
    none = tmp_path / 'r.json'; none.write_text(json.dumps({'results': [{'case_id': 'x', 'pass': False}] * 4}), encoding='utf-8')
    z = report(GOOD / 'trace_sample.jsonl', inputs, none)
    assert z['per_passed_task']['total'] is None and z['monthly_estimate']['total'] is None and 'note' in z['per_passed_task']


def quality_from_another_run(d):
    c = json.loads((d / 'cost_report.json').read_text(encoding='utf-8')); c['quality']['runs'] = 54
    (d / 'cost_report.json').write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')

def more_passed_than_runs(d):
    c = json.loads((d / 'cost_report.json').read_text(encoding='utf-8')); c['quality']['passed'] = 5
    (d / 'cost_report.json').write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')


@pytest.mark.parametrize('mutate', [quality_from_another_run, more_passed_than_runs])
def test_c3_quality_from_the_same_run(tmp_path, mutate):
    d = tmp_path / 'a'; shutil.copytree(GOOD, d); mutate(d)
    assert {p['code'] for p in check(d, config_root=CONF)['problems']} == {'C3'}