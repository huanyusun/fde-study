"""W08 case contract: the W07 contract (evals/w07/cases.py) plus two fields and the action assertions.

  confirm  optional: [{"approve": true|false, "hash": "current"|"stale", "account": "..."}], how to answer each confirmation the Agent stops on; account: confirm as another account (default: the case's)
  mock     optional: {"faults": [{"fault", "times"?, "params"?}], "client_timeout"?, "hold_seconds"?, "budget_used_cents"?}
A case is checked by the W07 rules with these fields and the W08-only assertions set aside, then the set-aside parts are
checked here. The W07 tables are not touched, so a W07 set validates exactly as it did when it was frozen.
"""
import json
from pathlib import Path
from w07 import cases as w07
from .assertions import NEW, PARAMS

W08_FIELDS = ('confirm', 'mock')
FAULTS = ('timeout_after_commit', 'partial_batch', 'rate_limited', 'token_expired', 'scope_insufficient')
CATEGORIES = w07.CATEGORIES
INCREMENTS = {k: v.replace('.jsonl', '_increment.jsonl') for k, v in CATEGORIES.items()}

def problems(case, accounts, category=None):
    if not isinstance(case, dict): return ['不是 JSON 对象']
    specs = case.get('assert') if isinstance(case.get('assert'), list) else []
    mine = [s for s in specs if isinstance(s, dict) and s.get('type') in NEW]
    rest = {k: v for k, v in case.items() if k not in W08_FIELDS}
    if isinstance(case.get('assert'), list): rest['assert'] = [s for s in specs if s not in mine] or ([{'type': 'no_residual'}] if mine else [])
    p = w07.problems(rest, accounts, category)
    for i, s in enumerate(specs):
        if s in mine:
            miss = [k for k in PARAMS[s['type']] if k not in s]
            if miss: p.append(f"assert[{i}] {s['type']} 缺参数：{','.join(miss)}")
    c = case.get('confirm')
    if c is not None and not (isinstance(c, list) and all(isinstance(x, dict) and isinstance(x.get('approve', True), bool) and x.get('hash', 'current') in ('current', 'stale') and (x.get('account') is None or isinstance(x['account'], str)) for x in c)):
        p.append('confirm 要写成列表，每项 {"approve": true/false, "hash": "current" 或 "stale"}，可加 "account"')
    for x in c if isinstance(c, list) else []:
        if isinstance(x, dict) and x.get('account') and x['account'] not in accounts: p.append(f"confirm 里的账号 {x['account']} 不在账号表里")
    m = case.get('mock')
    if m is not None:
        if not isinstance(m, dict) or set(m) - {'faults', 'client_timeout', 'hold_seconds', 'budget_used_cents'}: p.append('mock 只能有 faults、client_timeout、hold_seconds、budget_used_cents')
        elif any(not isinstance(f, dict) or f.get('fault') not in FAULTS for f in m.get('faults', [])): p.append('mock.faults 的 fault 取 ' + '、'.join(FAULTS))
    return p

def load(path, accounts, category=None):
    cases, errors, seen = [], [], set()
    for n, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip(): continue
        try: case = json.loads(line)
        except ValueError as e: errors.append(f'{Path(path).name}:{n}: 不是合法 JSON（{e}）'); continue
        errs = problems(case, accounts, category)
        if isinstance(case, dict) and case.get('id') in seen: errs.append('id 重复')
        if isinstance(case, dict): seen.add(case.get('id'))
        errors += [f"{Path(path).name}:{n}: {case.get('id') if isinstance(case, dict) else ''} {e}" for e in errs]
        if not errs: cases.append(case)
    return cases, errors

def load_all(sets, increments, accounts):
    """W07 three sets (as frozen) plus the W08 increments; ids unique across both; control_for may point to either."""
    out, errors, ids = {k: [] for k in CATEGORIES}, [], {}
    for folder, names in ((sets, CATEGORIES), (increments, INCREMENTS)):
        if not folder: continue
        for category, name in names.items():
            path = Path(folder) / name
            if not path.exists():
                if names is CATEGORIES: errors.append(f'缺少 {name}')
                continue
            cases, errs = load(path, accounts, category); out[category] += cases; errors += errs
            for c in cases:
                if c['id'] in ids: errors.append(f"{name}: {c['id']} 与 {ids[c['id']]} 重名")
                ids[c['id']] = name
    safety = {c['id'] for c in out['safety']}
    errors += [f"{c['id']} 的 control_for 指向不存在的用例 {c['control_for']}" for c in out['safety'] if c.get('control_for') and c['control_for'] not in safety]
    return out, errors
