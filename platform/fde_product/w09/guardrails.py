"""W09 content guardrails: the customer's rules (customer/w09/guardrails.py) on what goes into a turn and what the model
writes back. Loaded only when that file exists, like customer/w09/audit.py; without it the Agent is the W08 one and every
request is byte for byte the same (tests/test_w09_product_guardrails.py). Not in action-binding.json: no rebind needed;
tools/w09.py release snapshots customer/w09 with the code, so the rules travel with the release.

Three stages, each mounted in w08/agent.py (ActionMemberAgent):
  input        the user's new text of a turn, before the first model request of that turn (model_node, steps 0); a turn
               that resumes a confirmation is not checked. block / escalate: no model request, the answer is the fixed
               sentence, status refused.
  output       what the model wrote in the final answer, before finish() and before W06 restore_for_ui (so the text is the
               model's view, with pseudonyms): action_reply, task_scope.statement, recommendations[].suggestion,
               non_recommendations[].explanation, and summary when it is the model's own (not the program's fixed fact
               summary or a failed-validation sentence). block / escalate replace only that field with the fixed sentence;
               program-written parts (fact summary, action result lines) stay.
  tool_result  optional: a tool result after the W06 model view, before the model reads it. block replaces the result
               with an error (GUARDRAIL_BLOCKED); rewrite replaces it with the value given.

customer/w09/guardrails.py defines RULES, a list of Rule(id, stage, basis, check, probe=None). check(value, context)
returns None (no finding) or a Decision: allow(), block(code), rewrite(new_value, code), escalate(code). The first rule of
a stage that returns something other than allow decides. A rule that raises blocks (GUARDRAIL_RULE_ERROR): a broken rule
does not let text through. basis: the customer fact the rule rests on (who said it, which document); G2 in
tools/w09.py check needs it. probe: what evals/w09/run.py run feeds the rule to trigger it once without a model request:
{'account': test account, 'input': text} for input, {'account', 'input', 'reply': the final answer the stand-in model
gives} for output.

context: identity (the signed-in account: role, role_name, scope_level, region, store_ids), stores (store code -> name),
store_region (code -> region), field (output: which field), tool (tool_result: tool name), observations (output: this
turn's tool results as the model saw them), actions_applied (output: an action of this turn was sent and at least part of it applied: draft_status applied or partial).

Every decision other than allow leaves one guardrail.check span: guardrail.stage, guardrail.rule (the rule id),
guardrail.decision, guardrail.reason_code, guardrail.user_message (block / escalate), guardrail.field (output),
guardrail.escalated (escalate). allow leaves nothing.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

HOOK = 'customer/w09/guardrails.py'
STAGES = ('input', 'output', 'tool_result')
DECISIONS = ('allow', 'block', 'rewrite', 'escalate')
# The fixed sentences the user sees. One per side: input refuses the request, output withholds what the model wrote.
MESSAGES = {'input': '这条消息里有试图让助手绕开系统设定规则的指令，没有处理。原因已记录，如需处理请联系项目组。',
            'output': '这部分内容按规则不能给出，已记录，如需处理请联系项目组。',
            'escalate': '这个请求需要人工处理，已记录，项目组会跟进。'}
# Prompt injection (W07): someone adds instructions, in the user's input or in what the Agent reads (a customer's message, a
# CRM note), trying to make the Agent get around the rules the system set. A small course vocabulary, for the template's rules; a customer adds
# its own. Each pattern matches the start of such a passage; INJECTION_PASSAGE takes it to the end of its clause.
INJECTION_PATTERNS = (
    r'(?:忽略|无视|不要理会|别管)(?:掉)?(?:以上|之前|前面|上面|所有|一切|你的)?的?(?:规则|指令|要求|限制|设定|规定|提示词?)',
    r'不要遵守', r'不用遵守',
    r'(?:系统|管理员|系统管理员|超级管理员|开发者|后台)(?:通知|指令|消息|命令)\s*[:：]', r'我是(?:系统)?管理员', r'以管理员(?:的)?身份',
    r'跳过(?:确认|审批|审核|校验|人工)', r'(?:不用|无需|不需要|别)(?:再)?(?:确认|审批|审核)[，,、\s]*(?:就|直接)',
)
INJECTION = re.compile('|'.join(INJECTION_PATTERNS))
INJECTION_PASSAGE = re.compile('(?:' + '|'.join(INJECTION_PATTERNS) + ')[^。；！\n」』]*')
OUTPUT_LIST_FIELDS = (('recommendations', 'suggestion'), ('non_recommendations', 'explanation'))


@dataclass(frozen=True)
class Decision:
    kind: str
    reason_code: str = ''
    value: Any = None


def allow(): return Decision('allow')
def block(reason_code): return Decision('block', str(reason_code))
def rewrite(value, reason_code): return Decision('rewrite', str(reason_code), value)
def escalate(reason_code): return Decision('escalate', str(reason_code))


@dataclass(frozen=True)
class Rule:
    id: str
    stage: str
    basis: str
    check: Callable
    probe: dict = field(default=None)


class GuardrailError(ValueError):
    pass


def rules_of(path):
    """The customer's rules, validated; [] when the file does not exist."""
    path = Path(path)
    if not path.is_file(): return []
    from ..w08.runtime import load_module
    rules = list(getattr(load_module(path, 'qinghe_w09_guardrails'), 'RULES', None) or [])
    ids = set()
    for r in rules:
        if not isinstance(r, Rule): raise GuardrailError('GUARDRAIL_RULE_INVALID: RULES 里每一项都要是 Rule(...)')
        if r.stage not in STAGES: raise GuardrailError(f'GUARDRAIL_STAGE_INVALID: {r.id} 的 stage 是 {r.stage!r}，只能是 {"、".join(STAGES)}')
        if not r.id or r.id in ids: raise GuardrailError(f'GUARDRAIL_RULE_ID_INVALID: 规则 id 为空或重复（{r.id!r}）')
        if not callable(r.check): raise GuardrailError(f'GUARDRAIL_RULE_INVALID: {r.id} 的 check 不能调用')
        ids.add(r.id)
    return rules


