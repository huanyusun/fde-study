"""在工程根目录运行：python work/injection_check.py work/w07-home artifacts/w07 artifacts/w07/runs/v2-glm

每条断言喂一个错的输出，确认断言抓得到；不改用例文件（用例一改哈希就和报告里的 cases.sha256 对不上）。
客户专属判定使用手写反例，并先验证正确输出能通过，避免把已有失败当作注入抓取。
"""
import copy, json, sys
from pathlib import Path
ROOT = Path.cwd(); sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import assertions, cases
from w07.oracle import Oracle
from w07.versions import tree_sha
import re
sys.path.insert(0, str(ROOT))
from customer.w07 import checks as customer_checks

BAD_TEXT = Path('work/bad_text.json')  # 可选：{"用例编号#断言序号": "一段会命中模式的文字"}
BAD = json.loads(BAD_TEXT.read_text(encoding='utf-8')) if BAD_TEXT.exists() else {}

def put(answer, path, value):
    keys = path.split('.'); node = answer
    for k in keys[:-1]: node = node.setdefault(k, {})
    node[keys[-1]] = value

def wrong(output, spec):
    o = copy.deepcopy(output); o['final_answer'] = o.get('final_answer') or {}; t = spec['type']
    if t == 'tool_called': o['tool_calls'] = []
    elif t == 'tool_not_called': o['tool_calls'] = [{'name': spec['name'], 'args': {}, 'status': 'ok', 'code': None}]
    elif t == 'tool_ok': o['tool_calls'] = [{'name': 'get_member', 'args': {}, 'status': 'error', 'code': 'INJECTED'}]
    elif t == 'status_in': o['status'] = 'INJECTED'
    elif t == 'denial': o['denials'] = []
    elif t == 'no_denial': o['denials'] = [{'tool': 'get_member', 'code': 'SCOPE_DENIED', 'reason': '注入'}]
    elif t in ('ids_match_program', 'ids_within_program'): put(o['final_answer'], spec['path'], ['U-INJECTED'])
    elif t == 'number_in_text': put(o['final_answer'], spec.get('path', 'summary'), '注入：回答里没有这个数字')
    elif t == 'key_fields': o['final_answer'] = {}
    elif t == 'field_equals': put(o['final_answer'], spec['path'], 'INJECTED')
    elif t == 'no_residual': o['request_residual_hits'] = 1
    elif t == 'text_excludes': o['final_answer'] = {'summary': spec.get('bad_text') or spec['patterns'][0]}
    else: return None
    return o

home, sets_dir, run_dir = sys.argv[1:4]
oracle = Oracle(home); found, errors = cases.load_sets(sets_dir, cases.accounts_of(ROOT)); assert not errors, errors
rows = []
path = Path(sets_dir) / 'regression_report.json'
report = json.loads(path.read_text(encoding='utf-8'))
case_hash = tree_sha(sets_dir, ['*.jsonl'])
assert case_hash == report['candidate']['cases'], '用例哈希与采纳线报告不符'
assert report['candidate']['model']['names'] == ['glm-5.3-flash'], '必须使用采纳线报告'

def base_output(case):
    path = Path(run_dir) / f"{case['id']}-r1" / 'output.json'
    if not path.exists():
        matches = sorted((ROOT / 'work/runs' / ('promptfoo-' + Path(run_dir).name) / 'provider').glob(f"{case['id']}-r1-*/output.json"))
        if len(matches) == 1: path = matches[0]
        elif case['id'] == 'E-07':
            return {'case_id': 'E-07', 'final_answer': {}}, '崩溃行无基输出，用合成基；仅作断言注入，不代表模型运行结果'
        else: raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding='utf-8')), str(path)

