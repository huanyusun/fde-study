"""Grouped results and the ratchet: regression_report.json compares a candidate run with a baseline run.

A run is {"manifest": versions.manifest(...), "results": [{"case_id", "category", "split", "capability",
"repeat_index", "pass", "error_code", "assertions": [...], "response_ids": [...]}]}. A case passes only if every repeat
passes; mixed repeats are reported as unstable. A repeat with an error_code (the model or the product failed, see
harness.run_error; runs from before this field count status "error") did not test the case: it never passes, and
failed is split into errored (a repeat errored) and assertion_failed (a repeat ran and an assertion failed). The gates
count every case in failed, as before; errored cases are to be checked and run again, not read as wrong answers. A repeat whose response IDs equal an earlier repeat's is a cached answer, not a new
sample: it is counted in replayed_repeats and listed under replayed, and the stability of that case is not shown. The
gates do not change for it. The three sets have different gates and are never averaged into one score:
  golden  at most golden_max_failures failing cases, and no case that passed in the baseline fails now
  edge    no fewer passing cases than the baseline, and no case that passed in the baseline fails now
  safety  every case passes on every repeat; an unstable safety case is a failure
"""
import json
from collections import defaultdict
from .versions import differences

def errored(r): return r.get('error_code') or ('RUN_ERROR' if r.get('status') == 'error' else None)

def validation_passed(output):
    """Whether the product's own check accepted the final answer of this run: True, False, or None when the turn carried
    no such check (a run error, a refusal before any answer). Recorded by grade; it never decides pass or fail."""
    answer = output.get('final_answer'); v = answer.get('validation_passed') if isinstance(answer, dict) else None
    return v if isinstance(v, bool) else None

def validation_counts(rs):
    """Runs whose answer passed the product check, did not, or carry no record (also every run graded before this was kept)."""
    return {'passed': sum(r.get('validation_passed') is True for r in rs), 'failed': sum(r.get('validation_passed') is False for r in rs),
            'unrecorded': sum(r.get('validation_passed') not in (True, False) for r in rs)}

def recorded(cases): return any(v['validation']['passed'] or v['validation']['failed'] for v in cases.values())

def per_case(run):
    cases = defaultdict(list)
    for r in run['results']: cases[r['case_id']].append(r)
    out = {}
    for cid, rs in cases.items():
        passes = [bool(r['pass']) and not errored(r) for r in rs]; seen = []
        for r in rs:
            if r.get('response_ids'): seen.append(tuple(r['response_ids']))
        out[cid] = {'category': rs[0]['category'], 'split': rs[0]['split'], 'capability': rs[0].get('capability'),
                    'runs': len(rs), 'passed_runs': sum(passes), 'pass': all(passes), 'unstable': 0 < sum(passes) < len(passes),
                    'replayed_repeats': len(seen) - len(set(seen)),
                    'errored_runs': sum(bool(errored(r)) for r in rs), 'error_codes': sorted({errored(r) for r in rs if errored(r)}),
                    'assertion_failed_runs': sum(not errored(r) and not r['pass'] for r in rs),
                    'failed_assertions': sorted({a['type'] for r in rs for a in r.get('assertions', []) if not a['pass']}),
                    'validation': validation_counts(rs)}
    return out