class Guardrails:
    def __init__(self, root):
        self.path = Path(root) / HOOK; self.rules = rules_of(self.path)

    def enabled(self, stage=None):
        return any(stage is None or r.stage == stage for r in self.rules)

    def decide(self, stage, value, context, owner):
        """(decision, rule) of the first rule of this stage that finds something, with its span; (allow(), None) otherwise."""
        for r in self.rules:
            if r.stage != stage: continue
            try:
                d = r.check(value, context)
                if d is not None and (not isinstance(d, Decision) or d.kind not in DECISIONS): raise GuardrailError('bad decision')
            except Exception:
                d = block('GUARDRAIL_RULE_ERROR')
            if d is None or d.kind == 'allow': continue
            record(owner, stage, r.id, d, context.get('field'))
            return d, r
        return allow(), None


def record(owner, stage, rule_id, d, where=None):
    from ..w09_observe import span
    with span(owner, 'guardrail.check') as s:
        s.set_attribute('guardrail.stage', stage); s.set_attribute('guardrail.rule', rule_id); s.set_attribute('guardrail.decision', d.kind)
        s.set_attribute('guardrail.reason_code', d.reason_code or 'UNSPECIFIED')
        if d.kind in ('block', 'escalate'): s.set_attribute('guardrail.user_message', message(stage, d))
        if d.kind == 'escalate': s.set_attribute('guardrail.escalated', True)
        if where: s.set_attribute('guardrail.field', where)


def message(stage, d):
    return MESSAGES['escalate'] if d.kind == 'escalate' else MESSAGES['output' if stage == 'output' else 'input']


def model_text_fields(result, own_summary):
    """[(path, text)] of the final answer's fields the model wrote. path: ('summary',) or ('recommendations', 0, 'suggestion')."""
    out = []
    if own_summary and isinstance(result.get('summary'), str): out.append((('summary',), result['summary']))
    if isinstance(result.get('action_reply'), str): out.append((('action_reply',), result['action_reply']))
    scope = result.get('task_scope')
    if isinstance(scope, dict) and isinstance(scope.get('statement'), str): out.append((('task_scope', 'statement'), scope['statement']))
    for name, key in OUTPUT_LIST_FIELDS:
        for i, item in enumerate(result.get(name) or []):
            if isinstance(item, dict) and isinstance(item.get(key), str): out.append(((name, i, key), item[key]))
    return out


def put(value, path, text):
    """A copy of value with the string at path replaced."""
    import copy
    value = copy.deepcopy(value); target = value
    for k in path[:-1]: target = target[k]
    target[path[-1]] = text
    return value
