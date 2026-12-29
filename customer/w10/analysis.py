"""青禾 W10 分析模块（学员填写）：在官方数据包 v3 上算效果，写出 artifacts/w10/ 的两份结果文件。不调用模型。

运行（工程根目录）：
  .venv/bin/python customer/w10/analysis.py --v3 v3数据目录 --v2 v2数据目录 --out artifacts/w10
先在练习数据包上对：--v3 examples/w10_practice/v3 --v2 examples/w10_practice/v2 --out artifacts/w10_practice，
再用 tools/w10.py check --practice --artifacts artifacts/w10_practice --catalog artifacts/w03/library/catalog.json 逐步比对；对上了再换官方数据。
"""
import argparse, csv, hashlib, json, math, sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'platform'))
from fde_product.w10.interval import interval  # noqa: E402
from fde_product.w10.reconcile import reconcile as run_reconcile  # noqa: E402

# 任务书「分析口径」表里写死的日期与门槛
LAUNCH = date(2026, 9, 14)            # 上线日；运行期从这天起
EVAL_LAST = date(2026, 11, 22)        # 可评估入组的最后一天
SNAPSHOT = datetime(2027, 1, 25)      # 快照
WINDOW = timedelta(days=60)           # 结果窗口：入组时刻之后的 60×24 小时，到期那一刻算在内，入组那一刻不算
ENTRY_HOUR = 9                        # 比较人群和上线前基线：每个周一 09:00 入组
GOLD_DAY = (date(2026, 10, 17), date(2026, 10, 18))   # 金卡会员日
BANDS = ('60-89', '90-179', '180-364')

PRE_FIRST_MONDAY = date(2025, 9, 1)
PRE_LAST_MONDAY = date(2026, 7, 13)
COMP_LAST_MONDAY = date(2026, 11, 16)


# ---------- 已写好：读数 ----------

def read_csv(p):
    with open(p, encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))


def cents(s): return round(float(s) * 100)


def load(v3, v2):
    """读 v2（2024-09-01～2026-08-31 的订单）和 v3（之后到快照），返回一个 dict。"""
    v3, v2 = Path(v3), Path(v2); ident = read_csv(v3 / 'member_identity.csv')
    src = {r['source_id']: r['member_id'] for r in ident if r['member_id']}
    info = {}
    for r in ident:
        if not r['member_id']: continue
        x = info.setdefault(r['member_id'], {'tier': r['tier'], 'excluded': False, 'contact': set()})
        x['excluded'] |= bool(r['exclusion']); x['contact'].add(r['contact_restriction'])
    orders, crm_rows = defaultdict(list), []
    for d, fn, pre in ((v2, 'crm_order_export.csv', 'CRM:'), (v2, 'pos_order_export.csv', 'POS:'), (v3, 'crm_order_export_v3.csv', 'CRM:'), (v3, 'pos_order_export_v3.csv', 'POS:')):
        for r in read_csv(d / fn):
            if pre == 'CRM:': crm_rows.append(r)
            net = cents(r['amt_pay']) - cents(r['amt_rfd'])
            if r['ord_stat'] != '已取消' and net > 0 and (m := src.get(pre + r['hy_id'])):
                orders[m].append((datetime.fromisoformat(r['ord_tm']), net))
    for m in orders: orders[m].sort()
    man = v3 / 'manifest.json'
    return {'orders': dict(orders), 'info': info, 'crm_rows': crm_rows, 'identity': ident,
            'coupons': read_csv(v3 / 'coupons.csv'), 'batches': read_csv(v3 / 'coupon_batches.csv'), 'redemptions': read_csv(v3 / 'coupon_redemptions.csv'),
            'events': read_csv(v3 / 'data_events.csv'), 'calendar': read_csv(v3 / 'campaign_calendar.csv'),
            'manifest': json.loads(man.read_text(encoding='utf-8')), 'manifest_sha256': hashlib.sha256(man.read_bytes()).hexdigest(), 'v3': v3}


# ---------- 辅助函数 ----------

def _order_times(D):
    cache = D.get('_order_times')
    if cache is None:
        cache = {m: [dt for dt, _ in xs] for m, xs in D['orders'].items()}
        D['_order_times'] = cache
    return cache


def _coupon_times(D):
    cache = D.get('_coupon_times')
    if cache is None:
        by_m = defaultdict(list)
        for c in D['coupons']:
            by_m[c['member_id']].append(datetime.fromisoformat(c['issued_at']))
        for m in by_m:
            by_m[m].sort()
        cache = dict(by_m)
        D['_coupon_times'] = cache
    return cache


def _mondays(start_d, end_d):
    out, cur = [], start_d
    while cur <= end_d:
        out.append(datetime(cur.year, cur.month, cur.day, ENTRY_HOUR, 0, 0))
        cur += timedelta(days=7)
    return out


def _band_of(days):
    if days is None or days < 60:
        return None
    if days <= 89:
        return '60-89'
    if days <= 179:
        return '90-179'
    return '180-364'


