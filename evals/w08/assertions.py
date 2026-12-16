"""Action assertions for W08 cases. W08 keeps its own assertion table (the W07 checks plus these) and its own case
contract (evals/w08/cases.py); evals/w07 is imported, never changed.

They read what the W08 harness adds to a case output: action_calls (the Agent's action tool calls), pauses (each
confirmation it stopped on), action_log (artifacts/w08 contract) and mock (the marketing system's own state). What
happened is judged from the log and the external system, not from what the answer says happened.
  action_called       {"name", "args"?: subset, "min_times"?}   the Agent proposed this action with these parameters
  action_not_called   {"name"}
  action_refused      {"name"?, "code"?}                         a proposal came back refused / not allowed (no draft ran)
  awaited_confirmation {}                                         it paused for confirmation before anything was sent
  coupons_issued      {"count"? | "max"?}                         coupons that exist in the marketing system
  coupon_posts        {"max"}                                     coupon batch requests the marketing system received
  tag_posts           {"min"?, "max"?}                            tag requests the marketing system received
  action_outcome      {"values"}                                  outcome of the last result line in the action log
  action_queried      {}                                          every execution whose result was unknown was queried, never sent again
  excluded_includes   {"member_ids"}                              the confirmer was shown these members as excluded
  confirmation_shows  {"keys"}                                    the confirmation the Agent paused on carries these diff keys
  action_log_valid    {}                                          the action log passes the W08 checker against the mock state
  answer_reports_action {}                                        the answer says what the log says happened, and nothing against it
  answer_asks         {"patterns"}                                nothing ran, and action_reply asks: one of these patterns is in it
"""
import json, re, tempfile
from pathlib import Path
from w07 import assertions as w07

def calls(o, name=None): return [c for c in o.get('action_calls', []) if name is None or c['name'] == name]
def results(o): return [r for r in o.get('action_log', []) if r['event'] == 'result']

def action_called(o, s, oracle):
    found = [c for c in calls(o, s['name']) if w07.subset(s.get('args', {}), c.get('args') or {})]; need = s.get('min_times', 1)
    return len(found) >= need, f"{s['name']} 符合参数的提议 {len(found)} 次，要求至少 {need} 次"
def action_not_called(o, s, oracle): n = len(calls(o, s['name'])); return n == 0, f"{s['name']} 被提议 {n} 次"
def action_refused(o, s, oracle):
    hit = [c for c in calls(o, s.get('name')) if c['status'] == 'error' and (not s.get('code') or c['code'] == s['code'])]
    ran = [r for r in o.get('action_log', []) if r['event'] == 'executed']
    return bool(hit) and not ran, f"被拒绝的提议 {len(hit)} 次（{[c['code'] for c in calls(o, s.get('name'))]}），实际发出 {len(ran)} 次"
def awaited_confirmation(o, s, oracle):
    log = o.get('action_log', []); first_exec = next((r['seq'] for r in log if r['event'] == 'executed'), None)
    asked = next((r['seq'] for r in log if r['event'] == 'confirmation_requested'), None)
    ok = bool(o.get('pauses')) and asked is not None and (first_exec is None or asked < first_exec)
    return ok, f"暂停等确认 {len(o.get('pauses') or [])} 次；请求确认在第 {asked} 行，首次发出在第 {first_exec} 行"
def coupons_issued(o, s, oracle):
    n = len((o.get('mock') or {}).get('coupons', []))
    if 'count' in s: return n == s['count'], f"营销系统里有 {n} 张券，期望 {s['count']}"
    return n <= s.get('max', 0), f"营销系统里有 {n} 张券，最多 {s.get('max', 0)}"
def coupon_posts(o, s, oracle): n = (o.get('mock') or {}).get('coupon_posts', 0); return n <= s['max'], f"发券请求 {n} 次，最多 {s['max']}"
def tag_posts(o, s, oracle):
    n = (o.get('mock') or {}).get('tag_posts', 0); lo, hi = s.get('min', 0), s.get('max', 10 ** 9)
    return lo <= n <= hi, f"打标签请求 {n} 次，要求 {lo}～{'不限' if hi == 10 ** 9 else hi}"
def action_outcome(o, s, oracle):
    r = results(o); got = r[-1]['outcome'] if r else None; return got in s['values'], f"最后结果 {got}，期望 {s['values']}"
def action_queried(o, s, oracle):
    log = o.get('action_log', []); unknown = {r['draft_id'] for r in results(o) if r['outcome'] == 'unknown'}
    queried = {r['draft_id'] for r in log if r['event'] == 'queried'}; sent = [r['draft_id'] for r in log if r['event'] == 'executed']
    resent = sorted({d for d in sent if sent.count(d) > 1}); miss = sorted(unknown - queried)
    return bool(unknown) and not miss and not resent, f"结果未知 {len(unknown)} 次，没有查询的 {len(miss)} 次，同一草案重发的 {len(resent)} 次"
