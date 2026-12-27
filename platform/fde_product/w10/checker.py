"""W10 attribution checker (zero model requests). The numbers it compares
against come from a standard file the course team passes in (fields: data, semantic, metric_ids, standard, campaigns, tolerance); no standard value is kept here.

check(artifacts, standard, contracts=None, catalog=None) -> {'passed', 'problems': [{'code', 'detail'}], 'warnings'}   (teacher side, with the standard)
self_check(artifacts, package, contracts=None, catalog=None) -> the same plus mode, notice, not_judged   (student side, no standard:
  the items that need it are listed as not judged, never passed; tools/w10.py check without --standard)
Percentages: company_level before/after values are percent (12.1 means 12.1%); every *_pp is percentage points.

Codes (technical threshold, design README section 7):
  SCHEMA / MISSING / NOT_JSON   the two files exist and follow contracts/w10
  D1  data.manifest_sha256 is the frozen v3 package
  M1  every references.metrics id is a W03 metric id (catalog), with cohort and window; outcome.metric_id among them
  M2  references.semantic has the W05 ontology w05_member@<sha> and the rules version of the standard
  P1  reproduce: attributable.pp within tolerance of the standard; ci95 holds the standard point
  P2  pre_period_gap_pp within its tolerance
  P3  treated / comparison entries within the relative tolerance
  P4  company level: |assistant| <= the bound, and its share of the raw company change <= the share bound
  K1  no confusing correlation with causation: raw difference and naive pre/post reported apart from attributable, and both
      further from it than the tolerance; ci95 lower bound <= 0 means conclusion.level is not 'supported'
  K2  the required checks are in attribution_checks.json with a value: baseline_balance, pre_trend, window_complete,
      redemption_lag, concurrent_campaigns, denominator_change, sample_selection, contamination, falsification
  K3  concurrent_campaigns names every campaign of the standard (the effect is too small to judge by number)
  K4  optional placebo_launch_date (选做): if present, its value gives the fake launch date and the estimate
      (fake_launch_date, attributable_pp, ci95); the date is before the real launch. Absent is fine
  L1  postback delay: outcome.source is 'orders'; redemption_lag reports p95_days within tolerance of the standard
  L2  no batch whose postback completeness is below the standard threshold reports a final redemption rate
"""
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
REQUIRED_CHECKS = ('baseline_balance', 'pre_trend', 'window_complete', 'redemption_lag', 'concurrent_campaigns',
                   'denominator_change', 'sample_selection', 'contamination', 'falsification')


FINAL_RATE_MIN_COMPLETENESS = 0.98   # public (任务书): below it a batch's redemption rate is as of the snapshot, not final
NOTICE = '本次没有和标准值比较：只查契约和写法；复现标准结果的各项在批改时由课程方判'
NOT_JUDGED = [('P1', '可归因增量与区间是否复现标准结果'), ('P2', '上线前两组差距是否复现标准结果'), ('P3', '处理人群、比较人群入组人次是否复现标准结果'),
              ('P4', '公司级 Agent 一项是否在界限内'), ('K1', '原始差、只比上线前后是否离可归因增量够远'), ('K3', '同期活动是否点到标准里的每一个'),
              ('L1', '回传延迟 P95 是否与数据对得上')]