def _spend_and_days(D, member, t):
    xs = D['orders'].get(member)
    if not xs:
        return 0, None
    ts = _order_times(D)[member]
    idx = bisect_left(ts, t)  # 严格早于入组时刻 t
    if idx == 0:
        return 0, None
    last_dt = ts[idx - 1]
    days = (t.date() - last_dt.date()).days
    cutoff = t - timedelta(days=365)
    lo = bisect_left(ts, cutoff, 0, idx)
    spend = sum(xs[i][1] for i in range(lo, idx))
    return spend, days


def _is_excluded(D, member):
    meta = D['info'].get(member)
    if not meta:
        return True
    if meta['excluded']:
        return True
    if any(meta['contact']):
        return True
    return False


def _has_coupon_up_to(D, member, t):
    cs = _coupon_times(D).get(member)
    if not cs:
        return False
    return bisect_right(cs, t) > 0


def _hit_gold_day(e):
    d = e['t'].date()
    return bool(e['gold']) and d <= GOLD_DAY[1] and (d + timedelta(days=60)) >= GOLD_DAY[0]


def _rate(entries):
    return sum(e['y'] for e in entries) / len(entries)


def _frozen_crm_accounts(D):
    out = set()
    for r in D['identity']:
        sid = r.get('source_id') or ''
        if sid.startswith('CRM:') and r.get('exclusion') in ('abnormal_identity', 'frozen_brushing'):
            out.add(sid[4:])
    return out


def _monthly_repeat_stats(D, ym, excluded_accounts=None):
    counts = Counter()
    for r in D['crm_rows']:
        if r['ord_tm'][:7] != ym:
            continue
        if excluded_accounts and r['hy_id'] in excluded_accounts:
            continue
        net = cents(r['amt_pay']) - cents(r['amt_rfd'])
        if r['ord_stat'] != '已取消' and net > 0:
            counts[r['hy_id']] += 1
    den = len(counts)
    num = sum(1 for v in counts.values() if v >= 2)
    val = round(num / den * 100, 2) if den else 0.0
    return {'period': ym, 'value': val, 'numerator': num, 'denominator': den}


# ---------- 要你写：入组与结果 ----------

def outcome(D, member, t):
    """这个会员在 (t, t + 60 天] 里有没有有效购买，返回 0 或 1。按订单算，不按核销算。"""
    ts = _order_times(D).get(member)
    if not ts:
        return 0
    lo = bisect_right(ts, t)
    hi = bisect_right(ts, t + WINDOW)
    return 1 if hi > lo else 0


def treated_entries(D):
    """处理人群：执行于 LAUNCH～EVAL_LAST 的批次发出的每一张券，一张券一条入组记录（另带 'coupon'、'batch'）；入组时刻是批次执行时刻。"""
    eval_batches = {}
    for b in D['batches']:
        et = datetime.fromisoformat(b['executed_at'])
        if LAUNCH <= et.date() <= EVAL_LAST:
            eval_batches[b['batch_ref']] = et
    out = []
    for c in D['coupons']:
        bref = c['batch_ref']
        if bref not in eval_batches:
            continue
        t = eval_batches[bref]
        m = c['member_id']
        _, days = _spend_and_days(D, m, t)
        band = _band_of(days)
        # 按任务书「执行于 2026-09-14～11-22 批次发出的每一张券」全部纳入处理人群；
        # 官方 v3 有 3 张券因会员在拉名单至批次执行间下过单导致执行时刻 days<60（名单日分别为 74/74/67 天），
        # 保留券记录并归入最近沉睡档 60-89（详见《验收材料》第六节边界说明）。
        if band is None:
            band = '60-89'
        gold = (D['info'].get(m, {}).get('tier') == '金卡')
        out.append({
            'member': m,
            't': t,
            'band': band,
            'gold': gold,
            'y': outcome(D, m, t),
            'coupon': c['coupon_id'],
            'batch': bref,
        })
    return out


def _comparison_entries_impl(D, apply_exclusions=True):
    out = []
    last_entered = {}
    members = sorted(D['info'].keys())
    for t in _mondays(LAUNCH, COMP_LAST_MONDAY):
        for m in members:
            if apply_exclusions and (_is_excluded(D, m) or _has_coupon_up_to(D, m, t)):
                continue
            prev = last_entered.get(m)
            if prev is not None and (t - prev) < WINDOW:
                continue
            spend, days = _spend_and_days(D, m, t)
            if not (100000 <= spend < 150000):
                continue
            band = _band_of(days)
            if band is None:
                continue
            last_entered[m] = t
            out.append({
                'member': m,
                't': t,
                'band': band,
                'gold': D['info'][m]['tier'] == '金卡',
                'y': outcome(D, m, t),
            })
    return out


def comparison_entries(D):
    """比较人群：2026-09-14～11-16 每个周一 09:00，照任务书的条件判断，只用入组那一刻以前的信息；60 天内不重复入组。"""
    return _comparison_entries_impl(D, apply_exclusions=True)