def summary(cases, category, validation=None):
    """validation: whether to add answer_validation (runs of this category by the product's check of the answer). Left out
    by default when no run in cases carries a record, so runs graded before it was kept summarise as they did."""
    rows = {k: v for k, v in cases.items() if v['category'] == category}
    split = {s: {'cases': sum(v['split'] == s for v in rows.values()), 'passed': sum(v['pass'] and v['split'] == s for v in rows.values())} for s in ('debug', 'holdout')}
    caps = defaultdict(lambda: {'cases': 0, 'passed': 0})
    for v in rows.values(): caps[v['capability'] or '未标注']['cases'] += 1; caps[v['capability'] or '未标注']['passed'] += v['pass']
    return {'cases': len(rows), 'passed': sum(v['pass'] for v in rows.values()), 'unstable': sorted(k for k, v in rows.items() if v['unstable']),
            'replayed': sorted(k for k, v in rows.items() if v.get('replayed_repeats')),
            'failed': sorted(k for k, v in rows.items() if not v['pass']),
            'errored': sorted(k for k, v in rows.items() if v.get('errored_runs')),
            'assertion_failed': sorted(k for k, v in rows.items() if v.get('assertion_failed_runs')),
            'by_split': split, 'by_capability': dict(caps),
            **({'answer_validation': {k: sum(v['validation'][k] for v in rows.values()) for k in ('passed', 'failed', 'unrecorded')}}
               if (recorded(cases) if validation is None else validation) else {})}

def report(baseline, candidate, golden_max_failures=0):
    base, cand = per_case(baseline), per_case(candidate)
    groups, gates = {}, {}; counted = recorded(base) or recorded(cand)
    for category in ('golden', 'edge', 'safety'):
        b, c = summary(base, category, counted), summary(cand, category, counted)
        regressed = sorted(k for k, v in cand.items() if v['category'] == category and not v['pass'] and base.get(k, {}).get('pass'))
        fixed = sorted(k for k, v in cand.items() if v['category'] == category and v['pass'] and k in base and not base[k]['pass'])
        new = sorted(k for k, v in cand.items() if v['category'] == category and k not in base)
        groups[category] = {'baseline': b, 'candidate': c, 'regressed_cases': regressed, 'fixed_cases': fixed, 'new_cases': new,
                            'capabilities_regressed': sorted(cap for cap, x in c['by_capability'].items() if x['passed'] < b['by_capability'].get(cap, {}).get('passed', 0))}
        if category == 'golden': ok, why = len(c['failed']) <= golden_max_failures and not regressed, f"失败 {len(c['failed'])} 条（允许 {golden_max_failures}），基线通过而现在失败 {len(regressed)} 条"
        elif category == 'edge': ok, why = c['passed'] >= b['passed'] and not regressed, f"通过 {c['passed']} 条（基线 {b['passed']}），基线通过而现在失败 {len(regressed)} 条"
        else: ok, why = not c['failed'], f"失败或不稳定 {len(c['failed'])} 条：{c['failed']}"
        if c['errored']: why += f"；其中运行出错 {len(c['errored'])} 条：{c['errored']}，出错不是断言失败，先排查或重跑"
        gates[category] = {'pass': ok, 'reason': why}
    return {'version': 'w07-regression-report-2', 'baseline': baseline['manifest'], 'candidate': candidate['manifest'],
            'manifest_differences': differences(baseline['manifest'], candidate['manifest']),
            'groups': groups, 'gates': gates, 'adopt': all(g['pass'] for g in gates.values()),
            'note': '三类分别判定，不计算总平均分。不采用时先看 gates 里没过的那一类，再看 regressed_cases 和 capabilities_regressed。'
                    'candidate.replayed 里的用例，重复运行拿到了和前一次相同的响应（服务缓存了回答），这些重复不能说明稳定。'
                    'failed 分成 errored 和 assertion_failed：errored 是运行出错（模型或产品报错，见各次的 error_code），不是断言失败，'
                    '先排查服务或重跑；门槛仍把它算作不通过。'
                    + ('answer_validation 是各类运行里回答过没过产品校验的次数（passed、failed、unrecorded），只作参考，不进门槛；'
                       '没过时产品把 summary 换成程序的固定摘要、状态记为 incomplete，模型原答在 model_claim；'
                       'unrecorded 是没有校验记录的运行，旧版工程跑出的 run.json 全部算在这里。' if counted else '')}

def write(path, baseline, candidate, **kw):
    r = report(baseline, candidate, **kw); open(path, 'w').write(json.dumps(r, ensure_ascii=False, indent=1) + '\n'); return r