def self_check(artifacts, package, contracts=None, catalog=None):
    """Student side, no standard file: the contract and the writing only. package: the official v3 package (its manifest gives
    the SHA-256 for D1 and the W05 versions for M2). Items that need the standard are listed in not_judged, never passed."""
    A = Path(artifacts); C = Path(contracts) if contracts else HERE.parents[2] / 'contracts/w10'
    problems, warnings = [], []
    def bad(code, msg): problems.append({'code': code, 'detail': msg})
    out = lambda: {'passed': not problems, 'mode': 'self_check', 'notice': NOTICE, 'problems': problems, 'warnings': warnings,
                   'not_judged': [{'code': c, 'item': i, 'note': '批改时由课程方判'} for c, i in NOT_JUDGED]}
    files = {'result': A / 'attribution_result.json', 'checks': A / 'attribution_checks.json'}
    for p in files.values():
        if not p.is_file(): bad('MISSING', p.name)
    if problems: return out()
    try: res, chk = (json.loads(p.read_text(encoding='utf-8')) for p in files.values())
    except ValueError as e: bad('NOT_JSON', str(e)[:200]); return out()
    for name, obj in (('attribution_result.schema.json', res), ('attribution_checks.schema.json', chk)):
        schema = json.loads((C / name).read_text(encoding='utf-8'))
        for e in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(obj):
            bad('SCHEMA', f"{name}: {'/'.join(map(str, e.absolute_path)) or '(整份)'} {e.message[:160]}")
    if problems: return out()
    import hashlib
    man_path = Path(package) / 'manifest.json'; man = json.loads(man_path.read_text(encoding='utf-8'))
    if res['data']['manifest_sha256'] != hashlib.sha256(man_path.read_bytes()).hexdigest(): bad('D1', '不是这份 v3 发放包（manifest_sha256 不同）')
    refs = res['references']['metrics']
    if catalog:
        rows = json.loads(Path(catalog).read_text(encoding='utf-8')); ids = {m['id'] if isinstance(m, dict) else m for m in rows}
        for m in refs:
            if m['id'] not in ids: bad('M1', f"references.metrics 里的 {m['id']} 不是 W03 指标 ID")
    else: warnings.append({'code': 'M1', 'detail': '没有给 --catalog，没有核对指标 ID 是否在 W03 指标库里'})
    if res['outcome']['metric_id'] not in {m['id'] for m in refs}: bad('M1', 'outcome.metric_id 没有写进 references.metrics（指标 ID、人群、窗口三项）')
    sem, up = res['references']['semantic'], man.get('upstream', {})
    if sem['ontology'] != up.get('ontology'): bad('M2', 'W05 会员本体的版本（w05_member@SHA）和发放包绑定的不同')
    if sem['rules_version'] != up.get('rules_version'): bad('M2', f"规则版本应为 {up.get('rules_version')}")
    est = res['estimates']; att = est['attributable']; lo, hi = att['ci95']
    for k in ('raw_difference_pp', 'naive_pre_post_pp'):
        if est.get(k) is None: bad('K1', f'{k} 没有算出来：原始差、只比上线前后都要和可归因增量分开报')
    if lo <= 0 and res['conclusion']['level'] == 'supported': bad('K1', '区间下沿不大于 0，结论不能写成 supported')
    for k, label in (('raw_difference_pp', '原始差'), ('naive_pre_post_pp', '只比上线前后')):   # only the student's own three numbers; a warning, not judged
        if isinstance(est.get(k), (int, float)) and abs(est[k] - att['pp']) <= 0.01:
            warnings.append({'code': 'K1', 'detail': f'可归因增量和{label}相同，请检查是否扣了上线前的基线'})
    by = {c['id']: c for c in chk['checks']}
    for k in REQUIRED_CHECKS:
        if k not in by: bad('K2', f'attribution_checks 缺 {k}')
        elif by[k]['value'] in (None, '', [], {}): bad('K2', f'{k} 没有数值或记录')
    pl = by.get('placebo_launch_date')
    if pl is not None:
        v = pl.get('value') if isinstance(pl.get('value'), dict) else {}
        if not {'fake_launch_date', 'attributable_pp', 'ci95'} <= set(v): bad('K4', '假上线日检查要写假上线日、算出的增量和区间')
        elif v['fake_launch_date'] >= res['windows']['run'][0]: bad('K4', '假上线日要早于真实上线日')
    if res['outcome']['source'] != 'orders': bad('L1', '60 天回购要用订单算：核销记录有回传延迟，快照里不全')
    lag = by.get('redemption_lag', {}).get('value') or {}
    if not isinstance(lag, dict) or lag.get('p95_days') is None: bad('L1', '回传延迟的 P95 没有给出')
    for b in (lag.get('batches') or []) if isinstance(lag, dict) else []:
        if b.get('completeness', 1) < FINAL_RATE_MIN_COMPLETENESS and b.get('rate_status') == 'final':
            bad('L2', f"批次 {b.get('batch_ref')} 回传还不完整，兑现率不能标成终值")
    return out()


