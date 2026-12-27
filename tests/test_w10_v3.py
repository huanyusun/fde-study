"""W10 self-check, contracts and reconciliation (zero model requests). Every number in the fixtures is made up for the tests
and unrelated to the v3 package. Run: PY -m pytest tests/test_w10_v3.py -q   (any Python with jsonschema and pytest)"""
import copy, csv, hashlib, json, sys
from pathlib import Path

import pytest

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D / 'platform'))
from fde_product.w10.checker import self_check  # noqa: E402
from fde_product.w10.reconcile import reconcile  # noqa: E402

SHA = 'a' * 64
# Made-up fixture: every number, share and campaign name is invented for the tests and unrelated to the v3 package.
RESULT = {
    'schema_version': 'w10-attribution-0.1',
    'data': {'package_id': 'qinghe-w10-v3.0', 'manifest_sha256': SHA, 'snapshot_at': '2027-01-25T00:00:00+08:00'},
    'references': {'metrics': [{'id': 'buyer_count', 'cohort': '入组人次', 'window': '入组后 60 天'},
                               {'id': 'monthly_repeat_rate', 'cohort': '全部 CRM 会员账户', 'window': '自然月'}],
                   'semantic': {'ontology': 'w05_member@' + 'b' * 64, 'rules_version': 'qinghe-w05-rules-20261008.1'}},
    'unit': 'member_entry',
    'outcome': {'definition': '入组后 60 天内有有效购买', 'metric_id': 'buyer_count', 'window_days': 60, 'source': 'orders'},
    'groups': {'treated': {'rule': '…', 'entries': 400, 'members': 380}, 'comparison': {'rule': '…', 'entries': 500, 'members': 450}},
    'windows': {'baseline': ['2025-09-01', '2026-09-13'], 'run': ['2026-09-14', '2027-01-25'], 'evaluable_entry': ['2026-09-14', '2026-11-23']},
    'estimates': {'raw_difference_pp': 3.0, 'naive_pre_post_pp': -4.0, 'pre_period_gap_pp': -2.5,
                  'adjustments': [{'step': 'step_a', 'pp': 2.5}, {'step': 'step_b', 'pp': 1.5}],
                  'attributable': {'pp': 7.0, 'ci95': [1.0, 13.0], 'incremental_members': 28, 'method': 'stratified_did'}},
    'company_level': {'metric_id': 'monthly_repeat_rate', 'before': {'period': '2026-08', 'value': 11.0, 'numerator': 550, 'denominator': 5000},
                      'after': {'period': '2026-11', 'value': 10.0, 'numerator': 500, 'denominator': 5000},
                      'decomposition': [{'factor': 'denominator_change', 'pp': 0.0}, {'factor': 'campaign_and_season', 'pp': -1.1},
                                        {'factor': 'assistant', 'pp': 0.1, 'ci95': [0.05, 0.15]}]},
    'conclusion': {'level': 'supported', 'supported': ['…'], 'not_supported': ['…'], 'boundaries': ['…']}}
VALUES = {
    'baseline_balance': {'pre_period_gap_pp': -2.5},
    'pre_trend': {'periods': [{'period': '2026-05', 'gap_pp': -2.0}, {'period': '2026-06', 'gap_pp': -3.0}]},
    'window_complete': {'evaluable_batches': 5, 'incomplete_batches': 2},
    'denominator_change': {'pp': 0.0},
    'sample_selection': {'entries_without_exclusions': 520},
    'contamination': {'comparison_entries_with_coupon_in_window': 4},
    'falsification': '…'}
