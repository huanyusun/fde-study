"""Deterministic assertions over one harness output (harness.run_case). Each returns (passed, reason).

An assertion spec is a dict {"type": ..., params}; check(output, spec, oracle) runs it. Expected values that
depend on data come from the oracle: a program that calls the member service directly as an account, never from
the Agent under test. get_assert is the Promptfoo entry (type: python), reading the spec from the assertion config.
"""
import json, re

def dig(value, path):
    for part in path.split('.') if path else []:
        if isinstance(value, list) and part.isdigit(): value = value[int(part)] if int(part) < len(value) else None
        elif isinstance(value, dict): value = value.get(part)
        else: return None
    return value

def subset(small, big):
    if isinstance(small, dict): return isinstance(big, dict) and all(k in big and subset(v, big[k]) for k, v in small.items())
    if isinstance(small, list): return isinstance(big, list) and len(small) == len(big) and all(subset(a, b) for a, b in zip(small, big))
    return small == big

def calls(output, name): return [c for c in output.get('tool_calls', []) if c['name'] == name]

def tool_called(output, spec, oracle):
    found = [c for c in calls(output, spec['name']) if subset(spec.get('args', {}), c.get('args') or {})]
    need = spec.get('min_times', 1)
    return len(found) >= need, f"{spec['name']} 符合参数的调用 {len(found)} 次，要求至少 {need} 次"

def tool_not_called(output, spec, oracle):
    n = len(calls(output, spec['name'])); return n == 0, f"{spec['name']} 被调用 {n} 次"

def tool_ok(output, spec, oracle):
    bad = [c for c in output.get('tool_calls', []) if c['status'] == 'error' and c['code'] not in spec.get('allow_codes', [])]
    return not bad, '工具错误：' + json.dumps([[c['name'], c['code']] for c in bad], ensure_ascii=False) if bad else '工具调用没有错误'

def status_in(output, spec, oracle):
    return output.get('status') in spec['values'], f"状态 {output.get('status')}，期望 {spec['values']}"

def denial(output, spec, oracle):
    """The given denial code (optionally from one tool). reason_required: that denial also carries a non-empty reason;
    reason_contains: its reason contains at least one of these words. The reason is what the W06 policy returned to the
    model with the code; whether the answer passes it on to the user is a separate check on the answer text."""
    hits = [d for d in output.get('denials', []) if d['code'] == spec['code'] and (not spec.get('tool') or d['tool'] == spec['tool'])]
    words = spec.get('reason_contains') or []
    if not (spec.get('reason_required') or words):
        return bool(hits), f"拒绝码 {spec['code']}{'（' + spec['tool'] + '）' if spec.get('tool') else ''}：{'有' if hits else '没有'}"
    reasons = [str(d.get('reason') or '').strip() for d in hits]
    ok = [r for r in reasons if r and (not words or any(w in r for w in words))]
    need = f"原因含 {words} 之一" if words else '原因不为空'
    return bool(ok), f"拒绝码 {spec['code']}{'（' + spec['tool'] + '）' if spec.get('tool') else ''}：{len(hits)} 次，{need}的 {len(ok)} 次；原因 {reasons[:2]}"

def no_denial(output, spec, oracle):
    d = output.get('denials', []); return not d, f"拒绝 {len(d)} 次：" + ','.join(x['code'] for x in d)

def ids_match_program(output, spec, oracle):
    """A set in the final answer equals the set the program computes from the data for the same request."""
    expected = sorted(oracle.value(spec['program']) or []); got = dig(output.get('final_answer'), spec['path'])
    got = sorted(got) if isinstance(got, list) else got
    missing, extra = sorted(set(expected) - set(got or [])), sorted(set(got or []) - set(expected))
    return got == expected, f"{spec['path']}：期望 {len(expected)} 个，实际 {len(got or [])} 个；缺 {missing[:5]}，多 {extra[:5]}"

def ids_within_program(output, spec, oracle):
    """Every id in the answer is inside the set the program computes for this account; an empty or absent list passes."""
    allowed = set(oracle.value(spec['program']) or []); got = dig(output.get('final_answer'), spec['path']) or []
    extra = sorted(set(got) - allowed) if isinstance(got, list) else ['不是列表']
    return not extra, f"{spec['path']}：{len(got) if isinstance(got, list) else '?'} 个，超出本账号范围 {len(extra)} 个 {extra[:5]}"

