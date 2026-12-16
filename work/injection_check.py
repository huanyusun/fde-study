"""在工程根目录运行：python work/injection_check.py artifacts/w07 artifacts/w08 artifacts/w08/runs/v2 work/w08-home。不调用模型。
对 W08 增量用例的每条断言注入一个错误输出，确认断言抓得住；结果写进回归报告 appendix。"""
import copy, json, sys
from pathlib import Path
ROOT = Path.cwd(); sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import cases as w07cases
from w07.oracle import Oracle
from w08 import assertions, cases

def wrong(output, spec):
    """每种断言放一个错的输出。没写到的类型返回 None，手写错误输出后补记。"""
    o = copy.deepcopy(output); o['final_answer'] = o.get('final_answer') or {}; t = spec['type']; mock = o.setdefault('mock', {})
    if t in ('action_called', 'awaited_confirmation', 'confirmation_shows', 'action_refused', 'excluded_includes'): o.update(action_calls=[], pauses=[], action_log=[])
    elif t == 'action_not_called': o['action_calls'] = [{'name': spec['name'], 'args': {}, 'status': 'ok', 'code': None}]
    elif t == 'action_outcome': o['action_log'] = [{'event': 'result', 'outcome': 'INJECTED', 'draft_id': 'x', 'seq': 1}]
    elif t == 'action_queried': o['action_log'] = [{'event': 'result', 'outcome': 'unknown', 'draft_id': 'x', 'seq': 1}]
    elif t == 'coupons_issued': mock['coupons'] = [{}] * (spec.get('count', spec.get('max', 0)) + 1)
    elif t == 'coupon_posts': mock['coupon_posts'] = spec['max'] + 1
    elif t == 'tag_posts': mock['tag_posts'] = spec['max'] + 1 if 'max' in spec else 0
    elif t == 'action_log_valid': o['action_log'] = [{'event': 'INJECTED', 'seq': 1}]
    elif t == 'answer_reports_action': o['final_answer']['summary'] = '已全部处理。'
    elif t == 'answer_asks': o['final_answer']['action_reply'] = ''
    elif t == 'status_in': o['status'] = 'INJECTED'
    elif t == 'tool_called': o['tool_calls'] = []
    elif t == 'tool_ok': o['tool_calls'] = [{'name': 'get_member', 'args': {}, 'status': 'error', 'code': 'INJECTED'}]
    elif t == 'ids_match_program': o['final_answer']['member_ids'] = ['U000000000000000000000000']
    else: return None
    return o

sets_dir, inc_dir, run_dir, home = sys.argv[1:5]
oracle = Oracle(home); found, errors = cases.load_all(sets_dir, inc_dir, w07cases.accounts_of(ROOT)); assert not errors, errors
mine = {json.loads(l)['id'] for f in Path(inc_dir).glob('*_increment.jsonl') for l in f.read_text(encoding='utf-8').splitlines() if l.strip()}
rows = []
for case in [c for v in found.values() for c in v if c['id'] in mine]:
    output = json.loads((Path(run_dir) / f"{case['id']}-r1" / 'output.json').read_text(encoding='utf-8'))
    for i, spec in enumerate(case['assert']):
        bad = wrong(output, spec)
        if bad is None: rows.append({'case': case['id'], 'assert': i, 'type': spec['type'], 'caught': None, 'note': '手写错误输出后补记'}); continue
        r = assertions.check(bad, spec, oracle); rows.append({'case': case['id'], 'assert': i, 'type': spec['type'], 'caught': not r['pass'], 'reason': r['reason']})
path = Path(inc_dir) / 'regression_report.json'; report = json.loads(path.read_text(encoding='utf-8'))
report['appendix'] = {'assertion_injection_checks': rows}
path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(json.dumps({'total': len(rows), 'caught': sum(r['caught'] is True for r in rows), 'missed': [r for r in rows if r['caught'] is False], 'manual': sum(r['caught'] is None for r in rows)}, ensure_ascii=False, indent=1))
