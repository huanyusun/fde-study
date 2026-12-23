"""W09 product changes in the W08 runtime, on a scratch customer directory with a fake connector (no marketing system, no model).

- The action log stays a W08 log unless the customer's W09 audit hook is installed and a turn is current.
- One-click stop: a new proposal is refused (EMERGENCY_STOP); a draft confirmed before the stop is not sent and is closed.
- A key the customer code asks of limits.yaml and the file does not have is CONFIG_UNREADABLE with its path.
- The turn context is reset when agent.run's turn ends.
"""
import contextlib, json
from pathlib import Path

from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace import TracerProvider

from fde_product.w08.checker import check_log
from fde_product.w08.runtime import ActionError, ActionRuntime
from fde_product.w09_observe import TURN, turn_scope

ROOT = Path(__file__).resolve().parents[1]
CONNECTORS = '''
from fde_product.w08.runtime import ActionSpec
SENT = []
def actions(context):
    limits = context['limits']
    def prepare(args, ctx):
        if args.get('need_config'): ctx['limits']['coupon']['template_catalog']
        return {'status': 'ok', 'params': {'template_id': args['template_id'], 'note': 'x'}}
    def execute(params, key, ctx):
        from fde_product.w09_observe import outbound
        for attempt in range(2):   # one retry: two requests, one idempotency key
            with outbound('POST', '/v1/coupon-batches') as out: SENT.append((key, out.headers.get('traceparent'))); out.status(503 if attempt == 0 else 200)
        return {'outcome': 'applied', 'batch_ref': 'QH-B-0001'}
    def query(params, key, ctx): return {'outcome': 'applied'}
    return [ActionSpec('issue_coupons', '发券', {'type': 'object'}, 'QH-ACT-COUPON-ISSUE', prepare, execute, query)]
'''
CONFIRMATION = '''
from fde_product.w08.runtime import Decision
def decide(proposal, context): return Decision('confirm_before', confirmer_role='hq_member_ops')
'''
AUDIT = '''
PERSON = {'employee_no': 'QH-E-1', 'position': 'HQ-MKT-OPS', 'credential_id': 'cred-1', 'identity_source': 'signed_credential'}
def fields(row, context):
    out = {'operator': {**PERSON, 'role': 'hq_member_ops', 'scope': {'level': 'company'}},
           'data_scope': {'store_codes': ['ALL'], 'policy_ref': context['policy_ref'], 'field_levels': ['member_id']}}
    if row['event'] in ('executed', 'result', 'queried', 'undone', 'undo_refused'): out['business_refs'] = {'coupon_batch_ref': 'QH-B-0001'}
    if row['event'] in ('confirmed', 'rejected'): out['confirmer'] = {**row['confirmer'], **PERSON, 'confirmed_at': row['at']}
    return out
'''
IDENTITY = {'account_id': 'hq-ops-01', 'role': 'hq_member_ops'}
CONFIRMER = {'account_id': 'hq-ops-01', 'role': 'hq_member_ops'}


def runtime(tmp_path, audit=False, monkeypatch=None):
    root = tmp_path / 'engine'; (root / 'customer/w08').mkdir(parents=True); (tmp_path / 'home').mkdir()
    (root / 'customer/w08/connectors.py').write_text(CONNECTORS, encoding='utf-8')
    (root / 'customer/w08/confirmation.py').write_text(CONFIRMATION, encoding='utf-8')
    (root / 'customer/w08/limits.yaml').write_text('coupon:\n  templates: []\n', encoding='utf-8')
    if audit: (root / 'customer/w09').mkdir(parents=True); (root / 'customer/w09/audit.py').write_text(AUDIT, encoding='utf-8')
    definitions = {**json.loads((ROOT / 'contracts/w08/qinghe_actions.json').read_text(encoding='utf-8')), 'ontology_version': 'qinghe@test'}
    return ActionRuntime(root, tmp_path / 'home', SimpleNamespace(implementation=None), 'qinghe-member-data-boundary@0.2.2', definitions)


def rows(rt): return [json.loads(l) for l in rt.log_path.read_text(encoding='utf-8').splitlines()]


def turn():
    """An agent.run turn as the product opens it: the agent.run span is current while the turn runs."""
    tracer = TracerProvider().get_tracer('test')
    @contextlib.contextmanager
    def run():
        with tracer.start_as_current_span('agent.run') as span, turn_scope(span, tracer, IDENTITY) as request_id: yield request_id
    return None, run()