CHECKS = {'schema_version': 'w10-attribution-checks-0.1', 'checks': [
    {'id': k, 'question': '…', 'method': '…', 'value': v, 'status': 'pass', 'evidence': []} for k, v in VALUES.items()] + [
    {'id': 'redemption_lag', 'question': '…', 'method': '…', 'status': 'pass', 'evidence': [],
     'value': {'p95_days': 2.0, 'batches': [{'batch_ref': 'QH-B-1', 'redemption_rate': 0.5, 'completeness': 1.0, 'rate_status': 'final'},
                                            {'batch_ref': 'QH-B-9', 'redemption_rate': 0.2, 'completeness': 0.6, 'rate_status': 'as_of_snapshot'}]}},
    {'id': 'concurrent_campaigns', 'question': '…', 'method': '…', 'status': 'pass', 'evidence': [],
     'value': [{'name': '示例活动甲', 'treated_share': 0.2, 'comparison_share': 0.4, 'handling': '…'},
               {'name': '示例活动乙', 'treated_share': 1, 'comparison_share': 1, 'handling': '…'}]},
    {'id': 'reconciliation', 'question': '…', 'method': '…', 'status': 'pass', 'evidence': [], 'value': {'passed': True, 'report': 'artifacts/w10/reconcile.json'}}]}


def codes(r): return {p['code'] for p in r['problems']}
def lag_index(c): return next(i for i, k in enumerate(c['checks']) if k['id'] == 'redemption_lag')


def test_comparison_group_wording_in_schema():
    s = json.loads((D / 'contracts/w10/attribution_result.schema.json').read_text(encoding='utf-8'))
    assert '对照组' not in json.dumps(s['properties']['groups']['required'], ensure_ascii=False)
    assert 'comparison' in s['properties']['groups']['required']


def test_contract_fixes_factor_names_and_check_values(tmp_path):
    x = copy.deepcopy(RESULT); x['company_level']['decomposition'][0]['factor'] = 'denominator_cleanup'
    assert 'SCHEMA' in codes(self_check(*self_pkg(tmp_path / 'f', x)))
    c = copy.deepcopy(CHECKS); next(k for k in c['checks'] if k['id'] == 'contamination')['value'] = {'x': 1}
    assert 'SCHEMA' in codes(self_check(*self_pkg(tmp_path / 'v', checks=c)))
    c = copy.deepcopy(CHECKS); c['checks'].append({'id': 'my_extra_check', 'question': '…', 'method': '…', 'value': ['任意'], 'status': 'warn', 'evidence': []})
    assert self_check(*self_pkg(tmp_path / 'e', checks=c))['passed']   # extra checks of your own are allowed


def test_placebo_optional(tmp_path):
    c = copy.deepcopy(CHECKS); c['checks'].append({'id': 'placebo_launch_date', 'question': '…', 'method': '…', 'status': 'pass', 'evidence': [],
                                                 'value': {'fake_launch_date': '2026-06-15', 'attributable_pp': 0.4, 'ci95': [-5.8, 6.6]}})
    assert self_check(*self_pkg(tmp_path / 'a', checks=c))['passed']
    c['checks'][-1]['value']['fake_launch_date'] = '2026-10-01'
    assert 'K4' in codes(self_check(*self_pkg(tmp_path / 'b', checks=c)))


