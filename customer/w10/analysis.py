"""青禾 W10 分析模块（学员填写）：在官方数据包 v3 上算效果，写出 artifacts/w10/ 的两份结果文件。不调用模型。

运行（工程根目录）：
  .venv/bin/python customer/w10/analysis.py --v3 v3数据目录 --v2 v2数据目录 --out artifacts/w10
先在练习数据包上对：--v3 examples/w10_practice/v3 --v2 examples/w10_practice/v2 --out artifacts/w10_practice，
再用 tools/w10.py check --practice --artifacts artifacts/w10_practice --catalog 你的W03指标库catalog.json 逐步比对；对上了再换官方数据。

已经写好的（直接用）：
  load()           读 v2、v3，按会员归集有效订单
  write_outputs()  按 contracts/w10/ 校验并写出两份 JSON
  interval()       按会员聚类的区间（platform/fde_product/w10/interval.py，课程方写好；用法见那个文件开头）
你要写的：下面每个 raise NotImplementedError 的函数。口径照《作业任务书》「分析口径」表，不自己换。
函数可以拆、可以加，名字和返回的形状保持不变，main() 才能把它们串起来。

入组记录（entry）统一用一个 dict：
  {'member': 会员号, 't': 入组时刻 datetime, 'band': '60-89' | '90-179' | '180-364', 'gold': 是不是金卡（bool）, 'y': 60 天内有没有有效购买（0/1）}
处理人群的记录另带 'coupon'（券号）和 'batch'（批次号）。
"""
import argparse, csv, hashlib, json, sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'platform'))
from fde_product.w10.interval import interval  # noqa: E402,F401  (在 attributable() 里调用)

# 任务书「分析口径」表里写死的日期与门槛
LAUNCH = date(2026, 9, 14)            # 上线日；运行期从这天起
EVAL_LAST = date(2026, 11, 22)        # 可评估入组的最后一天
SNAPSHOT = datetime(2027, 1, 25)      # 快照
WINDOW = timedelta(days=60)           # 结果窗口：入组时刻之后的 60×24 小时，到期那一刻算在内，入组那一刻不算
ENTRY_HOUR = 9                        # 比较人群和上线前基线：每个周一 09:00 入组
GOLD_DAY = (date(2026, 10, 17), date(2026, 10, 18))   # 金卡会员日
BANDS = ('60-89', '90-179', '180-364')


# ---------- 已写好：读数 ----------

def read_csv(p):
    with open(p, encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))


def cents(s): return round(float(s) * 100)


def load(v3, v2):
    """读 v2（2024-09-01～2026-08-31 的订单）和 v3（之后到快照），返回一个 dict：
      orders    {会员号: [(下单时刻 datetime, 实付减退款的分), ...]}，只含有效订单（未取消、实付减退款大于零），按时间排好，CRM 与 POS 都在
      info      {会员号: {'tier': 等级, 'excluded': 身份待核/员工/异常（bool）, 'contact': 联系限制的集合}}；没有统一会员编号的账户不在里面
      crm_rows  CRM 订单原始行（公司级 monthly_repeat_rate 按 CRM 会员账户算，要用账户号 hy_id，不要换成会员号）
      identity、coupons、batches、redemptions、events、calendar：v3 各文件的原始行（字段见 README_v3.md）
      manifest、manifest_sha256：v3 的 manifest.json 与它的 SHA-256（结果文件 data 一段要用）
      v3：v3 数据目录（跑对账 reconcile 要用）"""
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


# ---------- 要你写：入组与结果 ----------

def outcome(D, member, t):
    """这个会员在 (t, t + 60 天] 里有没有有效购买，返回 0 或 1。按订单算，不按核销算。"""
    raise NotImplementedError('outcome：入组后 60 天内有没有有效购买')


def treated_entries(D):
    """处理人群：执行于 LAUNCH～EVAL_LAST 的批次发出的每一张券，一张券一条入组记录（另带 'coupon'、'batch'）；入组时刻是批次执行时刻。"""
    raise NotImplementedError('treated_entries：处理人群的入组记录')


def comparison_entries(D):
    """比较人群：2026-09-14～11-16 每个周一 09:00，照任务书的条件判断，只用入组那一刻以前的信息；60 天内不重复入组。"""
    raise NotImplementedError('comparison_entries：比较人群的入组记录')


def pre_period_entries(D):
    """上线前基线：同样两个入组过程放到 2025-09-01～2026-07-13 的 46 个周一。返回 (上线前处理一侧, 上线前比较一侧) 两个列表。"""
    raise NotImplementedError('pre_period_entries：上线前两组的入组记录')


# ---------- 要你写：估计 ----------

def cells(Tr, Co, PT, PC):
    """分层：返回 {层名: {'T': [...], 'C': [...], 'PT': [...], 'PC': [...]}}。层 = 沉睡档 × 是否受金卡会员日影响；
    上线前两侧只按沉睡档分，同一份上线前记录放进这一档的两个层里。"""
    raise NotImplementedError('cells：按任务书分层')


def attributable(layers):
    """可归因增量与区间。返回 {'pp', 'ci95', 'method', 'layers'}（pp、ci95 用百分点）。
    另可返回 'adjustments'：[{'step': 步骤名, 'pp': 这一步让数变了多少}]，写进结果的 estimates.adjustments。
    先自己算点估计：每层 (T − C) − (PT − PC)，按处理人群入组人次加权。
    再调用 interval(rows, coef, point=你的点估计)：rows 是每一格的 (会员号, (层名, 'T'/'C'/'PT'/'PC'), y)，
    coef 是每一格在增量里的系数（正负号 × 这一层的权重）；它和点估计必须是同一套，不同 interval 会报错。"""
    raise NotImplementedError('attributable：分层差分加权，区间调用 interval()')


def comparisons(Tr, Co, D):
    """原始差、只比上线前后、上线前差距，返回 {'raw_difference_pp', 'naive_pre_post_pp', 'pre_period_gap_pp'}（百分点）。"""
    raise NotImplementedError('comparisons：三个对比数')


def company_level(D, att, Tr):
    """公司级 monthly_repeat_rate（CRM 会员账户，2026-08 对 2026-11）：before、after 各写 period、value（百分比）、numerator、denominator；
    decomposition 三项：denominator_change、assistant（带 ci95）、campaign_and_season（相减得出）。换算方法见任务书「公司级拆分」。"""
    raise NotImplementedError('company_level：公司级拆分')


def checks(D, Tr, Co, PT, PC, est):
    """attribution_checks.json 的 checks 列表：必做九项、reconciliation 一项，选做 placebo_launch_date。
    每项写 id、question、method、value、status（pass/warn/fail）、evidence；各项 value 的写法见任务书「各项检查的值怎样写」与契约。"""
    raise NotImplementedError('checks：九项检查')


def conclusion(att, est):
    """结论与边界：{'level': 'supported' | 'weak' | 'not_supported', 'supported': [...], 'not_supported': [...], 'boundaries': [至少一条]}。
    区间下沿不大于 0 时 level 不能写 supported。"""
    raise NotImplementedError('conclusion：结论档位与边界')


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
