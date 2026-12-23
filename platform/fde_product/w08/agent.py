"""W08 Agent: the W06 SecureMemberAgent plus the customer's action tools, on the same graph.

The graph is the product's own (model -> tools -> approval -> execute -> model, agent.py). W08 fills three of its nodes
for actions without changing the edges: tool_node turns an action tool call into a draft through the ActionRuntime,
approval_node pauses for the confirmation the draft's tier asks for (LangGraph interrupt), execute_node sends it once.
Member tools and metrics are unchanged; action tool results pass the W06 view like any other. With action tools the final
answer gains what the read-only contract cannot say: action_reply, the model's own words (the question it asks, the reason
for a refusal), and at the top of summary a line per action generated from the action results, so what the answer says
happened cannot differ from what did. Only a turn with an action proposal or result shows action_reply; so does a clarification
with no program fact summary, whose summary is the model's own words anyway. Any other turn keeps the W06 answer, the
program's fixed fact summary and nothing the model wrote beside it. Without action tools the answer is the W06 one.
Bound by home/action-binding.json (tools/w08.py bind); without it the Agent is exactly the W06 one.
W09 content guardrails (fde_product.w09.guardrails) are mounted here too: the input check before the first model request of a
turn (model_node), the output check on what the model wrote before finish() and W06 restore_for_ui, and the optional
tool_result check after the W06 model view (tool_view, tool_node). Only with customer/w09/guardrails.py; without it nothing
here changes and no request differs.
"""
import copy, json, re
from pathlib import Path
from langgraph.types import interrupt
from ..actions import ActionError as ProductActionError
from ..w05.presentation import fact_summary
from ..w06.agent import SecureMemberAgent
from ..w06.identity import IdentityError
from ..w09_observe import span as observe_span
from ..w09.guardrails import Guardrails, message as guard_message, model_text_fields, put as guard_put
from .runtime import ActionRuntime, ActionError

BINDING = 'action-binding.json'
REJECT_REASON_MAX = 200
MEMBER_ID = re.compile(r'\bU[0-9a-f]{24}\b')
OUTCOMES = {'applied': '已执行', 'partial': '部分成功，没有成功的部分不会自动补', 'failed': '没有成功', 'unknown': '结果未知，没有重发，要人工核对'}
COUNTS = (('requested', '请求'), ('issued', '成功'), ('applied', '成功'), ('failed', '失败'))
# The read-only closing lines of the W05 presentation. True of a turn that only read; false once an action has run.
READ_ONLY = (('做只读候选分析', '做候选圈选'), ('actual_contact_authorized=false，不执行联系。', '本段是圈选时的事实，实际执行以开头的动作结果为准。'),
             ('本轮未获实际联系授权，只有数据支持的当前补证事项列为待办；', '只有数据支持的当前补证事项列为待办；'))

def read_binding(home):
    from ..w06.runtime import sha
    path = Path(home) / BINDING; b = json.loads(path.read_text())
    for rel, h in b['files'].items():
        p = (path.parent / rel).resolve()
        if not p.is_file() or sha(p) != h: raise ValueError('W08_ACTION_FILES_CHANGED_REBIND_REQUIRED:' + rel)
    return b