# reconciliation on a tiny hand-made package
def write_pkg(p, *, dnd_gets_coupon=False, upload_before_redeem=False, over_budget=False):
    def w(name, rows):
        with (p / name).open('w', encoding='utf-8', newline='') as f:
            wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
    o = lambda no, t, total, pay: {'ord_no': no, 'hy_id': 'QH1', 'shop_cd': '1203', 'ord_tm': t, 'ord_stat': '已完成', 'amt_total': total, 'amt_pay': pay, 'amt_rfd': '0.00', 'qty': '1', 'ch': '门店'}
    w('crm_order_export_v3.csv', [o('O1', '2026-09-20 10:00:00', '100.00', '90.00')])
    w('pos_order_export_v3.csv', [o('P1', '2026-09-21 11:00:00', '50.00', '50.00')])
    w('coupon_batches.csv', [{'batch_ref': 'QH-B-1', 'template_id': 'QH-MJ-10', 'face_value_yuan': '10' if not over_budget else '20',
                              'confirmer': 'QH-E-10231', 'confirmed_at': '2026-09-14 09:00:00', 'executed_at': '2026-09-14 09:01:00'}])
    n = 2 if not over_budget else 61
    w('coupons.csv', [{'coupon_id': f'C{i}', 'batch_ref': 'QH-B-1', 'member_id': 'U2' if (i == 1 and dnd_gets_coupon) else f'U{i + 10}',
                       'issued_at': '2026-09-14 09:01:00', 'status': 'redeemed' if i == 0 else 'issued'} for i in range(n)])
    w('coupon_redemptions.csv', [{'coupon_id': 'C0', 'member_id': 'U10', 'ord_no': 'O1', 'shop_cd': '1203', 'redeemed_at': '2026-09-20 10:00:00',
                                  'uploaded_at': '2026-09-19 10:00:00' if upload_before_redeem else '2026-09-21 09:00:00', 'upload_mode': 'next_day'}])
    w('member_identity.csv', [{'member_id': 'U2', 'contact_restriction': 'do_not_contact'}, {'member_id': 'U10', 'contact_restriction': ''}])
    (p / 'action_log.jsonl').write_text(json.dumps({'action_id': 'QH-ACT-COUPON-ISSUE', 'event': 'result', 'result': {'coupon_ids': [f'C{i}' for i in range(n)]}}) + '\n', encoding='utf-8')
    files = [f for f in sorted(p.iterdir()) if f.name != 'manifest.json']
    man = {'snapshot_at': '2027-01-25T00:00:00', 'sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
           'counts': {f.name: sum(1 for _ in csv.DictReader(f.open(encoding='utf-8'))) for f in files if f.suffix == '.csv'}}
    (p / 'manifest.json').write_text(json.dumps(man), encoding='utf-8')
    return p


def test_reconcile_clean(tmp_path):
    r = reconcile(write_pkg(tmp_path)); assert r['passed'], r['problems']


@pytest.mark.parametrize('kw,rule', [({'dnd_gets_coupon': True}, 'R4'), ({'upload_before_redeem': True}, 'R2'), ({'over_budget': True}, 'R3')])
def test_reconcile_catches(tmp_path, kw, rule):
    r = reconcile(write_pkg(tmp_path, **kw)); assert rule in {p['rule'] for p in r['problems']}, r['problems']


def test_reconcile_tampered_file(tmp_path):
    p = write_pkg(tmp_path); (p / 'coupons.csv').write_text((p / 'coupons.csv').read_text(encoding='utf-8') + '', encoding='utf-8')
    with (p / 'coupons.csv').open('a', encoding='utf-8') as f: f.write('C9,QH-B-1,U99,2026-09-14 09:01:00,issued\n')
    assert 'R5' in {x['rule'] for x in reconcile(p)['problems']}


# self-check (student side, no standard): judged items only; the standard items are listed as not judged
def self_pkg(tmp_path, result=RESULT, checks=CHECKS):
    pkg = tmp_path / 'pkg'; pkg.mkdir(parents=True); art = tmp_path / 'art'; art.mkdir()
    man = {'upstream': {'ontology': RESULT['references']['semantic']['ontology'], 'rules_version': RESULT['references']['semantic']['rules_version']}}
    (pkg / 'manifest.json').write_text(json.dumps(man), encoding='utf-8')
    r = copy.deepcopy(result); r['data']['manifest_sha256'] = hashlib.sha256((pkg / 'manifest.json').read_bytes()).hexdigest()
    (art / 'attribution_result.json').write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8')
    (art / 'attribution_checks.json').write_text(json.dumps(checks, ensure_ascii=False), encoding='utf-8')
    return art, pkg


def test_self_check_judges_only_what_needs_no_standard(tmp_path):
    r = self_check(*self_pkg(tmp_path)); assert r['passed'], r['problems']
    assert r['mode'] == 'self_check' and r['notice'].startswith('本次没有和标准值比较')
    assert {x['code'] for x in r['not_judged']} == {'P1', 'P2', 'P3', 'P4', 'K1', 'K3', 'L1'} and all(x['note'] == '批改时由课程方判' for x in r['not_judged'])
    far = copy.deepcopy(RESULT); far['estimates']['attributable'].update(pp=30.0, ci95=[25.0, 35.0])   # off the standard: not judged here
    assert self_check(*self_pkg(tmp_path / 'b', far))['passed']