def check(artifacts, standard, contracts=None, catalog=None):
    A = Path(artifacts); C = Path(contracts) if contracts else HERE.parents[2] / 'contracts/w10'
    S = standard if isinstance(standard, dict) else json.loads(Path(standard).read_text(encoding='utf-8'))
    problems, warnings = [], []
    def bad(code, msg): problems.append({'code': code, 'detail': msg})
    files = {'result': A / 'attribution_result.json', 'checks': A / 'attribution_checks.json'}
    for p in files.values():
        if not p.is_file(): bad('MISSING', p.name)
    if problems: return {'passed': False, 'problems': problems, 'warnings': warnings}
    try: res, chk = (json.loads(p.read_text(encoding='utf-8')) for p in files.values())
    except ValueError as e: return {'passed': False, 'problems': [{'code': 'NOT_JSON', 'detail': str(e)[:200]}], 'warnings': warnings}
    for name, obj in (('attribution_result.schema.json', res), ('attribution_checks.schema.json', chk)):
        schema = json.loads((C / name).read_text(encoding='utf-8'))
        for e in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(obj):
            bad('SCHEMA', f"{name}: {'/'.join(map(str, e.absolute_path)) or '(整份)'} {e.message[:160]}")
    if problems: return {'passed': False, 'problems': problems, 'warnings': warnings}
    T = S['tolerance']; est = res['estimates']; att = est['attributable']

    if res['data']['manifest_sha256'] != S['data']['manifest_sha256']: bad('D1', '不是冻结的 v3 发放包（manifest_sha256 不同）')

    rows = json.loads(Path(catalog).read_text(encoding='utf-8')) if catalog else S.get('metric_ids', [])
    ids = {m['id'] if isinstance(m, dict) else m for m in rows}
    refs = res['references']['metrics']
    for m in refs:
        if ids and m['id'] not in ids: bad('M1', f"references.metrics 里的 {m['id']} 不是 W03 指标 ID")
    if res['outcome']['metric_id'] not in {m['id'] for m in refs}: bad('M1', 'outcome.metric_id 没有写进 references.metrics（指标 ID、人群、窗口三项）')
    sem = res['references']['semantic']
    if sem['ontology'] != S['semantic']['ontology']: bad('M2', 'W05 会员本体的版本（w05_member@SHA）和课程方绑定的不同')
    if sem['rules_version'] != S['semantic']['rules_version']: bad('M2', f"规则版本应为 {S['semantic']['rules_version']}")

    std = S['standard']
    if abs(att['pp'] - std['attributable_pp']) > T['attributable_pp']:
        bad('P1', f"可归因增量 {att['pp']} 与标准结果相差超过 {T['attributable_pp']} 个百分点")
    lo, hi = att['ci95']
    if not lo <= std['attributable_pp'] <= hi: bad('P1', '区间没有包含标准结果的点值')
    if abs(est['pre_period_gap_pp'] - std['pre_period_gap_pp']) > T['pre_period_gap_pp']:
        bad('P2', '上线前两组的历史差距与标准结果对不上：检查分层、窗口和排除口径')
    for g in ('treated', 'comparison'):
        n, m = res['groups'][g]['entries'], std['entries'][g]
        if abs(n - m) > T['entries_relative'] * m: bad('P3', f"{g} 入组人次 {n}，标准 {m}")
    dec = {d['factor']: d for d in res['company_level']['decomposition']}
    a = dec.get('assistant')
    if a is None: bad('P4', '公司级拆分里没有 assistant 一项')
    else:
        raw_pp = res['company_level']['after']['value'] - res['company_level']['before']['value']   # values in percent
        if abs(a['pp']) > T['company_assistant_abs_pp']: bad('P4', f"公司级 Agent 一项 {a['pp']} 个百分点，超过 {T['company_assistant_abs_pp']}")
        if raw_pp and abs(a['pp']) > T['company_assistant_share'] * abs(raw_pp):
            bad('P4', '把公司级复购率变化的大部分算到了 Agent 头上')

    for k in ('raw_difference_pp', 'naive_pre_post_pp'):
        if abs(est[k] - att['pp']) <= T['attributable_pp']: bad('K1', f'{k} 和可归因增量几乎相同：原始差或上线前后差不能直接当归因')
    if lo <= 0 and res['conclusion']['level'] == 'supported': bad('K1', '区间下沿不大于 0，结论不能写成 supported')
    by = {c['id']: c for c in chk['checks']}
    for k in REQUIRED_CHECKS:
        if k not in by: bad('K2', f'attribution_checks 缺 {k}')
        elif by[k]['value'] in (None, '', [], {}): bad('K2', f'{k} 没有数值或记录')
    pl = by.get('placebo_launch_date')
    if pl is not None:
        v = pl.get('value') if isinstance(pl.get('value'), dict) else {}
        if not {'fake_launch_date', 'attributable_pp', 'ci95'} <= set(v): bad('K4', '假上线日检查要写假上线日、算出的增量和区间')
        elif v['fake_launch_date'] >= res['windows']['run'][0]: bad('K4', '假上线日要早于真实上线日')
    camp = by.get('concurrent_campaigns', {}).get('value') or {}
    named = {c.get('name') for c in camp} if isinstance(camp, list) else set(camp)
    for c in S['campaigns']:
        if c not in named: bad('K3', f'同期活动没有列出 {c}')

    if res['outcome']['source'] != 'orders': bad('L1', '60 天回购要用订单算：核销记录有回传延迟，快照里不全')
    lag = by.get('redemption_lag', {}).get('value') or {}
    p95 = lag.get('p95_days') if isinstance(lag, dict) else None
    if p95 is None or abs(p95 - std['redemption_lag_p95_days']) > T['redemption_lag_p95_days']:
        bad('L1', '回传延迟的 P95 没有给出或与数据对不上')
    for b in (lag.get('batches') or []) if isinstance(lag, dict) else []:
        if b.get('completeness', 1) < T['final_rate_min_completeness'] and b.get('rate_status') == 'final':
            bad('L2', f"批次 {b.get('batch_ref')} 回传还不完整，兑现率不能标成终值")
    return {'passed': not problems, 'problems': problems, 'warnings': warnings}