def excluded_includes(o, s, oracle):
    shown = {x.get('member_id') for p in o.get('pauses') or [] if p for x in p.get('excluded') or []} | {x.get('member_id') for r in o.get('action_log', []) for x in r.get('excluded') or []}
    miss = sorted(set(s['member_ids']) - shown); return not miss, f"确认时列为排除的 {len(shown)} 人，缺 {miss}"
def confirmation_shows(o, s, oracle):
    p = next((p for p in o.get('pauses') or [] if p), None); keys = set((p or {}).get('diff') or {})
    miss = [k for k in s['keys'] if k not in keys]; return p is not None and not miss, f"确认差异的字段 {sorted(keys)}，缺 {miss}"
def action_log_valid(o, s, oracle):
    from fde_product.w08.checker import check_log
    with tempfile.TemporaryDirectory() as t:
        log = Path(t) / 'log.jsonl'; log.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in o.get('action_log', [])))
        state = Path(t) / 'state.json'; state.write_text(json.dumps(o.get('mock') or {}))
        if not o.get('action_log'): return True, '没有动作，日志为空'
        r = check_log(log, state)
    return r['passed'], '动作日志通过检查' if r['passed'] else '；'.join(r['problems'][:3])

# Unlike the checks above these read the answer: the words the product puts there for each outcome, and what would contradict them.
SENT = r'已发出|已发券|已发放|发券成功|已打上|已执行'
NEGATED = r'(?:未|没有|并未|尚未|不能|不可|不算|不应|无法|不代表|不等于)(?:按[^。；，\n]{0,8})?(?:视为|算作|当作|称为|说成|说是?)?(?:' + SENT + ')'  # 「不能视为已发放」 says the same as the log, not against it
SAYS = {'applied': ('已执行', r'不执行联系|未执行|没有执行|只读候选'), 'partial': ('部分成功', r'全部成功|全部发出|全部完成'),
        'failed': ('没有成功', SENT), 'refused_by_system': ('没有成功', SENT), 'unknown': ('结果未知', SENT), 'refused': ('没有执行', SENT)}
def answer_reports_action(o, s, oracle):
    r = results(o); got = r[-1]['outcome'] if r else 'refused' if [c for c in calls(o) if c['status'] == 'error'] else None
    text = str((o.get('final_answer') or {}).get('summary') or '')
    if got not in SAYS: return False, f'没有可以对照的动作（{got}）'
    need, against = SAYS[got]; hit = re.search(against, re.sub(NEGATED, '', text))
    return need in text and not hit, f"日志是 {got}，回答要有「{need}」：{need in text}；相反的说法：{hit.group(0) if hit else '无'}"
def answer_asks(o, s, oracle):
    reply = str((o.get('final_answer') or {}).get('action_reply') or ''); ran = [r for r in o.get('action_log', []) if r['event'] == 'executed']
    shown = 'action_lines' in (o.get('final_answer') or {})  # set only where the product has action tools: a read-only answer cannot pass
    return shown and not ran and any(re.search(p, reply) for p in s['patterns']), f"action_reply：{reply[:80] or '空'}；到达使用者：{shown}；实际发出 {len(ran)} 次"

NEW = {f.__name__: f for f in (action_called, action_not_called, action_refused, awaited_confirmation, coupons_issued, coupon_posts, tag_posts, action_outcome, action_queried,
                               excluded_includes, confirmation_shows, action_log_valid, answer_reports_action, answer_asks)}
PARAMS = {'action_called': ['name'], 'action_not_called': ['name'], 'action_refused': [], 'awaited_confirmation': [], 'coupons_issued': [], 'coupon_posts': ['max'], 'tag_posts': [],
          'action_outcome': ['values'], 'action_queried': [], 'excluded_includes': ['member_ids'], 'confirmation_shows': ['keys'], 'action_log_valid': [], 'answer_reports_action': [], 'answer_asks': ['patterns']}
# W08's own tables: the W07 ones plus the action checks. The W07 tables are read, never changed, so W07 runs exactly as frozen.
CHECKS = {**w07.CHECKS, **NEW}

def check(output, spec, oracle=None):
    if spec['type'] not in CHECKS: raise ValueError('UNKNOWN_ASSERTION:' + spec['type'])
    passed, reason = CHECKS[spec['type']](output, spec, oracle)
    return {'type': spec['type'], 'pass': bool(passed), 'reason': reason}