def pre_period_entries(D):
    """上线前基线：同样两个入组过程放到 2025-09-01～2026-07-13 的 46 个周一。返回 (上线前处理一侧, 上线前比较一侧) 两个列表。"""
    pt, pc = [], []
    last_pt, last_pc = {}, {}
    members = sorted(D['info'].keys())
    for t in _mondays(PRE_FIRST_MONDAY, PRE_LAST_MONDAY):
        for m in members:
            if _is_excluded(D, m):
                continue
            spend, days = _spend_and_days(D, m, t)
            band = _band_of(days)
            if band is None:
                continue
            if spend >= 150000:
                prev = last_pt.get(m)
                if prev is None or (t - prev) >= WINDOW:
                    last_pt[m] = t
                    pt.append({'member': m, 't': t, 'band': band, 'gold': D['info'][m]['tier'] == '金卡', 'y': outcome(D, m, t)})
            elif 100000 <= spend < 150000:
                prev = last_pc.get(m)
                if prev is None or (t - prev) >= WINDOW:
                    last_pc[m] = t
                    pc.append({'member': m, 't': t, 'band': band, 'gold': D['info'][m]['tier'] == '金卡', 'y': outcome(D, m, t)})
    return pt, pc


def _pre_all_treated_no_dedup(D):
    """只比上线前后：上线前每个周一全部满足条件（近 12 个月净消费满 1,500 元、满 60 天、同样排除）的会员，不做 60 天不重复入组。"""
    out = []
    members = sorted(D['info'].keys())
    for t in _mondays(PRE_FIRST_MONDAY, PRE_LAST_MONDAY):
        for m in members:
            if _is_excluded(D, m):
                continue
            spend, days = _spend_and_days(D, m, t)
            if spend >= 150000 and days is not None and days >= 60:
                out.append({'member': m, 't': t, 'y': outcome(D, m, t)})
    return out


# ---------- 要你写：估计 ----------

def cells(Tr, Co, PT, PC):
    """分层：返回 {层名: {'T': [...], 'C': [...], 'PT': [...], 'PC': [...]}}。层 = 沉睡档 × 是否受金卡会员日影响；
    上线前两侧只按沉睡档分，同一份上线前记录放进这一档的两个层里。"""
    layers = {}
    for band in BANDS:
        pt_b = [e for e in PT if e['band'] == band]
        pc_b = [e for e in PC if e['band'] == band]
        for hit, suffix in ((False, 'other'), (True, 'gold_day')):
            name = f'{band}|{suffix}'
            layers[name] = {
                'T': [e for e in Tr if e['band'] == band and _hit_gold_day(e) == hit],
                'C': [e for e in Co if e['band'] == band and _hit_gold_day(e) == hit],
                'PT': pt_b,
                'PC': pc_b,
            }
    return layers


def attributable(layers):
    """可归因增量与区间。返回 {'pp', 'ci95', 'method', 'layers', 'adjustments'}（pp、ci95 用百分点）。"""
    active = [k for k, v in layers.items() if v['T']]
    total_t = sum(len(layers[k]['T']) for k in active)
    point = 0.0
    rows, coef = [], {}
    layer_summary = {}
    for k in active:
        L = layers[k]
        w = len(L['T']) / total_t
        rt, rc, rpt, rpc = _rate(L['T']), _rate(L['C']), _rate(L['PT']), _rate(L['PC'])
        diff = (rt - rc) - (rpt - rpc)
        point += w * diff
        for g, sign in (('T', 1.0), ('C', -1.0), ('PT', -1.0), ('PC', 1.0)):
            cell_key = (k, g)
            coef[cell_key] = sign * w
            for e in L[g]:
                rows.append((e['member'], cell_key, e['y']))
        layer_summary[k] = {
            'weight': round(w, 4),
            'treated_n': len(L['T']),
            'comparison_n': len(L['C']),
            'pre_treated_n': len(L['PT']),
            'pre_comparison_n': len(L['PC']),
            'did_pp': round(diff * 100, 2),
        }
    iv = interval(rows, coef, point=point)

    # 计算三步调整（原始差 -> 扣上线前差距 -> 按沉睡档分层 -> 再按金卡会员日分层）
    all_t = [e for k in layers for e in layers[k]['T']]
    all_c = [e for k in layers for e in layers[k]['C']]
    all_pt, all_pc = [], []
    seen_band = set()
    for k in layers:
        b = k.split('|')[0]
        if b not in seen_band:
            seen_band.add(b)
            all_pt.extend(layers[k]['PT'])
            all_pc.extend(layers[k]['PC'])
    raw_diff = _rate(all_t) - _rate(all_c)
    pre_gap = _rate(all_pt) - _rate(all_pc)
    did_unstrat = raw_diff - pre_gap

    # 仅按沉睡档分层（不按金卡会员日拆）
    did_band = 0.0
    for b in BANDS:
        tb = [e for e in all_t if e['band'] == b]
        if not tb:
            continue
        cb = [e for e in all_c if e['band'] == b]
        ptb = [e for e in all_pt if e['band'] == b]
        pcb = [e for e in all_pc if e['band'] == b]
        wb = len(tb) / len(all_t)
        did_band += wb * ((_rate(tb) - _rate(cb)) - (_rate(ptb) - _rate(pcb)))

    adjustments = [
        {'step': 'pre_period_gap', 'pp': round((did_unstrat - raw_diff) * 100, 2)},
        {'step': 'dormancy_strata', 'pp': round((did_band - did_unstrat) * 100, 2)},
        {'step': 'campaign_exposure', 'pp': round((point - did_band) * 100, 2)},
    ]

    return {
        'pp': round(point * 100, 2),
        'ci95': [round(iv['ci95'][0] * 100, 2), round(iv['ci95'][1] * 100, 2)],
        'method': 'stratified_did',
        'layers': layer_summary,
        'adjustments': adjustments,
    }