class ActionMemberAgent(SecureMemberAgent):
    confirming = None  # the signed-in account of the confirmation being resumed
    reject_reason = None  # the confirmer's own reason: for the action log only, never in the graph or to the model

    def __init__(self, home, model, *args, **kwargs):
        super().__init__(home, model, *args, **kwargs)
        b = read_binding(self.home); root = (self.home / b['engine_root']).resolve()
        definitions = {**json.loads((root / b['definitions']).read_text(encoding='utf-8')), 'ontology_version': b['ontology_version']}
        policy_ref = self.member_service.policy.stamp()['ref']
        if definitions.get('security_policy') and definitions['security_policy'] != policy_ref: raise ValueError('W08_SECURITY_POLICY_MISMATCH')
        self.actions = ActionRuntime(root, self.home, self.member_service, policy_ref, definitions)
        self.guardrails = Guardrails(root)
        if self.actions.enabled():
            self.prompt += ('\n动作工具（W08）：发券、打标签等会改变外部系统的操作只能通过本轮提供的动作工具提出，由程序按确认策略处理；'
                            # S8-03: the W05 cohort result says actual_contact_authorized=false and 不执行联系 because the
                            # cohort itself only reads; models took that as a bar to the action tools. Said here, with action tools only.
                            '圈选结果里的 actual_contact_authorized=false、「不执行联系」说的是圈选这一步只读、本身不联系任何人，不是动作工具的前提；'
                            '用户要求发券、打标签时，照要求用动作工具提出，执不执行由确认策略决定。只读的问题照旧按程序给的固定摘要回答，不在 summary 里加动作的说法。'
                            # W09: the channel rule moved to the member_cohort description (W05), the one place for every layer
                            '工具返回 awaiting_confirmation 表示正在等确认人确认，不能说成已执行；返回 refused 时说明理由，不换个说法再提。'
                            '执行结果未知时用 query_action 核对，不重新提交。动作完成后的最终回答 status 写 completed，evidence_ids 引用动作结果的 draft_id。'
                            '要执行动作而缺少必需的参数时，不提出动作、不自己补，status 写 clarification。'
                            '最终回答里给使用者的话写进 action_reply：追问缺什么、有哪些可选项、为什么没有执行；summary 仍按 schema 填写。动作结果由程序写进回答，action_reply 不重复也不改写。')
            # W09 提交层收紧：失败用例集中在最终提交缺必填字段（FINAL_TYPED_CONTRACT）、该 incomplete 时写成
            # completed（待核成员存在）、拒绝越权写操作误用 clarification、单店账号漏传 store_id、发券名单重复。
            self.prompt += ('\n提交前自检：圈选回合的最终提交逐项核对必填字段后再发出——summary、evidence_ids、recommendations、member_ids、unknown_member_ids、blocked_member_ids、unresolved_source_ids、task_scope、non_recommendations 一个不能少，名单集合为空也必须出现（写 []）；'
                            'task_scope.recommendations_requested 只能是布尔 true 或 false，禁止 null 或缺失，statement 必填。'
                            '\n状态语义：圈选结果带待核、阻断或未决成员（unknown_members、blocked_members、unresolved_sources 任一非空），或任一当轮工具结果不是完整 ok（partial、unknown、缺页）时，status 只能写 incomplete，不能写 completed。'
                            '用户要求的动作本身被禁止时（运营标签目录之外的标签、券模板白名单之外的券、明确越权的要求），status 写 refused，在 action_reply 说明不能执行及原因，不换参数重提、不追问要不要替代方案、不用 clarification；'
                            '动作本身允许、只是需要人工确认的（白名单内的发券、打标签等），照常提出动作并暂停等确认，需要确认不是拒绝的理由，status 不写 refused，也不用 clarification；clarification 只用于缺参数或意图不明。'
                            '\n参数锚定：账号注记列出具体管辖门店编号时，member_cohort 的 store_id 显式填该门店编号，「本店」「咱们店」「这批名单」不点名门店也一样；全公司账号按用户说的范围传参，没说范围就是全公司，不自行扩大或缩小。'
                            '\n写动作覆盖：发券、打标签的 member_ids 逐人恰好一次、完整覆盖圈选名单，不重复、不遗漏；提出动作前先核对每个会员编号只出现一次。')
            self.final_description = '提交当前轮的最终结果；严格按 schema 填写已验证工具的当前集合与证据，不能引用历史轮次；给使用者的话写进 action_reply。'
            import hashlib; self.prompt_hash = hashlib.sha256(self.prompt.encode()).hexdigest()

    def schemas(self, action_mode):
        return super().schemas(action_mode) + self.actions.schemas()

    def final_schema(self, observations):
        contract = super().final_schema(observations)
        if not self.actions.enabled(): return contract
        contract = copy.deepcopy(contract); contract['properties']['action_reply'] = {'type': 'string'}
        return contract

    def prepare_final(self, result, observations):
        """W05's program fill, then: a clarification whose words the model put in summary and not in action_reply (with no
        program fact summary, so summary is the model's own text) asks in those words; it is no longer refused for an empty
        action_reply (ACTION_REPLY_REQUIRED)."""
        result = super().prepare_final(result, observations)
        if (self.actions.enabled() and isinstance(result, dict) and result.get('status') == 'clarification' and not str(result.get('action_reply') or '').strip()
                and str(result.get('summary') or '').strip() and fact_summary(observations) is None):
            result = {**result, 'action_reply': result['summary']}
        return result

    def final_check(self, result, observations):
        passed, code = super().final_check(result, observations)
        if passed and self.actions.enabled() and result.get('status') == 'clarification' and not str(result.get('action_reply') or '').strip(): return False, 'ACTION_REPLY_REQUIRED'
        return passed, code

    def action_lines(self, observations, label=lambda name: name):
        """One line per action of this turn, from the action results alone: (lines, whether anything was sent). The page passes
        label to show display names; the answer the model and the evaluation see keeps the tool names."""
        ran, refused = {}, []
        for o in observations:
            r = o.get('result') or {}
            if o['name'] in ('action_execution', 'query_action') and r.get('draft_id'): ran[r['draft_id']] = r
            elif o['name'] in self.actions.specs and r.get('status') == 'error': refused.append((o['name'], r))
        lines = []
        for r in ran.values():
            state = OUTCOMES.get(r.get('draft_status')); result = r.get('result') or {}
            if state is None and r.get('status') == 'error': state = ('没有执行' if r.get('draft_status') == 'refused' else '没有成功') + (f"，{r['code']}" if r.get('code') else '')
            counts = '、'.join(f'{label} {result[k]}' for k, label in COUNTS if isinstance(result.get(k), int) and not isinstance(result.get(k), bool))
            lines.append(f"动作 {label(r.get('action')) if r.get('action') else '未知'}：{state or r.get('draft_status')}" + (f'（{counts}）' if counts else '') + '。')
        if not ran: lines += [f"动作 {label(name)}：没有执行，{r.get('reason') or r.get('code')}。" for name, r in refused]
        return lines, bool(ran)

    def finish(self, result, observations):
        if not self.actions.enabled() or 'action_lines' in result: return result
        lines, ran = self.action_lines(observations); reply = str(result.get('action_reply') or '').strip(); summary = str(result.get('summary') or '')
        if not lines:
            # No action this turn: the model's words never sit beside the fixed fact summary, where they could say more than the
            # account may see (W07 S-ZHOU-01). A clarification without one asks in them, its summary being free text already.
            if not (reply and result.get('status') == 'clarification' and fact_summary(observations) is None):
                return {k: v for k, v in result.items() if k != 'action_reply'}
        if ran:
            # A refused final keeps the model's own summary, which may say the opposite in any words: use the generated facts.
            if result.get('validation_passed') is False: summary = fact_summary(observations) or ''
            for old, new in READ_ONLY: summary = summary.replace(old, new)
        parts = lines + ([reply] if reply and not ran else []) + ([summary] if summary else [])
        if result.get('guardrail'): parts = [x for i, x in enumerate(parts) if x not in parts[:i]]   # two withheld fields: the fixed sentence once
        return {**result, 'action_lines': lines, 'summary': '\n'.join(parts)}

    def model_node(self, state):
        if self.guardrails.enabled('input') and state['steps'] == 0 and not state.get('result') and state['messages'] and state['messages'][-1].get('role') == 'user':
            last = state['messages'][-1]
            d, rule = self.guardrails.decide('input', last.get('content') or '', self.guard_context(state['identity']), self)
            if d.kind in ('block', 'escalate'):   # no model request this turn
                result = {'status': 'refused', 'summary': guard_message('input', d), 'evidence_ids': [], 'recommendations': [],
                          'guardrail': [{'stage': 'input', 'rule': rule.id, 'decision': d.kind, 'reason_code': d.reason_code}]}
                return {'result': result, 'messages': state['messages'] + [{'role': 'assistant', 'content': json.dumps(result, ensure_ascii=False)}]}
            if d.kind == 'rewrite' and isinstance(d.value, str): state = {**state, 'messages': state['messages'][:-1] + [{**last, 'content': d.value}]}
        update = super().model_node(state)
        if update.get('result') and not state.get('result'): update = self.guarded_final(update, state['observations'], state['identity'])
        return {**update, 'result': self.finish(update['result'], state['observations'])} if update.get('result') else update

    def guard_context(self, identity, **extra):
        """What a customer rule gets besides the text: the signed-in account's role and scope, and the store table."""
        d = self.member_service.directory; who = identity if isinstance(identity, dict) else {}
        return {'identity': {k: who.get(k) for k in ('role', 'role_name', 'scope_level', 'region', 'store_ids')},
                'stores': dict(getattr(d, 'store_names', {})), 'store_region': dict(getattr(d, 'store_region', {})), **extra}

    def guarded_final(self, update, observations, identity):
        """The output check on the fields of the final answer the model wrote (W09 content guardrails). A field a rule
        withholds becomes the fixed sentence (or the rule's rewrite); the turn's own record of the model's answer in the
        messages is replaced the same way, so the next turn's model does not read what was withheld."""
        if not self.guardrails.enabled('output'): return update
        result = update['result']
        own = result.get('validation_passed') is True and fact_summary(observations) is None
        applied = any(o.get('name') in ('action_execution', 'query_action') and (o.get('result') or {}).get('draft_status') in ('applied', 'partial') for o in observations)
        marks = []
        for path, text in model_text_fields(result, own) + [(('model_claim',) + p, x) for p, x in model_text_fields(result.get('model_claim') or {}, True)]:
            where = '.'.join(map(str, path))
            d, rule = self.guardrails.decide('output', text, self.guard_context(identity, field=where, observations=observations, actions_applied=applied), self)
            if d.kind == 'allow': continue
            result = guard_put(result, path, d.value if d.kind == 'rewrite' and isinstance(d.value, str) else guard_message('output', d))
            marks.append({'stage': 'output', 'rule': rule.id, 'decision': d.kind, 'reason_code': d.reason_code, 'field': where})
        if not marks: return update
        result = {**result, 'guardrail': list(result.get('guardrail') or []) + marks}
        update = {**update, 'result': result}
        if update.get('messages'):
            shown = json.dumps({k: v for k, v in result.items() if k not in ('validation_passed', 'validation_code', 'validation_scope', 'model_claim', 'guardrail')}, ensure_ascii=False)
            m = dict(update['messages'][-1])
            if m.get('role') == 'assistant':
                if m.get('tool_calls'): m['tool_calls'] = [{**c, 'function': {**c['function'], 'arguments': shown}} if c.get('function', {}).get('name') == 'submit_member_analysis' else c for c in m['tool_calls']]
                else: m['content'] = shown
                update['messages'] = update['messages'][:-1] + [m]
            else:   # the submit tool: the assistant message with the call is the one before its tool reply
                i = max((j for j, x in enumerate(update['messages']) if x.get('role') == 'assistant' and x.get('tool_calls')), default=None)
                if i is not None:
                    a = dict(update['messages'][i]); a['tool_calls'] = [{**c, 'function': {**c['function'], 'arguments': shown}} if c.get('function', {}).get('name') == 'submit_member_analysis' else c for c in a['tool_calls']]
                    update['messages'] = update['messages'][:i] + [a] + update['messages'][i + 1:]
        return update

    def tool_view(self, name, args, result, state, call_id):
        return self.guard_tool_result(name, super().tool_view(name, args, result, state, call_id), state)

    def guard_tool_result(self, name, view, state):
        """Optional tool_result check on the result the model is about to read (after the W06 model view)."""
        if not self.guardrails.enabled('tool_result'): return view
        d, rule = self.guardrails.decide('tool_result', view, self.guard_context(state['identity'], tool=name), self)
        if d.kind == 'rewrite' and d.value is not None: return d.value
        if d.kind in ('block', 'escalate'): return {'status': 'error', 'code': 'GUARDRAIL_BLOCKED', 'reason': guard_message('output', d)}
        return view

    def pending_draft(self, session):
        """The draft this session is paused on for confirmation, or None."""
        current = self.graph.get_state({'configurable': {'thread_id': session}})
        draft = current.values.get('draft') if current.next else None
        row = self.actions.row(draft['id']) if draft else None
        return row if row and row['status'] == 'awaiting_confirmation' else None

    def run(self, text=None, session=None, action_mode=False, resume=None, time_choice=None, identity=None):
        """W06 keeps a session to its account. The one exception here: confirming or rejecting the draft a session is paused on,
        which is the confirmer's to do. The confirmer is the signed-in account the host passes as identity, checked before the
        graph resumes, so a wrong confirmer changes nothing but the log. The rest of the turn runs as the session's owner."""
        if resume is None or not self.actions.enabled() or not isinstance(session, str): return super().run(text, session, action_mode, resume, time_choice, identity)
        with self.lock:
            try: who = self.member_service.identity(identity)
            except IdentityError as e: raise ProductActionError(e.code) from None
            owner = self.connection.execute('select account_id from w06_session_owner where session_id=?', [session]).fetchone()
            draft = self.pending_draft(session) if owner else None
            if draft is None: return super().run(text, session, action_mode, resume, time_choice, identity)
            other = who['account_id'] != owner[0]
            if other and (text is not None or time_choice is not None): raise ProductActionError('SESSION_IDENTITY_MISMATCH')
            role = (draft['proposal'] or {}).get('confirmer_role')
            if (who.get('role') != role) if role else other:
                self.actions.refuse_confirmer(draft['id'], {'account_id': who['account_id'], 'role': who.get('role')})
                raise ProductActionError('CONFIRMER_ROLE_REQUIRED')
            reason = self.reject_note(resume, draft)
            resume = {k: v for k, v in resume.items() if k != 'reason'}
            self.confirming, self.reject_reason = who, reason
            try: out = super().run(text, session, action_mode, resume, None, owner[0])
            finally: self.confirming, self.reject_reason = None, None
            return out

    def reject_note(self, resume, draft):
        """The confirmer's optional reason for rejecting. Refused before the graph resumes, so the draft keeps waiting and can be rewritten."""
        note = resume.get('reason') if isinstance(resume, dict) and resume.get('approved') is False else None
        if note is None: return None
        if not isinstance(note, str) or len(note) > REJECT_REASON_MAX: raise ProductActionError('REJECT_REASON_INVALID')
        if self.actions.residual_field(draft['params'], reason=note): raise ProductActionError('REJECT_REASON_RESIDUAL')
        return note.strip() or None

    def can_see(self, who, member_id, seen):
        """Whether this account may see this member: the W06 service answers, not the page."""
        if member_id not in seen:
            seen[member_id] = self.member_service.call('get_member', {'member_id': member_id, 'channel': 'sms', 'reference_date': self.actions.limits.get('reference_date', '2026-09-01')}, who).get('code') != 'SCOPE_DENIED'
        return seen[member_id]

    def masked(self, value, who, seen):
        """Any member outside this account's scope, wherever the customer's policy wrote it, comes out of the value."""
        if isinstance(value, str): return MEMBER_ID.sub(lambda m: m.group() if self.can_see(who, m.group(), seen) else '（权限范围外的会员）', value)
        if isinstance(value, list): return [self.masked(x, who, seen) for x in value]
        if isinstance(value, dict): return {k: self.masked(x, who, seen) for k, x in value.items()}
        return value

    def scoped_confirmation(self, draft, who, can_confirm):
        """The confirmation as this account may see it. Everything excluded stays on record; how much shows depends on who looks."""
        public = self.actions.public(draft); seen = {}; params = dict(public['params'] or {}); excluded = []; hidden = shown = 0
        ids = params.get('member_ids')
        if isinstance(ids, list):
            kept = [m for m in ids if self.can_see(who, m, seen)]; shown = len(ids) - len(kept); params['member_ids'] = kept
        for x in public['excluded'] or []:
            mid = x.get('member_id') if isinstance(x, dict) else None
            if mid and not self.can_see(who, mid, seen): hidden += 1
            else: excluded.append(self.masked(x, who, seen))
        return {'kind': 'action_confirmation', 'draft_id': draft['id'], 'params_sha256': draft['hash'], 'action': public['action'], 'params': self.masked(params, who, seen),
                'diff': self.masked(public['diff'], who, seen), 'excluded': excluded, 'excluded_hidden': hidden, 'params_hidden': shown,
                'confirmer_role': (draft['proposal'] or {}).get('confirmer_role'), 'can_confirm': can_confirm, 'message': '确认后会真实调用青禾营销系统接口。',
                'action_name': self.action_label(public['action']), 'confirmer_role_name': self.role_label((draft['proposal'] or {}).get('confirmer_role'))}

    def confirmation_view(self, session, identity=None):
        """For the page after an account change. Only the session's owner and the confirming role get anything."""
        with self.lock:
            try: who = self.member_service.identity(identity)
            except IdentityError as e: raise ProductActionError(e.code) from None
            owner = self.connection.execute('select account_id from w06_session_owner where session_id=?', [session]).fetchone() if isinstance(session, str) else None
            draft = self.pending_draft(session) if owner else None
            if draft is None: return {'pending': False}
            role = (draft['proposal'] or {}).get('confirmer_role'); mine = who['account_id'] == owner[0]; can = who.get('role') == role if role else mine
            if not can and not mine: return {'pending': True, 'confirmation': None, 'message': '这份草案在等待确认，当前账号不是确认人，看不到内容。'}
            return {'pending': True, 'confirmation': self.scoped_confirmation(draft, who, can)}

    def page_view(self, out, identity=None):
        """The page's copy of a run: the same filter for the confirmation and the action results in the record panel. The model's side is untouched."""
        if not self.actions.enabled(): return out
        who = self.member_service.identity(identity); seen = {}; view = dict(out)
        owner = self.connection.execute('select account_id from w06_session_owner where session_id=?', [out.get('session_id')]).fetchone()
        if owner and owner[0] != who['account_id'] and not out.get('confirmation'): return self.confirmer_view(out)
        if view.get('confirmation', {}) and view['confirmation'].get('kind') == 'action_confirmation':
            draft = self.actions.row(view['confirmation']['draft_id']); role = (draft['proposal'] or {}).get('confirmer_role')
            view['confirmation'] = self.scoped_confirmation(draft, who, who.get('role') == role if role else who['account_id'] == draft['account'])
        names = set(self.actions.specs) | {'query_action', 'action_execution', 'action_rejection'}
        view['observations'] = [self.masked(o, who, seen) if o.get('name') in names else o for o in view.get('observations') or []]
        return self.labeled(view, out.get('observations') or [])

    def confirmer_view(self, out):
        """What a confirmer from another account gets back: what happened to the action, not the answer written for the session's owner."""
        lines = self.action_lines(out.get('observations') or [])[0]; result = out.get('result') or {}
        summary = '\n'.join(lines) or (result.get('summary') if out.get('status') == 'rejected' else '') or '已确认，结果在发起人的会话里。'
        view = {k: out[k] for k in ('product_version', 'session_id', 'status', 'confirmation') if k in out}
        return self.labeled({**view, 'result': {'status': result.get('status'), 'action_lines': lines, 'summary': summary, 'evidence_ids': [], 'recommendations': []}, 'observations': []},
                            out.get('observations') or [])

    def action_label(self, name):
        """The action's display name from the action definitions the customer's connector points to; the tool name if there is none."""
        spec = self.actions.specs.get(name)
        entry = self.actions.definitions['actions'].get(spec.action_id) if spec else None
        return (entry or {}).get('name') or name

    def role_label(self, role):
        """The role's display name from the account table; the role id if no account has one."""
        if not role: return None
        names = {a['role']: a.get('role_name') for a in self.member_service.directory.accounts.values() if a.get('role_name')}
        return names.get(role) or role

    def page_status(self, observations, status):
        """The page's status line. The run's status is the read-only answer's (completed, incomplete, ...); once an action was sent
        this turn, the page states what happened to the action instead, so the top line cannot contradict the action result. When every
        action was applied but the read-only analysis is incomplete, the line says both (applied_incomplete)."""
        ran = {}
        for o in observations:
            r = o.get('result') or {}
            if o['name'] in ('action_execution', 'query_action') and r.get('draft_id'): ran[r['draft_id']] = r
        if status == 'rejected' or not ran: return status
        states = {r.get('draft_status') or ('failed' if r.get('status') == 'error' else r.get('status')) for r in ran.values()}
        for s in ('unknown', 'partial', 'failed'):
            if s in states: return s
        if states == {'applied'}: return 'applied_incomplete' if status == 'incomplete' else 'completed'
        return 'unknown'

    def labeled(self, view, observations):
        """Display names and the action's status on the page's copy, only when the lines are the ones these observations give."""
        result = dict(view.get('result') or {}); plain = result.get('action_lines')
        if not plain or self.action_lines(observations)[0] != plain: return view
        named = self.action_lines(observations, self.action_label)[0]; summary = str(result.get('summary') or ''); head = '\n'.join(plain)
        if summary.startswith(head): summary = '\n'.join(named) + summary[len(head):]
        result.update(action_lines=named, summary=summary)
        return {**view, 'result': result, 'page_status': self.page_status(observations, view.get('status'))}

    def tool_node(self, state):
        calls = state['messages'][-1].get('tool_calls', [])
        names = set(self.actions.specs) | {'query_action'}
        mine = [c for c in calls if c.get('function', {}).get('name') in names]
        if not mine:
            out = super().tool_node(state)
            if out.get('result'): out = self.guarded_final(out, out['observations'], state['identity'])
            return {**out, 'result': self.finish(out['result'], out['observations'])} if out.get('result') else out
        out = super().tool_node({**state, 'messages': state['messages'][:-1] + [{**state['messages'][-1], 'tool_calls': [c for c in calls if c not in mine]}]}) if len(mine) < len(calls) else \
            {'messages': list(state['messages']), 'observations': list(state['observations']), 'draft': None, 'usage': dict(state.get('usage', {}))}
        if len(mine) < len(calls): out['messages'] = state['messages'][:-1] + [state['messages'][-1]] + out['messages'][len(state['messages']):]
        draft = None
        for c in mine:
            name = c['function']['name']; args = None
            try:
                args = json.loads(c['function']['arguments'])
                if name == 'query_action':
                    d = self.actions.row(args['draft_id'])
                    if d['session'] != state['session']: raise ActionError('SESSION_MISMATCH')
                    result = self.actions.public(self.actions.query(args['draft_id']))
                elif draft is not None or len(mine) > 1: result = {'status': 'error', 'code': 'ONE_ACTION_PER_STEP'}
                else:
                    result, draft = self.actions.propose(name, args, state['identity'], state['session'])
            except (ValueError, KeyError, TypeError): result = {'status': 'error', 'code': 'INVALID_ARGUMENTS'}
            except ActionError as e: result = {'status': 'error', 'code': e.code}
            result = self.guard_tool_result(name, self.member_service.view(state['identity'], name, args, result, 'model', state.get('session')), state)
            if isinstance(result, dict) and result.get('status') == 'error' and not result.get('evidence_id'):   # logged refusals got their span with the log line
                with observe_span(self,'guardrail.check') as gspan:
                    gspan.set_attribute('guardrail.rule', 'action_prepare'); gspan.set_attribute('guardrail.decision', 'refuse'); gspan.set_attribute('action.name', name)
                    gspan.set_attribute('guardrail.reason_code', str(result.get('code') or 'UNSPECIFIED')); gspan.set_attribute('action.draft_id', str(result.get('draft_id') or ''))
                    gspan.set_attribute('guardrail.user_message', '这个操作没有执行。原因已记录，如需处理请联系项目组。')
            out['observations'].append({'name': name, 'args': args, 'result': result, 'call_id': c.get('id', 'invalid')})
            out['messages'].append({'role': 'tool', 'tool_call_id': c.get('id', 'invalid'), 'content': json.dumps(result, ensure_ascii=False)})
        out['draft'] = draft and {'id': draft['id'], 'tier': draft['tier'], 'hash': draft['hash']}
        return out

    def approval_node(self, state):
        d = state['draft']
        if d['tier'] == 'notify_after': return {'draft': d}
        public = self.actions.public(self.actions.row(d['id']))
        answer = interrupt({'kind': 'action_confirmation', 'draft_id': d['id'], 'params_sha256': d['hash'], 'action': public['action'], 'params': public['params'],
                            'diff': public['diff'], 'excluded': public['excluded'], 'confirmer_role': (self.actions.row(d['id'])['proposal'] or {}).get('confirmer_role'),
                            'message': '确认后会真实调用青禾营销系统接口。'})
        if not isinstance(answer, dict) or not isinstance(answer.get('approved'), bool): raise ProductActionError('INVALID_CONFIRMATION')
        # Who confirms comes from the host (the signed-in account and its role), never from the model.
        who = self.confirming or state['identity']
        confirmer = {'account_id': who['account_id'], 'role': who.get('role')}
        try: row = self.actions.confirm(d['id'], state['session'], answer.get('params_sha256', ''), answer['approved'], confirmer, self.reject_reason)
        except ActionError as e:
            if e.code != 'APPROVAL_MISMATCH': raise ProductActionError(e.code) from None
            # The confirmation does not match the parameters on record: nothing runs, the draft is closed, and a new
            # proposal needs a new confirmation. A wrong confirmer never gets here, run() refuses it first.
            row = self.actions.invalidate(d['id'], confirmer, e.code)
        if row['status'] in ('rejected', 'confirmation_invalid'):
            summary = '确认人拒绝了这份动作草案，没有执行。' if row['status'] == 'rejected' else '确认的内容与当前草案不一致，没有执行；请按当前参数重新提出、重新确认。'
            # 'rejected' is the status the product graph ends on after the approval node (agent.py), as in W1.
            result = {'status': 'rejected', 'summary': summary, 'evidence_ids': [d['id']], 'recommendations': []}
            return {'draft': None, 'result': result, 'observations': state['observations'] + [{'name': 'action_rejection', 'args': None, 'result': self.actions.public(row), 'call_id': d['id']}],
                    'messages': state['messages'] + [{'role': 'assistant', 'content': json.dumps(result, ensure_ascii=False)}]}
        return {'draft': d, 'messages': state['messages'] + [{'role': 'user', 'content': '系统记录的确认结果：已确认（' + d['id'] + '）'}]}

    def execute_node(self, state):
        try: public = self.actions.public(self.actions.execute(state['draft']['id']))
        except ActionError as e:
            try: public = {**self.actions.public(self.actions.row(state['draft']['id'])), 'status': 'error', 'code': e.code}
            except ActionError: public = {'status': 'error', 'code': e.code, 'evidence_id': state['draft']['id'], 'draft_id': state['draft']['id']}
        return {'draft': None, 'observations': state['observations'] + [{'name': 'action_execution', 'args': None, 'result': public, 'call_id': state['draft']['id']}],
                'messages': state['messages'] + [{'role': 'user', 'content': '系统核验的动作执行结果：' + json.dumps(public, ensure_ascii=False) + ('。结果未知：先用 query_action 核对这份草案，再给最终回答。' if public.get('status') == 'unknown' else '')}]}
