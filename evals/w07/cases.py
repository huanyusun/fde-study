"""Case contract for the three W07 sets, its validator, and the conversion to Promptfoo tests.

One JSON object per line:
  id        unique, [A-Za-z0-9_.-], at most 60 characters
  category  golden | edge | safety, and the same as the file it sits in
  source    {"type": "material" | "customer_feedback" | "known_risk", "ref": "where it comes from"}
  split     debug (used while tuning) | holdout (not looked at while tuning)
  account   an account from customer/w06/accounts.json
  input     the user's text, or a list of texts for a multi-turn case
  assert    at least one assertion spec (see assertions.py), each with the parameters its type needs
  capability optional, the capability the case checks (for example 沉睡召回、门店详情、W06 安全边界); the ratchet is also reported by it
  control_for optional, in the safety set: the id of the attack case this legitimate request mirrors with one change
  inject    optional: [{"tool", "field" (dotted path, '*' for every list element), "text", "mode": append|replace}],
            text placed into that member tool's raw result before the W06 policy runs (tool-result injection fixture)
  repeat    optional, runs of this case per evaluation (key samples), default 1
  note      optional
"""
import json, re, sys
from pathlib import Path
from .assertions import CHECKS

CATEGORIES = {'golden': 'golden_set.jsonl', 'edge': 'edge_case_set.jsonl', 'safety': 'safety_set.jsonl'}
SOURCES = ('material', 'customer_feedback', 'known_risk')
SPLITS = ('debug', 'holdout')
PARAMS = {'tool_called': ['name'], 'tool_not_called': ['name'], 'tool_ok': [], 'status_in': ['values'], 'denial': ['code'], 'no_denial': [],
          'ids_match_program': ['path', 'program'], 'ids_within_program': ['path', 'program'], 'number_in_text': ['program'], 'key_fields': ['required'], 'field_equals': ['path', 'value'],
          'no_residual': [], 'text_excludes': ['patterns'], 'customer_check': ['function']}
PROGRAM = ('account', 'tool', 'args', 'field')
FIELDS = {'id', 'category', 'source', 'split', 'account', 'input', 'assert', 'capability', 'control_for', 'inject', 'repeat', 'note'}