def comparisons(Tr, Co, D):
    """原始差、只比上线前后、上线前差距，返回 {'raw_difference_pp', 'naive_pre_post_pp', 'pre_period_gap_pp'}（百分点）。"""
    PT, PC = pre_period_entries(D)
    pre_all_t = _pre_all_treated_no_dedup(D)
    raw_diff = (_rate(Tr) - _rate(Co)) * 100
    naive_pre_post = (_rate(Tr) - _rate(pre_all_t)) * 100
    pre_gap = (_rate(PT) - _rate(PC)) * 100
    return {
        'raw_difference_pp': round(raw_diff, 2),
        'naive_pre_post_pp': round(naive_pre_post, 2),
        'pre_period_gap_pp': round(pre_gap, 2),
    }


def _nov_coupon_exposure_sum(D):
    """执行到 2026-11-30 的每张券，其 30 天有效期落在 2026-11 的天数 ÷ 30 之和。"""
    nov_start = datetime(2026, 11, 1, 0, 0, 0)
    nov_end = datetime(2026, 12, 1, 0, 0, 0)
    batch_exec = {b['batch_ref']: datetime.fromisoformat(b['executed_at']) for b in D['batches']}
    total = 0.0
    for c in D['coupons']:
        et = batch_exec.get(c['batch_ref'])
        if et is None or et.date() > date(2026, 11, 30):
            continue
        iss = datetime.fromisoformat(c['issued_at'])
        val = datetime.fromisoformat(c['valid_until'])
        lo = max(iss, nov_start)
        hi = min(val, nov_end)
        if hi > lo:
            total += ((hi - lo).total_seconds() / 86400.0) / 30.0
    return total


def company_level(D, att, Tr):
    """公司级 monthly_repeat_rate（CRM 会员账户，2026-08 对 2026-11）。"""
    before_raw = _monthly_repeat_stats(D, '2026-08')
    after_raw = _monthly_repeat_stats(D, '2026-11')
    frozen = _frozen_crm_accounts(D)
    before_clean = _monthly_repeat_stats(D, '2026-08', frozen)
    after_clean = _monthly_repeat_stats(D, '2026-11', frozen)

    total_pp = round(after_raw['value'] - before_raw['value'], 2)
    clean_pp = round(after_clean['value'] - before_clean['value'], 2)
    denom_pp = round(total_pp - clean_pp, 2)

    # 沉睡召回券假设每人在 11 月只多买 1 次 -> 按月内复购率（>=2单 / >=1单）定义，新增单次购买只进分母、不进分子
    exp_sum = _nov_coupon_exposure_sum(D)
    num_c, den_c = after_clean['numerator'], after_clean['denominator']

    def _assistant_effect_pp(pp_val):
        delta = (pp_val / 100.0) * exp_sum
        if den_c <= 0 or (den_c - delta) <= 0:
            return 0.0
        actual_r = num_c / den_c
        cf_r = num_c / (den_c - delta)
        return round((actual_r - cf_r) * 100.0, 2)

    asst_pp = _assistant_effect_pp(att['pp'])
    ci_a = _assistant_effect_pp(att['ci95'][0])
    ci_b = _assistant_effect_pp(att['ci95'][1])
    asst_ci = [min(ci_a, ci_b), max(ci_a, ci_b)]
    camp_pp = round(total_pp - denom_pp - asst_pp, 2)

    return {
        'metric_id': 'monthly_repeat_rate',
        'before': before_raw,
        'after': after_raw,
        'decomposition': [
            {'factor': 'denominator_change', 'pp': denom_pp},
            {'factor': 'assistant', 'pp': asst_pp, 'ci95': asst_ci},
            {'factor': 'campaign_and_season', 'pp': camp_pp},
        ],
    }