def confirmed_draft(rt):
    _, d = rt.propose('issue_coupons', {'template_id': 'T1'}, IDENTITY, 's1')
    rt.confirm(d['id'], 's1', d['hash'], True, CONFIRMER); return d['id']


def test_without_the_w09_hook_the_log_stays_w08_even_inside_a_turn(tmp_path, monkeypatch):
    monkeypatch.setenv('FDE_STOP_FILE', str(tmp_path / 'none.json'))
    rt = runtime(tmp_path); span, scope = turn()
    with scope: rt.execute(confirmed_draft(rt))
    assert {r['log_version'] for r in rows(rt)} == {'w08-action-log-1'} and not any('request_id' in r for r in rows(rt))
    assert check_log(rt.log_path)['passed']


def test_with_the_w09_hook_lines_carry_request_and_audit_fields(tmp_path, monkeypatch):
    monkeypatch.setenv('FDE_STOP_FILE', str(tmp_path / 'none.json'))
    rt = runtime(tmp_path, audit=True); span, scope = turn()
    with scope as request_id: rt.execute(confirmed_draft(rt))
    rs = rows(rt); assert {r['log_version'] for r in rs} == {'w09-action-log-1'}
    assert {r['request_id'] for r in rs} == {request_id} and all(r['operator']['employee_no'] == 'QH-E-1' for r in rs)
    result = next(r for r in rs if r['event'] == 'result'); executed = next(r for r in rs if r['event'] == 'executed')
    assert len(result['correlation']['span_ids']) == 2 and executed['correlation']['span_ids'] == []   # both attempts, on the line after the send
    sent = rt.specs['issue_coupons'].execute.__globals__['SENT']
    assert [k for k, _ in sent] == [executed['idempotency_key']] * 2   # retries share the idempotency key
    assert [tp.split('-')[2] for _, tp in sent] == result['correlation']['span_ids'] and all(tp.split('-')[1] == result['trace_id'] for _, tp in sent)
    assert check_log(rt.log_path)['passed'], check_log(rt.log_path)
    rt2 = runtime(tmp_path / 'b', audit=True); rt2.execute(confirmed_draft(rt2))   # no turn: W08 lines
    assert {r['log_version'] for r in rows(rt2)} == {'w08-action-log-1'}


def test_turn_context_is_reset_after_the_turn_also_on_error():
    span, scope = turn()
    with pytest.raises(RuntimeError):
        with scope: assert TURN.get() is not None; raise RuntimeError('x')
    assert TURN.get() is None


def test_stop_refuses_new_proposals(tmp_path, monkeypatch):
    stop = tmp_path / 'STOP.json'; stop.write_text(json.dumps({'reason': '演示'}), encoding='utf-8'); monkeypatch.setenv('FDE_STOP_FILE', str(stop))
    rt = runtime(tmp_path); res, d = rt.propose('issue_coupons', {'template_id': 'T1'}, IDENTITY, 's1')
    assert res['code'] == 'ACTION_NOT_ALLOWED' and d is None
    assert [r.get('reason_code') for r in rows(rt) if r['event'] == 'refused'] == ['EMERGENCY_STOP']


def test_stop_holds_a_draft_confirmed_before_it(tmp_path, monkeypatch):
    stop = tmp_path / 'STOP.json'; monkeypatch.setenv('FDE_STOP_FILE', str(stop))
    rt = runtime(tmp_path); draft = confirmed_draft(rt)
    stop.write_text('not json', encoding='utf-8')   # an unreadable stop file still stops
    with pytest.raises(ActionError) as e: rt.execute(draft)
    assert e.value.code == 'EMERGENCY_STOP'
    stop.unlink()
    with pytest.raises(ActionError) as e: rt.execute(draft)
    assert e.value.code == 'NOT_APPROVED'
    assert [r['event'] for r in rows(rt)][-1] == 'refused' and 'executed' not in [r['event'] for r in rows(rt)]
    assert check_log(rt.log_path)['passed']


def test_missing_config_key_is_config_unreadable_with_its_path(tmp_path, monkeypatch):
    monkeypatch.setenv('FDE_STOP_FILE', str(tmp_path / 'none.json'))
    rt = runtime(tmp_path, audit=True); span, scope = turn()
    with scope: res, d = rt.propose('issue_coupons', {'template_id': 'T1', 'need_config': True}, IDENTITY, 's1')
    assert res['code'] == 'CONFIG_UNREADABLE' and 'coupon.template_catalog' in res['reason'] and d is None
    assert [r['event'] for r in rows(rt)] == ['prepare_refused'] and rows(rt)[0]['draft_id'] == res['evidence_id']