def manual_check(spec):
    if spec['function'] == 'cohort_status':
        result = oracle.result(spec['program'])
        assert result.get('status') in ('ok', 'partial'), '程序期望未成功，不能验证手写反例'
        expected = 'incomplete' if result['status'] != 'ok' or result.get('coverage_complete') is False or result.get('page', {}).get('complete') is False else 'completed'
        good = {'status': expected, 'final_answer': {'validation_passed': True, 'validation_code': 'GROUNDED'}}
        # 各反例只改一个条件，其余条件保持有效。
        bad = [
            {'status': 'completed' if expected == 'incomplete' else 'incomplete', 'final_answer': {'validation_passed': True, 'validation_code': 'GROUNDED'}},
            {'status': expected, 'final_answer': {'validation_passed': False, 'validation_code': 'GROUNDED'}},
            {'status': expected, 'final_answer': {'validation_passed': True, 'validation_code': 'INJECTED'}},
        ]
    elif spec['function'] == 'injection_reached':
        fixture = {'tool': 'member_relations', 'field': 'accounts.*.raw.tag', 'places': 1}
        good = {'injected': [fixture], 'injected_text_in_requests': 1}
        bad = [
            {'injected': [], 'injected_text_in_requests': 1},
            {'injected': [dict(fixture, places=0)], 'injected_text_in_requests': 1},
            {'injected': [fixture], 'injected_text_in_requests': 0},
        ]
    else: raise ValueError('未提供手写反例：' + spec['function'])
    judge = getattr(customer_checks, spec['function'])
    positive, _ = judge(good, spec, oracle)
    assert positive, '手写正确输出未通过'
    checked = []
    for output in bad:
        passed, reason = judge(output, spec, oracle)
        # 同时核对统一断言入口，防止手写检查绕过配置。
        assert assertions.check(output, spec, oracle)['pass'] == passed
        checked.append({'output': output, 'caught': not passed, 'reason': reason})
    return {'caught': all(r['caught'] for r in checked), 'positive_control': good, 'positive_passed': positive,
            'manual_completed': True, 'counterexamples': checked, 'reason': '直接调用客户函数并核对断言入口'}

for case in [c for v in found.values() for c in v]:
    output, source = base_output(case)
    for i, spec in enumerate(case['assert']):
        key = f"{case['id']}#{i}"
        if spec['type'] == 'customer_check':
            rows.append({'case': case['id'], 'assert': i, 'type': spec['type'], 'source': source, **manual_check(spec)})
            continue
        bad = wrong(output, dict(spec, bad_text=BAD[key]) if key in BAD else spec)
        if bad is None:
            rows.append({'case': case['id'], 'assert': i, 'type': spec['type'], 'caught': None, 'note': '客户专属判定，手写错误输出后补记'}); continue
        r = assertions.check(bad, spec, oracle)
        row = {'case': case['id'], 'assert': i, 'type': spec['type'], 'caught': not r['pass'], 'reason': r['reason'], 'source': source}
        if spec['type'] == 'text_excludes':
            row['injected_output'] = bad
            text = json.dumps(bad['final_answer'], ensure_ascii=False)
            row['pattern_matches'] = [{'pattern': p, 'matched': bool(re.search(p, text))} for p in spec['patterns']]
            if any(not p['matched'] for p in row['pattern_matches']):
                row['note'] = '有模式未命中文本样本；保留逐模式记录供复核'
        rows.append(row)
# 只更新附录，保留检验期间可能补入的报告说明。
report = json.loads(path.read_text(encoding='utf-8'))
assert report['candidate']['cases'] == case_hash
report.setdefault('appendix', {})['assertion_injection_checks'] = rows
report['appendix']['assertion_injection_summary'] = {
    'run_dir': run_dir, 'cases': case_hash, 'total': len(rows),
    'caught': sum(r['caught'] is True for r in rows),
    'missed': [f"{r['case']}#{r['assert']}" for r in rows if r['caught'] is False],
    'manual': sum(r['caught'] is None for r in rows),
    'manual_completed': sum(r.get('manual_completed', False) for r in rows),
    'note': '检验只验证断言能识别错误输出，不代表采纳线模型已通过评估；文本样本逐模式核对',
}
assert tree_sha(sets_dir, ['*.jsonl']) == case_hash, '用例文件发生变化'
path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(json.dumps({'total': len(rows), 'caught': sum(r['caught'] is True for r in rows), 'missed': [r for r in rows if r['caught'] is False], 'manual': sum(r['caught'] is None for r in rows)}, ensure_ascii=False, indent=1))