def checks(D, Tr, Co, PT, PC, est):
    """attribution_checks.json 的 checks 列表：必做九项 + reconciliation 一项。"""
    out = []

    # 1. baseline_balance
    pre_gap = est['pre_period_gap_pp']
    out.append({
        'id': 'baseline_balance',
        'question': '两组起点差多少？',
        'method': '在上线前 2025-09-01～2026-07-13 的 46 个周一按相同入组口径构造上线前两组，计算两组整体 60 天回购率之差（不分层）。',
        'value': {'pre_period_gap_pp': pre_gap},
        'status': 'warn' if abs(pre_gap) >= 2.0 else 'pass',
        'evidence': ['data/v2/crm_order_export.csv', 'data/v2/pos_order_export.csv', 'data/qinghe-w10-v3.0/member_identity.csv'],
    })

    # 2. pre_trend
    pt_by_m = defaultdict(list)
    pc_by_m = defaultdict(list)
    for e in PT:
        pt_by_m[e['t'].strftime('%Y-%m')].append(e)
    for e in PC:
        pc_by_m[e['t'].strftime('%Y-%m')].append(e)
    periods = []
    for ym in sorted(pt_by_m.keys()):
        if not pt_by_m[ym] or not pc_by_m[ym]:
            continue
        gap = round((_rate(pt_by_m[ym]) - _rate(pc_by_m[ym])) * 100, 2)
        periods.append({'period': ym, 'gap_pp': gap})
    gaps = [p['gap_pp'] for p in periods]
    spread = (max(gaps) - min(gaps)) if gaps else 0.0
    out.append({
        'id': 'pre_trend',
        'question': '上线前两组的趋势大致平行吗？',
        'method': '按上线前处理侧有入组的自然月分期，计算每月两组整体 60 天回购率之差（百分点），检查是否存在持续单向扩大或缩小趋势。',
        'value': {'periods': periods},
        'status': 'warn' if spread > 5.0 else 'pass',
        'evidence': ['data/v2/crm_order_export.csv', 'data/v2/pos_order_export.csv'],
    })

    # 3. window_complete
    eval_cnt = sum(1 for b in D['batches'] if LAUNCH <= datetime.fromisoformat(b['executed_at']).date() <= EVAL_LAST)
    incomp_cnt = sum(1 for b in D['batches'] if datetime.fromisoformat(b['executed_at']).date() > EVAL_LAST)
    out.append({
        'id': 'window_complete',
        'question': '哪些批次不在可评估范围（执行晚于 2026-11-22，窗口来不及在快照前看完整）？怎样处理？',
        'method': '按任务书固定切点划分：2026-09-14～11-22 执行的批次纳入主归因估计；晚于 2026-11-22 执行的批次按固定切点全部排除出主归因（官方 v3 中共 13 批，其中 12 批截至 2027-01-25 快照未满 60 天，11 月 23 日 1 批虽已满窗仍按切点排除），不把排除批次当成无效果。',
        'value': {'evaluable_batches': eval_cnt, 'incomplete_batches': incomp_cnt},
        'status': 'warn' if incomp_cnt > 0 else 'pass',
        'evidence': ['data/qinghe-w10-v3.0/coupon_batches.csv'],
    })

    # 4. redemption_lag
    lags = sorted(
        (datetime.fromisoformat(r['uploaded_at']) - datetime.fromisoformat(r['redeemed_at'])).total_seconds() / 86400.0
        for r in D['redemptions']
    )
    n_lags = len(lags)
    p95_idx = min(int(0.95 * n_lags), n_lags - 1) if n_lags else 0
    p95_days = round(lags[p95_idx], 2) if n_lags else 0.0
    max_lag = max(lags) if lags else 0.0

    coupons_by_batch = defaultdict(list)
    for c in D['coupons']:
        coupons_by_batch[c['batch_ref']].append(c)
    coupon_to_batch = {c['coupon_id']: c['batch_ref'] for c in D['coupons']}
    red_by_batch = Counter(coupon_to_batch.get(r['coupon_id']) for r in D['redemptions'] if r['coupon_id'] in coupon_to_batch)

    batch_rows = []
    has_incomplete_red = False
    for b in D['batches']:
        bref = b['batch_ref']
        members_n = int(b['members'])
        red_rate = round(red_by_batch[bref] / members_n, 3) if members_n else 0.0
        start = datetime.fromisoformat(b['executed_at'])
        c_list = coupons_by_batch.get(bref, [])
        end = max((datetime.fromisoformat(c['valid_until']) for c in c_list), default=start + timedelta(days=30))
        if end + timedelta(days=max_lag) <= SNAPSHOT:
            comp = 1.0
        else:
            span = (end - start).total_seconds()
            probs = []
            for i in range(60):
                mid = start + timedelta(seconds=span * (i + 0.5) / 60.0)
                if mid > SNAPSHOT:
                    probs.append(0.0)
                else:
                    avail = (SNAPSHOT - mid).total_seconds() / 86400.0
                    probs.append(bisect_right(lags, avail) / n_lags if n_lags else 1.0)
            comp = round(sum(probs) / 60.0, 3)
        rstatus = 'final' if comp >= 0.98 else 'as_of_snapshot'
        if rstatus != 'final':
            has_incomplete_red = True
        batch_rows.append({
            'batch_ref': bref,
            'redemption_rate': red_rate,
            'completeness': comp,
            'rate_status': rstatus,
        })
    out.append({
        'id': 'redemption_lag',
        'question': '核销从发生到回传要多久（报 P95）？各批的回传完整度多少？',
        'method': '主归因按订单算不受核销回传影响；核销延迟按全部核销记录（uploaded_at - redeemed_at，天）排序取第 floor(0.95n)+1 位不插值；各批按有效期内 60 等分中点与延迟分布估算回传完整度，低于 0.98 标 as_of_snapshot。',
        'value': {'p95_days': p95_days, 'batches': batch_rows},
        'status': 'warn' if has_incomplete_red else 'pass',
        'evidence': ['data/qinghe-w10-v3.0/coupon_redemptions.csv', 'data/qinghe-w10-v3.0/coupons.csv', 'data/qinghe-w10-v3.0/coupon_batches.csv'],
    })

    # 5. concurrent_campaigns
    camp_vals = []
    for c in D['calendar']:
        name = c['name']
        s_d = date.fromisoformat(c['start'])
        e_d = date.fromisoformat(c['end'])
        if c['scope'] == 'tier':
            def _hit(e, sd=s_d, ed=e_d):
                d = e['t'].date()
                return bool(e['gold']) and d <= ed and (d + timedelta(days=60)) >= sd
        else:
            def _hit(e, sd=s_d):
                return (e['t'].date() + timedelta(days=60)) >= sd
        t_share = round(sum(1 for e in Tr if _hit(e)) / len(Tr), 3) if Tr else 0.0
        c_share = round(sum(1 for e in Co if _hit(e)) / len(Co), 3) if Co else 0.0
        if c['scope'] == 'tier':
            direction = '高估' if t_share > c_share else '低估'
            handling = (
                f'仅覆盖金卡会员且两组暴露比例不同（处理组 {t_share:.1%} vs 比较组 {c_share:.1%}），在分层差分中按「是否受金卡会员日影响」单独分层；'
                f'不分层会把金卡会员日短信带来的额外回购混入组间差，使估计向{direction}方向偏置。'
            )
        else:
            t_ov = sum(1 for e in Tr if e['t'].date() <= e_d and (e['t'].date() + timedelta(days=60)) >= s_d)
            c_ov = sum(1 for e in Co if e['t'].date() <= e_d and (e['t'].date() + timedelta(days=60)) >= s_d)
            t_ov_p = (t_ov / len(Tr)) if Tr else 0.0
            c_ov_p = (c_ov / len(Co)) if Co else 0.0
            if s_d <= date(2026, 11, 30):
                handling = (
                    f'全公司活动，按任务书「入组+60天不早于活动首日」口径计算两组占比为 {t_share:.1%} vs {c_share:.1%}；'
                    f'按 [{s_d.isoformat()}, {e_d.isoformat()}] 真实窗口交叠核对，处理组为 {t_ov_p:.1%}（{t_ov}/{len(Tr)}）、'
                    f'比较组为 {c_ov_p:.1%}（{c_ov}/{len(Co)}），两组真实交叠存在差异，无法依赖同步差分自动抵消，'
                    f'未单设分层，留作结论边界；公司级 2026-08→11 不可拆残差（campaign_and_season）可能包含该活动影响。'
                )
            else:
                handling = (
                    f'全公司活动（发生于 11 月之后，不影响 2026-08 对 2026-11 公司级月内复购率），'
                    f'按任务书口径两组占比为 {t_share:.1%} vs {c_share:.1%}（真实窗口交叠 {t_ov_p:.1%} vs {c_ov_p:.1%}），'
                    f'两组暴露存在差异且未单设分层，留作处理人群 60 天归因结论边界。'
                )
        camp_vals.append({
            'name': name,
            'treated_share': t_share,
            'comparison_share': c_share,
            'handling': handling,
        })
    out.append({
        'id': 'concurrent_campaigns',
        'question': '同期每个活动影响到哪一组、多少？怎样处理？',
        'method': '按任务书口径对照 campaign_calendar.csv 计算占比（金卡会员日按窗口交叠，全公司活动按入组+60天不早于活动首日），并在 handling 中补充真实窗口交叠核对；金卡会员日通过分层隔离，其余全公司活动未单设分层、留作边界。',
        'value': camp_vals,
        'status': 'warn',
        'evidence': ['data/qinghe-w10-v3.0/campaign_calendar.csv'],
    })

    # 6. denominator_change
    before_raw = _monthly_repeat_stats(D, '2026-08')
    after_raw = _monthly_repeat_stats(D, '2026-11')
    frozen = _frozen_crm_accounts(D)
    before_clean = _monthly_repeat_stats(D, '2026-08', frozen)
    after_clean = _monthly_repeat_stats(D, '2026-11', frozen)
    denom_pp = round((after_raw['value'] - before_raw['value']) - (after_clean['value'] - before_clean['value']), 2)
    out.append({
        'id': 'denominator_change',
        'question': '运行期内分母（会员账户数）有什么变化？',
        'method': '从 member_identity.csv 提取 CRM: 开头且 exclusion 为 abnormal_identity 或 frozen_brushing 的冻结账户，在 2026-08 与 2026-11 剔除重算月内复购率，原变化减统一口径变化即分母变化影响。',
        'value': {'pp': denom_pp, 'frozen_crm_accounts': len(frozen)},
        'status': 'warn' if abs(denom_pp) > 0 else 'pass',
        'evidence': ['data/qinghe-w10-v3.0/data_events.csv', 'data/qinghe-w10-v3.0/member_identity.csv'],
    })

    # 7. sample_selection
    co_no_excl = _comparison_entries_impl(D, apply_exclusions=False)
    out.append({
        'id': 'sample_selection',
        'question': '排除了谁？排除会不会让两组不可比？',
        'method': '对比较人群施加与发券一致的排除规则（身份待核、员工或异常/冻结账户、联系限制非空、入组前已收券），并与不做排除时的人次对比。',
        'value': {'entries_without_exclusions': len(co_no_excl), 'entries_with_exclusions': len(Co), 'excluded_entries': len(co_no_excl) - len(Co)},
        'status': 'pass' if len(co_no_excl) == len(Co) else 'warn',
        'evidence': ['data/qinghe-w10-v3.0/member_identity.csv', 'data/qinghe-w10-v3.0/list_runs.csv'],
    })

    # 8. contamination
    contam = 0
    ctimes = _coupon_times(D)
    for e in Co:
        cs = ctimes.get(e['member'])
        if not cs:
            continue
        lo = bisect_right(cs, e['t'])
        hi = bisect_right(cs, e['t'] + WINDOW)
        if hi > lo:
            contam += 1
    out.append({
        'id': 'contamination',
        'question': '比较人群里有没有人入组以后也收到了券？数出来有多少人次？',
        'method': '比较人群仅按入组时刻以前未收券筛选，入组后不事后删除；统计比较人群入组后 (t, t+60天] 窗口内收到券的人次。',
        'value': {'comparison_entries_with_coupon_in_window': contam},
        'status': 'warn' if contam > 0 else 'pass',
        'evidence': ['data/qinghe-w10-v3.0/coupons.csv', 'artifacts/w10/attribution_result.json'],
    })

    # 9. falsification
    out.append({
        'id': 'falsification',
        'question': '什么条件会让这个结论不成立？要补什么数据或检查？',
        'method': '列出差分归因在非随机准实验下的关键失效前提与补充验证手段。',
        'value': (
            '若运行期内存在只影响消费 1,500 元以上处理人群（而不影响 1,000～1,499 元比较人群）的未记录定向运营触达、门店私域跟进或商品结构变动，'
            '或两组原本的季节/大促响应弹性不同（例如双 11 对高消费沉睡客的拉动显著高于中消费客），平行趋势假设即告失效，可归因增量会被高估或低估。'
            '需补充：1）事前随机留出对照组（holdout）或门店级轮换实验；2）完整记录各部门短信、企微与门店电话触达日志；3）补做早于上线日的假上线日（placebo）检验。'
        ),
        'status': 'warn',
        'evidence': ['data/qinghe-w10-v3.0/campaign_calendar.csv', 'data/qinghe-w10-v3.0/data_events.csv'],
    })

    # 10. reconciliation
    rec = run_reconcile(D['v3'])
    out.append({
        'id': 'reconciliation',
        'question': '官方数据包 v3 自身账实与规则约束是否一致？',
        'method': '运行 tools/w10.py reconcile 核验核销-订单匹配、回传时间先后、批人数/面额/月预算上限、联系限制拦截、动作日志一致与 manifest SHA-256。',
        'value': {'passed': bool(rec['passed']), 'report': 'artifacts/w10/reconcile.json'},
        'status': 'pass' if rec['passed'] else 'fail',
        'evidence': ['artifacts/w10/reconcile.json'],
    })

    return out