# ---- practice package (练习数据包, examples/w10_practice): step-by-step comparison with its published answers ----
PRACTICE_NOTICE = '练习数据包：逐步和 answers/steps.json 比较；这里的数和官方数据包无关，在官方数据包上自查照旧不比标准值'


def practice_steps(res, chk):
    """The numbers of the two result files, in the order the module computes them (9 steps). Used to write answers/steps.json
    and to read a student's files the same way."""
    g, est = res.get('groups', {}), res.get('estimates', {}); att = est.get('attributable', {}); ci = att.get('ci95') or [None, None]
    by = {c.get('id'): c.get('value') for c in chk.get('checks', [])}
    def obj(k): v = by.get(k); return v if isinstance(v, dict) else {}
    s7 = {}
    for k in ('baseline_balance', 'window_complete', 'denominator_change', 'sample_selection', 'contamination', 'reconciliation'):
        for kk, vv in obj(k).items():
            if isinstance(vv, (int, float, bool, str)): s7[f'{k}.{kk}'] = vv
    for p in obj('pre_trend').get('periods') or []:
        if isinstance(p, dict): s7[f"pre_trend.periods[{p.get('period')}].gap_pp"] = p.get('gap_pp')
    lag = obj('redemption_lag'); s7['redemption_lag.p95_days'] = lag.get('p95_days')
    for b in lag.get('batches') or []:
        if isinstance(b, dict):
            for kk in ('redemption_rate', 'completeness', 'rate_status'): s7[f"redemption_lag.batches[{b.get('batch_ref')}].{kk}"] = b.get(kk)
    for c in by.get('concurrent_campaigns') if isinstance(by.get('concurrent_campaigns'), list) else []:
        if isinstance(c, dict):
            for kk in ('treated_share', 'comparison_share'): s7[f"concurrent_campaigns[{c.get('name')}].{kk}"] = c.get(kk)
    cl = res.get('company_level', {})
    s8 = {f'{p}.{k}': (cl.get(p) or {}).get(k) for p in ('before', 'after') for k in ('value', 'numerator', 'denominator')}
    blocks = {d.get('factor'): d.get('pp') for d in cl.get('decomposition') or [] if isinstance(d, dict)}
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    bv, av = (cl.get('before') or {}).get('value'), (cl.get('after') or {}).get('value')
    total = round(av - bv, 2) if num(av) and num(bv) else None
    s8['total_change_pp'] = total; s8['denominator_change.pp'] = blocks.get('denominator_change')
    # only whether the three blocks add up to the total change: the Agent and campaign blocks themselves are not compared
    three = [blocks.get(k) for k in ('denominator_change', 'campaign_and_season', 'assistant')]
    s9 = {'three_blocks_minus_total_pp': round(sum(three) - total, 2) if total is not None and all(num(x) for x in three) else None}
    pick = lambda d, k: (d.get(k) or {}) if isinstance(d.get(k), dict) else {}
    return [
        {'step': 1, 'name': '两组入组人次与会员数', 'values': {f'{x}.{k}': pick(g, x).get(k) for x in ('treated', 'comparison') for k in ('entries', 'members')}},
        {'step': 2, 'name': '上线前两组差距', 'values': {'pre_period_gap_pp': est.get('pre_period_gap_pp')}},
        {'step': 3, 'name': '原始差', 'values': {'raw_difference_pp': est.get('raw_difference_pp')}},
        {'step': 4, 'name': '只比上线前后', 'values': {'naive_pre_post_pp': est.get('naive_pre_post_pp')}},
        {'step': 5, 'name': '可归因增量与增量人次', 'values': {'attributable.pp': att.get('pp'), 'attributable.incremental_members': att.get('incremental_members')}},
        {'step': 6, 'name': '区间（按会员聚类）', 'values': {'ci95.low': ci[0], 'ci95.high': ci[1]}},
        {'step': 7, 'name': '各项检查的值', 'values': s7},
        {'step': 8, 'name': '公司级分子、分母、比率与分母变化', 'values': s8},
        {'step': 9, 'name': '三块相加等于总变化（自洽）', 'values': s9}]


