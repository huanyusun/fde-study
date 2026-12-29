"""青禾 W10 分析模块单元测试：手算小数据验证边界与口径。

Run: .venv/bin/python -m pytest customer/w10/test_analysis.py -q
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis  # noqa: E402


def test_load_reads_the_practice_package():
    p = Path(__file__).resolve().parents[2] / 'examples/w10_practice'
    D = analysis.load(p / 'v3', p / 'v2')
    assert D['orders'] and D['coupons'] and len(D['manifest_sha256']) == 64


def test_outcome_window_open_left_closed_right():
    t = datetime(2026, 9, 14, 9, 0, 0)
    D = {
        'orders': {
            'M_AT_T': [(t, 10000)],
            'M_EXACT_60D': [(t + timedelta(days=60), 10000)],
            'M_OVER_60D': [(t + timedelta(days=60, seconds=1), 10000)],
            'M_INSIDE': [(t + timedelta(days=10), 5000)],
        }
    }
    assert analysis.outcome(D, 'M_AT_T', t) == 0
    assert analysis.outcome(D, 'M_EXACT_60D', t) == 1
    assert analysis.outcome(D, 'M_OVER_60D', t) == 0
    assert analysis.outcome(D, 'M_INSIDE', t) == 1
    assert analysis.outcome(D, 'M_NONE', t) == 0


def test_comparison_entry_rule_no_repeat_and_later_coupon_kept():
    # M1: 消费 1200 元、60 天前买过、入组后第 10 天才收到券 -> 应保留在比较组，且第 63 天后因已收过券不再入组
    # M2: 消费 1200 元、60 天前买过、无券 -> 9/14 入组，中间 60 天内不重复，11/16（第 63 天）再次入组
    # M3: 联系限制 no_sms -> 被排除
    # M4: 9/14 前已收到券 -> 被排除
    d0 = datetime(2026, 7, 10, 12, 0, 0)
    D = {
        'orders': {
            'M1': [(d0, 120000)],
            'M2': [(d0, 120000)],
            'M3': [(d0, 120000)],
            'M4': [(d0, 120000)],
        },
        'info': {
            'M1': {'tier': '银卡', 'excluded': False, 'contact': {''}},
            'M2': {'tier': '普通', 'excluded': False, 'contact': {''}},
            'M3': {'tier': '银卡', 'excluded': False, 'contact': {'no_sms'}},
            'M4': {'tier': '金卡', 'excluded': False, 'contact': {''}},
        },
        'coupons': [
            {'coupon_id': 'C1', 'batch_ref': 'B1', 'member_id': 'M1', 'issued_at': '2026-09-24 10:00:00', 'valid_until': '2026-10-24 10:00:00', 'status': 'issued'},
            {'coupon_id': 'C2', 'batch_ref': 'B0', 'member_id': 'M4', 'issued_at': '2026-09-14 08:00:00', 'valid_until': '2026-10-14 08:00:00', 'status': 'issued'},
        ],
    }
    co = analysis.comparison_entries(D)
    pairs = [(e['member'], e['t'].strftime('%Y-%m-%d')) for e in co]
    assert pairs == [('M1', '2026-09-14'), ('M2', '2026-09-14'), ('M2', '2026-11-16')]


def test_cells_and_attributable_hand_calculated_did_and_interval():
    # 手算两层（60-89|other 占 2/4=0.5，90-179|gold_day 占 2/4=0.5）
    # 层 1 (60-89|other):   T=1.0 (2/2), C=0.5 (1/2), PT=0.5 (1/2), PC=0.5 (1/2) -> DiD = +0.50
    # 层 2 (90-179|gold_day): T=0.5 (1/2), C=0.0 (0/2), PT=0.5 (1/2), PC=0.0 (0/2) -> DiD = 0.00
    # 加权点估计 = 0.5 * 0.50 + 0.5 * 0.00 = +0.25 (+25.00 pp)
    t_non_gold = datetime(2026, 9, 14, 10, 0, 0)
    t_gold_hit = datetime(2026, 10, 10, 10, 0, 0)
    t_pre = datetime(2025, 10, 6, 9, 0, 0)

    Tr = [
        {'member': 'T1', 't': t_non_gold, 'band': '60-89', 'gold': False, 'y': 1},
        {'member': 'T2', 't': t_non_gold, 'band': '60-89', 'gold': False, 'y': 1},
        {'member': 'T3', 't': t_gold_hit, 'band': '90-179', 'gold': True, 'y': 1},
        {'member': 'T4', 't': t_gold_hit, 'band': '90-179', 'gold': True, 'y': 0},
    ]
    Co = [
        {'member': 'C1', 't': t_non_gold, 'band': '60-89', 'gold': False, 'y': 1},
        {'member': 'C2', 't': t_non_gold, 'band': '60-89', 'gold': False, 'y': 0},
        {'member': 'C3', 't': t_gold_hit, 'band': '90-179', 'gold': True, 'y': 0},
        {'member': 'C4', 't': t_gold_hit, 'band': '90-179', 'gold': True, 'y': 0},
    ]
    PT = [
        {'member': 'PT1', 't': t_pre, 'band': '60-89', 'gold': False, 'y': 1},
        {'member': 'PT2', 't': t_pre, 'band': '60-89', 'gold': False, 'y': 0},
        {'member': 'PT3', 't': t_pre, 'band': '90-179', 'gold': True, 'y': 1},
        {'member': 'PT4', 't': t_pre, 'band': '90-179', 'gold': True, 'y': 0},
    ]
    PC = [
        {'member': 'PC1', 't': t_pre, 'band': '60-89', 'gold': False, 'y': 1},
        {'member': 'PC2', 't': t_pre, 'band': '60-89', 'gold': False, 'y': 0},
        {'member': 'PC3', 't': t_pre, 'band': '90-179', 'gold': True, 'y': 0},
        {'member': 'PC4', 't': t_pre, 'band': '90-179', 'gold': True, 'y': 0},
    ]

    layers = analysis.cells(Tr, Co, PT, PC)
    assert len(layers['60-89|other']['T']) == 2
    assert len(layers['90-179|gold_day']['T']) == 2
    assert len(layers['180-364|other']['T']) == 0  # 空格应自动跳过

    att = analysis.attributable(layers)
    assert att['pp'] == 25.0
    assert att['method'] == 'stratified_did'
    assert att['ci95'][0] < 25.0 < att['ci95'][1]
    assert set(att['layers'].keys()) == {'60-89|other', '90-179|gold_day'}


def test_company_level_denominator_change_and_assistant_decomposition():
    # 2026-08: A1(2单), A2(1单), F1(刷单冻结,1单), F2(刷单冻结,1单) -> 原始 1/4=25.0%, 剔除冻结 1/2=50.0%
    # 2026-11: A1(2单), A2(2单), A3(1单), A4(1单) -> 原始 2/4=50.0%, 剔除冻结 2/4=50.0%
    # 总变化 = +25.00 pp; 统一口径变化 = 0.00 pp; 分母变化 = +25.00 pp
    def row(hy, dt):
        return {'hy_id': hy, 'ord_tm': dt, 'ord_stat': '已完成', 'amt_pay': '100', 'amt_rfd': '0'}

    D = {
        'crm_rows': [
            row('A1', '2026-08-01 10:00:00'), row('A1', '2026-08-10 10:00:00'),
            row('A2', '2026-08-05 10:00:00'),
            row('F1', '2026-08-06 10:00:00'),
            row('F2', '2026-08-07 10:00:00'),
            row('A1', '2026-11-01 10:00:00'), row('A1', '2026-11-12 10:00:00'),
            row('A2', '2026-11-02 10:00:00'), row('A2', '2026-11-15 10:00:00'),
            row('A3', '2026-11-03 10:00:00'),
            row('A4', '2026-11-04 10:00:00'),
        ],
        'identity': [
            {'source_id': 'CRM:F1', 'exclusion': 'abnormal_identity'},
            {'source_id': 'CRM:F2', 'exclusion': 'frozen_brushing'},
            {'source_id': 'CRM:A1', 'exclusion': ''},
        ],
        'batches': [
            {'batch_ref': 'B1', 'executed_at': '2026-11-01 00:00:00'},
        ],
        'coupons': [
            # 30 天全落在 11 月 -> exposure = 1.0
            {'coupon_id': 'C1', 'batch_ref': 'B1', 'member_id': 'U1', 'issued_at': '2026-11-01 00:00:00', 'valid_until': '2026-12-01 00:00:00'},
            {'coupon_id': 'C2', 'batch_ref': 'B1', 'member_id': 'U2', 'issued_at': '2026-11-01 00:00:00', 'valid_until': '2026-12-01 00:00:00'},
        ],
    }
    att = {'pp': 25.0, 'ci95': [10.0, 40.0]}
    cl = analysis.company_level(D, att, [])
    assert cl['before'] == {'period': '2026-08', 'value': 25.0, 'numerator': 1, 'denominator': 4}
    assert cl['after'] == {'period': '2026-11', 'value': 50.0, 'numerator': 2, 'denominator': 4}
    dec = {d['factor']: d for d in cl['decomposition']}
    assert dec['denominator_change']['pp'] == 25.0
    # delta = 0.25 * 2 = 0.5 -> actual 2/4=50%, cf 2/3.5=57.1429% -> -7.14 pp
    assert dec['assistant']['pp'] == -7.14
    assert dec['assistant']['ci95'][0] <= dec['assistant']['pp'] <= dec['assistant']['ci95'][1]
    assert round(sum(d['pp'] for d in cl['decomposition']), 2) == 25.0


def test_conclusion_never_supported_when_ci_low_le_zero():
    c_weak = analysis.conclusion({'pp': 5.0, 'ci95': [-0.5, 10.5]}, {})
    assert c_weak['level'] == 'weak'
    c_zero = analysis.conclusion({'pp': 2.0, 'ci95': [0.0, 4.0]}, {})
    assert c_zero['level'] == 'weak'
    c_neg = analysis.conclusion({'pp': -1.0, 'ci95': [-5.0, 3.0]}, {})
    assert c_neg['level'] == 'not_supported'
    c_sup = analysis.conclusion({'pp': 5.0, 'ci95': [1.0, 9.0]}, {})
    assert c_sup['level'] == 'supported'