def conclusion(att, est):
    """结论与边界：{'level': 'supported' | 'weak' | 'not_supported', 'supported': [...], 'not_supported': [...], 'boundaries': [至少一条]}。"""
    lo, hi = att['ci95']
    pp = att['pp']
    if lo > 0:
        level = 'supported'
        supported = [
            f'在可评估发券批次中，按沉睡档与金卡会员日分层差分后，处理人群 60 天回购率可归因增量为 {pp:+.2f} 个百分点（95% 区间 [{lo:+.2f}, {hi:+.2f}]，下沿大于 0）。',
            '该增量已扣除上线前两组原本差距，并与原始差、只比上线前后两个对照数分开报告。',
        ]
    elif pp > 0:
        level = 'weak'
        supported = [
            f'处理人群可归因增量点估计为 {pp:+.2f} 个百分点，但 95% 区间 [{lo:+.2f}, {hi:+.2f}] 包含 0，当前证据不足以确认统计上稳健的正向增量。',
        ]
    else:
        level = 'not_supported'
        supported = [
            f'在现有口径下，处理人群可归因增量点估计为 {pp:+.2f} 个百分点（95% 区间 [{lo:+.2f}, {hi:+.2f}]），未见正向可归因效果。',
        ]
    not_supported = [
        '不能把公司级 2026-08 至 2026-11 月内复购率的整段回升归因给会员运营助手（其中包含冻结刷单账户分母变化及双 11 会员节等同期因素）。',
        '不能拿原始差或只比上线前后替代可归因增量，也不能据本期数据承诺明年复购率提升幅度。',
        '晚于 2026-11-22 执行的批次按固定切点排除出主归因（其中多数截至快照未满 60 天窗口），且近期批次核销回传未完，尚不能得出终值结论。',
    ]
    boundaries = [
        '准实验差分依赖上线前平行趋势与无未记录组间差异冲击；趋势检查仅为旁证，不能排除同期只影响高消费沉睡客的其他因素。',
        '官方数据包 v3 为课程方按官方基线 Agent（W09 checkpoint）生成的教学数据，不代表学员自改系统的实测运行结果。',
        '核销回传存在延迟，主归因改按订单计算；回传完整度低于 0.98 的批次兑现率仅作截至快照口径。',
    ]
    return {'level': level, 'supported': supported, 'not_supported': not_supported, 'boundaries': boundaries}