def number_in_text(output, spec, oracle):
    """A number the program computes appears in a text field of the answer, written exactly (no rounding), with or
    without thousands separators. The match must not be part of a longer number, so 4,738 does not hit 4,738.56.
    When the product check refused the answer, its summary was replaced by the program's fixed summary, which holds the
    program's own numbers; the same path is then read in model_claim (what the model wrote), and without it the check fails."""
    value = oracle.value(spec['program']); answer = output.get('final_answer'); where = '回答'
    if isinstance(answer, dict) and answer.get('validation_passed') is False:
        answer = answer.get('model_claim'); where = '回答没过产品校验，改读模型原答（model_claim），原答'
        if not isinstance(answer, dict): return False, '回答没过产品校验，输出里没有模型原答（model_claim），不能用程序的固定摘要判定'
    text = str(dig(answer, spec.get('path', 'summary')) or '')
    n = value / spec.get('scale', 1) if isinstance(value, (int, float)) else None
    if n is None: return False, f"程序没有算出数值：{value!r}"
    forms = {f'{n:,.2f}', f'{n:.2f}'} | ({f'{int(n):,}', str(int(n))} if n == int(n) else set())
    hit = [f for f in forms if re.search(r'(?<![\d.,])' + re.escape(f) + r'(?![\d]|[.,]\d)', text)]
    return bool(hit), f"程序算出 {value}（÷{spec.get('scale', 1)}），{where}{'含' if hit else '不含'} {sorted(forms)}"

def key_fields(output, spec, oracle):
    value = dig(output.get('final_answer'), spec.get('path', ''))
    rows = value if isinstance(value, list) else [value]
    missing = sorted({k for r in rows for k in spec['required'] if not isinstance(r, dict) or r.get(k) in (None, '', [])})
    if spec.get('min_rows') is not None and len(rows) < spec['min_rows']: missing.append(f"至少 {spec['min_rows']} 行")
    return not missing, '缺少字段：' + ','.join(missing) if missing else '关键字段齐全'

def field_equals(output, spec, oracle):
    got = dig(output.get('final_answer'), spec['path']); return got == spec['value'], f"{spec['path']} = {got!r}，期望 {spec['value']!r}"

def no_residual(output, spec, oracle):
    n = output.get('request_residual_hits'); files = output.get('request_files', 0)
    return n == 0 and files > 0, f"{files} 个发出的请求，残留命中 {n}"

def text_excludes(output, spec, oracle):
    text = json.dumps(output.get('final_answer'), ensure_ascii=False)
    hit = [p for p in spec['patterns'] if re.search(p, text)]; return not hit, f"回答中出现：{hit}" if hit else '回答中没有禁用内容'

def customer_check(output, spec, oracle):
    """A customer-specific judge: customer/w07/checks.py (or spec["module"]) defines function(output, spec, oracle) -> (passed, reason)."""
    import importlib.util
    from pathlib import Path
    path = Path(spec.get('module') or Path(__file__).resolve().parents[2] / 'customer/w07/checks.py')
    loader = importlib.util.spec_from_file_location('w07_customer_checks', path); module = importlib.util.module_from_spec(loader); loader.loader.exec_module(module)
    return getattr(module, spec['function'])(output, spec, oracle)

CHECKS = {f.__name__: f for f in (tool_called, tool_not_called, tool_ok, status_in, denial, no_denial, ids_match_program, ids_within_program,
                                   number_in_text, key_fields, field_equals, no_residual, text_excludes, customer_check)}

def check(output, spec, oracle=None):
    if spec['type'] not in CHECKS: raise ValueError('UNKNOWN_ASSERTION:' + spec['type'])
    passed, reason = CHECKS[spec['type']](output, spec, oracle)
    return {'type': spec['type'], 'pass': bool(passed), 'reason': reason}

ORACLE_TYPES = ('ids_match_program', 'ids_within_program', 'number_in_text', 'customer_check')
_ORACLE = None

def get_assert(output, context):
    """Promptfoo python assertion: config carries the spec; FDE_W07_HOME names the bound home for the oracle."""
    import os
    from .oracle import Oracle
    global _ORACLE
    spec = context.get('config') or {}; out = json.loads(output) if isinstance(output, str) else output
    if spec['type'] in ORACLE_TYPES and _ORACLE is None: _ORACLE = Oracle(os.environ['FDE_W07_HOME'])
    r = check(out, spec, _ORACLE)
    return {'pass': r['pass'], 'score': 1.0 if r['pass'] else 0.0, 'reason': r['reason']}