def test_self_check_still_catches_contract_and_writing(tmp_path):
    art, pkg = self_pkg(tmp_path)
    x = json.loads((art / 'attribution_result.json').read_text(encoding='utf-8'))
    x['data']['manifest_sha256'] = 'f' * 64; x['outcome']['source'] = 'redemptions'; x['references']['semantic']['rules_version'] = 'x'
    x['estimates']['attributable']['ci95'] = [-0.5, 15.0]
    (art / 'attribution_result.json').write_text(json.dumps(x, ensure_ascii=False), encoding='utf-8')
    c = copy.deepcopy(CHECKS); c['checks'][lag_index(c)]['value']['batches'][1]['rate_status'] = 'final'; c['checks'] = [k for k in c['checks'] if k['id'] != 'pre_trend']
    (art / 'attribution_checks.json').write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')
    assert {'D1', 'L1', 'M2', 'K1', 'L2', 'K2'} <= {p['code'] for p in self_check(art, pkg)['problems']}


def test_self_check_warns_when_attributable_equals_raw_or_naive(tmp_path):
    for k in ('raw_difference_pp', 'naive_pre_post_pp'):
        x = copy.deepcopy(RESULT); x['estimates']['attributable']['pp'] = x['estimates'][k]
        r = self_check(*self_pkg(tmp_path / k, x))
        assert r['passed'] and [w['code'] for w in r['warnings'] if '基线' in w['detail']] == ['K1']   # a yellow light, not a failure
    assert not [w for w in self_check(*self_pkg(tmp_path / 'ok'))['warnings'] if '基线' in w['detail']]


# the course-provided interval function (platform/fde_product/w10/interval.py)
from fde_product.w10.interval import interval  # noqa: E402


def test_interval_one_rate_matches_hand_calculation():
    """8 members, 20 entries, 10 bought: clustered SE with g/(g-1) = sqrt(11 * 8/7) / 20."""
    ys = {'一': [1, 1, 1], '二': [1, 1, 1], '三': [1, 1], '四': [0, 0, 0], '五': [0, 0, 0], '六': [0, 0], '七': [1, 0], '八': [1, 0]}
    rows = [(m, 'all', y) for m, v in ys.items() for y in v]
    r = interval(rows, {'all': 1.0}, point=0.5)
    assert abs(r['se'] - (11 * 8 / 7) ** 0.5 / 20) < 1e-12 and abs(r['ci95'][1] - 0.5 - 1.96 * r['se']) < 1e-12
    assert r['cells']['all'] == {'entries': 20, 'members': 8, 'rate': 0.5, 'var': r['se'] ** 2}


def test_interval_combines_cells_linearly():
    rows = [(f'a{i}', 'A', i % 2) for i in range(10)] + [(f'b{i}', 'B', int(i < 3)) for i in range(10)]
    r = interval(rows, {'A': 1.0, 'B': -1.0})
    va, vb = r['cells']['A']['var'], r['cells']['B']['var']
    assert abs(r['estimate'] - 0.2) < 1e-12 and abs(r['se'] - (va + vb) ** 0.5) < 1e-12


@pytest.mark.parametrize('rows,coef,point,msg', [
    ([('m1', 'A', 1), ('m2', 'A', 0)], {'A': 1, 'B': -1}, None, '没有数据'),
    ([('m1', 'A', 1), ('m2', 'A', 0), ('m3', 'C', 1), ('m4', 'C', 0)], {'A': 1}, None, '没有系数'),
    ([('m1', 'A', 1), ('m1', 'A', 0)], {'A': 1}, None, '只有 1 个会员'),
    ([('m1', 'A', 2), ('m2', 'A', 0)], {'A': 1}, None, '0 或 1'),
    ([('m1', 'A', 1), ('', 'A', 0)], {'A': 1}, None, '没有会员号'),
    ([('m1', 'A', 1), ('m2', 'A', 0)], {'A': float('nan')}, None, '有限的数'),
    ([('m1', 'A', 1), ('m2', 'A', 0)], {'A': 1}, 0.4, '不是同一套'),
])
def test_interval_rejects_wrong_input(rows, coef, point, msg):
    with pytest.raises(ValueError, match=msg): interval(rows, coef, point=point)