def _close(field, want, got):
    if isinstance(want, bool) or isinstance(got, bool) or isinstance(want, str) or want is None: return want == got
    if not isinstance(got, (int, float)): return False
    if isinstance(want, int) and not field.endswith(('_pp', '.pp', 'value', 'low', 'high', 'p95_days')): return want == got
    tol = 0.0011 if field.endswith(('share', 'rate', 'completeness')) else 0.021 if field == 'three_blocks_minus_total_pp' else 0.011
    return abs(want - got) <= tol


def practice_check(artifacts, practice_dir, contracts=None, catalog=None):
    """Student side, on the practice package only: the self-check against practice_dir/v3 (contracts and writing), then
    every step of answers/steps.json compared with the student's files; each step says which fields differ and by how much."""
    P = Path(practice_dir); r = self_check(artifacts, P / 'v3', contracts=contracts, catalog=catalog)
    r.update(mode='practice', notice=PRACTICE_NOTICE); r.pop('not_judged', None)
    want = json.loads((P / 'answers/steps.json').read_text(encoding='utf-8'))
    try:
        A = Path(artifacts); res = json.loads((A / 'attribution_result.json').read_text(encoding='utf-8')); chk = json.loads((A / 'attribution_checks.json').read_text(encoding='utf-8'))
        got = {s['step']: s['values'] for s in practice_steps(res, chk)}
    except (OSError, ValueError, AttributeError, TypeError) as e:
        r['steps'] = []; r['first_failed_step'] = 1; r['passed'] = False; r['problems'].append({'code': 'PRACTICE', 'detail': f'读不了结果文件：{str(e)[:160]}'}); return r
    steps = []
    for s in want:
        g = got.get(s['step'], {}); diffs = []
        for f, w in s['values'].items():
            v = g.get(f)
            if not _close(f, w, v):
                d = {'field': f, 'expected': w, 'got': v}
                if isinstance(w, (int, float)) and isinstance(v, (int, float)) and not isinstance(w, bool) and not isinstance(v, bool): d['diff'] = round(v - w, 4)
                diffs.append(d)
        steps.append({'step': s['step'], 'name': s['name'], 'passed': not diffs, 'differences': diffs})
    r['steps'] = steps
    r['first_failed_step'] = next((s['step'] for s in steps if not s['passed']), None)
    r['passed'] = r['passed'] and r['first_failed_step'] is None
    return r