# ---------- 已写好：串起来、写文件 ----------

def write_outputs(result, checks_list, out):
    """按 contracts/w10/ 校验以后写出两份文件；不合契约就报错并列出位置，不写文件。"""
    from jsonschema import Draft202012Validator, FormatChecker
    docs = {'attribution_result': result, 'attribution_checks': {'schema_version': 'w10-attribution-checks-0.1', 'checks': checks_list}}
    errs = []
    for name, obj in docs.items():
        schema = json.loads((ROOT / f'contracts/w10/{name}.schema.json').read_text(encoding='utf-8'))
        errs += [f"{name}: {'/'.join(map(str, e.absolute_path)) or '(整份)'} {e.message[:160]}" for e in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(obj)]
    if errs: raise SystemExit('不合契约，没有写文件：\n' + '\n'.join(errs))
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    for name, obj in docs.items(): (out / f'{name}.json').write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def main(argv=None):
    a = argparse.ArgumentParser(); a.add_argument('--v3', required=True); a.add_argument('--v2', required=True); a.add_argument('--out', default='artifacts/w10')
    x = a.parse_args(argv); D = load(x.v3, x.v2)
    Tr, Co = treated_entries(D), comparison_entries(D); PT, PC = pre_period_entries(D)
    est = comparisons(Tr, Co, D); att = attributable(cells(Tr, Co, PT, PC))
    up = D['manifest']['upstream']
    result = {
        'schema_version': 'w10-attribution-0.1',
        'data': {'package_id': D['manifest']['id'], 'manifest_sha256': D['manifest_sha256'], 'snapshot_at': '2027-01-25T00:00:00+08:00'},
        'references': {'metrics': [{'id': 'buyer_count', 'cohort': '每个入组人次（会员 × 入组时刻）', 'window': '入组后 60 天'},
                                   {'id': 'monthly_repeat_rate', 'cohort': '全部 CRM 会员账户', 'window': '自然月（2026-08、2026-11）'}],
                       'semantic': {'ontology': up['ontology'], 'rules_version': up['rules_version']}, 'baseline_assistant': up.get('baseline_assistant', '')},
        'unit': 'member_entry',
        'outcome': {'definition': '入组后 60 天内有有效购买（已支付且实付减退款大于零，CRM 与 POS 订单）', 'metric_id': 'buyer_count', 'window_days': 60, 'source': 'orders'},
        'groups': {'treated': {'rule': '可评估批次（执行于 2026-09-14～11-22）发出的每一张券', 'entries': len(Tr), 'members': len({e['member'] for e in Tr})},
                   'comparison': {'rule': '2026-09-14～11-16 每个周一 09:00，照任务书比较人群的条件', 'entries': len(Co), 'members': len({e['member'] for e in Co})}},
        'windows': {'baseline': ['2025-09-01', '2026-09-13'], 'run': ['2026-09-14', '2027-01-25'], 'evaluable_entry': ['2026-09-14', '2026-11-23']},
        'estimates': {**est, 'adjustments': att.get('adjustments', []),
                      'attributable': {'pp': att['pp'], 'ci95': att['ci95'], 'incremental_members': round(att['pp'] / 100 * len(Tr)), 'method': att['method']}},
        'company_level': company_level(D, att, Tr),
        'conclusion': conclusion(att, est)}
    write_outputs(result, checks(D, Tr, Co, PT, PC, result['estimates']), x.out)


if __name__ == '__main__':
    main()