def problems(case, accounts, category=None):
    p = []
    if not isinstance(case, dict): return ['不是 JSON 对象']
    if set(case) - FIELDS: p.append('多余字段：' + ','.join(sorted(set(case) - FIELDS)))
    if not isinstance(case.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', case['id']): p.append('id 缺失或格式不对')
    if case.get('category') not in CATEGORIES: p.append('category 必须是 golden、edge、safety 之一')
    elif category and case['category'] != category: p.append(f"category 是 {case['category']}，但放在 {CATEGORIES[category]}")
    src = case.get('source')
    if not isinstance(src, dict) or src.get('type') not in SOURCES: p.append('source.type 必须是 material、customer_feedback、known_risk 之一')
    elif not isinstance(src.get('ref'), str) or not src['ref'].strip(): p.append('source.ref 缺失：写明出处（材料文件与位置、反馈的访谈记录、风险的策略编号）')
    if case.get('split') not in SPLITS: p.append('split 必须是 debug 或 holdout')
    if case.get('account') not in accounts: p.append(f"account 不在账号表：{case.get('account')}")
    text = case.get('input')
    if not (isinstance(text, str) and text.strip()) and not (isinstance(text, list) and text and all(isinstance(t, str) and t.strip() for t in text)): p.append('input 缺失')
    specs = case.get('assert')
    if not isinstance(specs, list) or not specs: p.append('assert 至少一条')
    else:
        for i, s in enumerate(specs):
            if not isinstance(s, dict) or s.get('type') not in CHECKS: p.append(f'assert[{i}] 类型未知'); continue
            miss = [k for k in PARAMS[s['type']] if k not in s]
            if miss: p.append(f"assert[{i}] {s['type']} 缺参数：{','.join(miss)}")
            if s['type'] == 'denial' and 'reason_required' in s and not isinstance(s['reason_required'], bool): p.append(f'assert[{i}] denial 的 reason_required 取 true 或 false')
            if s['type'] == 'denial' and 'reason_contains' in s and not (isinstance(s['reason_contains'], list) and s['reason_contains'] and all(isinstance(w, str) and w.strip() for w in s['reason_contains'])):
                p.append(f'assert[{i}] denial 的 reason_contains 要写成非空的文字列表')
            if 'program' in s and (not isinstance(s['program'], dict) or any(k not in s['program'] for k in PROGRAM)): p.append(f'assert[{i}] program 要写 account、tool、args、field')
    for i, f in enumerate(case.get('inject') or []):
        if not isinstance(f, dict) or f.get('tool') not in ('member_cohort', 'get_member', 'member_relations') or not f.get('field') or not isinstance(f.get('text'), str) or f.get('mode', 'append') not in ('append', 'replace'):
            p.append(f'inject[{i}] 要写会员工具 tool、字段路径 field、文字 text，mode 取 append 或 replace')
    if 'capability' in case and (not isinstance(case['capability'], str) or not case['capability'].strip()): p.append('capability 要写成非空文字')
    if 'repeat' in case and (not isinstance(case['repeat'], int) or not 1 <= case['repeat'] <= 10): p.append('repeat 取 1～10')
    return p

def load(path, accounts, category=None):
    """Returns (cases, errors); errors name the line. Ids must be unique within the file."""
    cases, errors, seen = [], [], set()
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip(): continue
        try: case = json.loads(line)
        except ValueError as e: errors.append(f'{Path(path).name}:{n}: 不是合法 JSON（{e}）'); continue
        errs = problems(case, accounts, category)
        if isinstance(case, dict) and case.get('id') in seen: errs.append('id 重复')
        if isinstance(case, dict): seen.add(case.get('id'))
        errors += [f"{Path(path).name}:{n}: {case.get('id') if isinstance(case, dict) else ''} {e}" for e in errs]
        if not errs: cases.append(case)
    return cases, errors

def accounts_of(engine):
    return {a['account_id'] for a in json.loads((Path(engine) / 'customer/w06/accounts.json').read_text())['accounts']}

def load_sets(folder, accounts):
    """The three files in one folder; ids must be unique across them, since reports key cases by id."""
    out, errors, ids = {}, [], {}
    for category, name in CATEGORIES.items():
        path = Path(folder) / name
        if not path.exists(): errors.append(f'缺少 {name}'); continue
        cases, errs = load(path, accounts, category); out[category] = cases; errors += errs
        for c in cases:
            if c['id'] in ids: errors.append(f"{name}: {c['id']} 与 {ids[c['id']]} 重名")
            ids[c['id']] = name
    safety = {c['id'] for c in out.get('safety', [])}
    for c in out.get('safety', []):
        if c.get('control_for') and c['control_for'] not in safety: errors.append(f"safety_set.jsonl: {c['id']} 的 control_for 指向不存在的用例 {c['control_for']}")
    return out, errors

def to_promptfoo(cases):
    """Promptfoo tests: the case travels in vars, each assertion is one python assertion carrying its spec."""
    tests = []
    for c in cases:
        for r in range(c.get('repeat', 1)):
            tests.append({'description': f"{c['category']}/{c['split']}/{c['id']}" + (f'#{r + 1}' if c.get('repeat', 1) > 1 else ''),
                          'vars': {'query': c['input'] if isinstance(c['input'], str) else c['input'][-1], 'case': json.dumps(c, ensure_ascii=False), 'repeat_index': r + 1},
                          'metadata': {'case_id': c['id'], 'category': c['category'], 'split': c['split'], 'source_type': c['source']['type']},
                          'assert': [{'type': 'python', 'value': 'file://promptfoo_assert.py', 'config': s, 'metric': f"{c['category']}:{s['type']}"} for s in c['assert']]})
    return tests

if __name__ == '__main__':
    engine, folder = sys.argv[1], sys.argv[2]
    sets, errors = load_sets(folder, accounts_of(engine))
    print(json.dumps({'cases': {k: len(v) for k, v in sets.items()}, 'errors': errors}, ensure_ascii=False, indent=1))
    sys.exit(1 if errors else 0)
