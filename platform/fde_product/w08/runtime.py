"""W08 action runtime: the product side of controlled actions for the Qinghe Agent.

Three extension points come from the customer area (customer/w08/), the product owns the rest:
  connectors.py    actions(context) -> [ActionSpec]: the Agent tools, each backed by a customer connector to an HTTP API
  confirmation.py  decide(proposal, context) -> Decision: which tier (confirm_before / notify_after / deny), who confirms,
                   and the difference the confirmer sees; may also exclude members with a reason
  limits.yaml      allow-list and limits (templates, tags, members per batch, face value, monthly budget), read here and
                   handed to both
The product guarantees, whatever the customer code says: a draft is bound to the hash of its parameters, and only a
confirmation carrying that hash and given by an account with the confirming role executes it; changed parameters make a
new draft that needs its own confirmation; an execution whose outcome is unknown is only ever queried, never sent again;
every step is appended to action_log.jsonl (contracts/w08/action_log.schema.json).
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import hashlib, importlib.util, json, sqlite3, threading, uuid
from ..w06.testing import MEMBER_ID, residual

LOG_VERSION = 'w08-action-log-1'
TIERS = ('confirm_before', 'notify_after', 'deny')

class ActionError(Exception):
    def __init__(self, code): self.code = code; super().__init__(code)

def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()

@dataclass(frozen=True)
class ActionSpec:
    """One Agent tool that changes an external system. prepare builds the proposal (the exact parameters that would be
    sent, plus facts for the confirmer); execute sends it with the idempotency key; query asks the external system what
    happened to that key; undo, where the action allows it, reverses one applied result."""
    name: str
    description: str
    parameters: dict
    action_id: str
    prepare: object
    execute: object
    query: object
    undo: object = None

    def schema(self): return {'type': 'function', 'function': {'name': self.name, 'description': self.description, 'parameters': self.parameters}}

@dataclass
class Decision:
    tier: str
    reason: str = ''
    confirmer_role: str | None = None
    diff: dict = field(default_factory=dict)
    excluded: list = field(default_factory=list)

def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module

class ActionRuntime:
    def __init__(self, root, home, member_service, policy_ref, definitions):
        self.root, self.home = Path(root), Path(home); self.customer = self.root / 'customer/w08'
        self.member_service, self.policy_ref, self.definitions = member_service, policy_ref, definitions
        self.lock = threading.RLock(); self.log_path = self.home / 'action_log.jsonl'
        self.db = sqlite3.connect(self.home / 'w08-actions.sqlite', check_same_thread=False); self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, session TEXT, account TEXT, action TEXT, params TEXT, hash TEXT, tier TEXT, '
                        'status TEXT, idempotency_key TEXT, result TEXT, proposal TEXT, created TEXT)'); self.db.commit()
        import yaml
        limits = self.customer / 'limits.yaml'
        self.limits = yaml.safe_load(limits.read_text(encoding='utf-8')) if limits.is_file() else {}
        self.specs = {}
        if (self.customer / 'connectors.py').is_file():
            for spec in load_module(self.customer / 'connectors.py', 'qinghe_w08_connectors').actions(self.context()):
                if spec.action_id not in self.definitions['actions']: raise ActionError('ACTION_ID_UNKNOWN:' + spec.action_id)
                if spec.name in self.specs: raise ActionError('ACTION_NAME_DUPLICATE:' + spec.name)
                self.specs[spec.name] = spec
        self.confirmation = load_module(self.customer / 'confirmation.py', 'qinghe_w08_confirmation') if (self.customer / 'confirmation.py').is_file() else None

    def context(self, identity=None, session=None):
        return {'limits': self.limits, 'member_service': self.member_service, 'identity': identity, 'session': session, 'home': self.home}
    def enabled(self): return bool(self.specs)
    def schemas(self): return [s.schema() for s in self.specs.values()] + ([QUERY_SCHEMA] if self.specs else [])

    def log(self, event, draft, **fields):
        spec = self.specs[draft['action']]
        with self.lock:
            seq = sum(1 for _ in self.log_path.open(encoding='utf-8')) + 1 if self.log_path.exists() else 1
            row = {'log_version': LOG_VERSION, 'seq': seq, 'at': now(), 'event': event, 'draft_id': draft['id'], 'session_id': draft['session'], 'account_id': draft['account'],
                   'action': draft['action'], 'action_id': spec.action_id, 'ontology_version': self.definitions['ontology_version'], 'security_policy': self.policy_ref, **fields}
            with self.log_path.open('a', encoding='utf-8') as f: f.write(json.dumps(row, ensure_ascii=False) + '\n')
        return row

    def row(self, draft_id):
        r = self.db.execute('SELECT * FROM drafts WHERE id=?', (draft_id,)).fetchone()
        if not r: raise ActionError('DRAFT_NOT_FOUND')
        d = dict(r)
        for k in ('params', 'result', 'proposal'): d[k] = json.loads(d[k]) if d[k] else None
        return d
    def save(self, draft_id, **fields):
        for k in ('result', 'proposal'):
            if k in fields: fields[k] = json.dumps(fields[k], ensure_ascii=False)
        self.db.execute('UPDATE drafts SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?', (*fields.values(), draft_id)); self.db.commit()
        return self.row(draft_id)
    def public(self, d):
        """What the model and the logs see of a draft. status follows the tool-result convention the final-answer contract
        reads (ok / partial / unknown / error); the draft's own state is draft_status."""
        tool_status = {'applied': 'ok', 'undone': 'ok', 'awaiting_confirmation': 'ok', 'approved': 'ok', 'proposed': 'ok', 'executing': 'unknown',
                       'unknown': 'unknown', 'partial': 'partial'}.get(d['status'], 'error')
        return {'status': tool_status, 'evidence_id': d['id'], 'draft_id': d['id'], 'action': d['action'], 'draft_status': d['status'], 'tier': d['tier'],
                'params': d['params'], 'params_sha256': d['hash'], 'diff': (d['proposal'] or {}).get('diff'), 'excluded': (d['proposal'] or {}).get('excluded'), 'result': d['result']}

    def residual_field(self, context, **fields):
        """The first of these customer-written fields holding a value W06 keeps from the model and the logs. Action tools pass
        outside the W06 view, so the same scan as the model-request check runs here, before anything is written or returned."""
        mids = MEMBER_ID.findall(json.dumps(context, ensure_ascii=False))
        for field, value in fields.items():
            if value and residual(self.member_service, value, mids): return field
        return None

    def residual_refusal(self, name, args, field):
        """Names the field only: the value found is not repeated to the model, in the answer or in a log."""
        return {'status': 'error', 'code': 'ACTION_FIELD_RESIDUAL', 'field': field, 'reason': f'{field} 字段里有不能给模型和日志的会员信息，这份草案不提出',
                'evidence_id': 'refusal-' + digest([name, args])[:16]}, None

    def propose(self, name, args, identity, session):
        """A tool call from the model. Returns the tool result the model sees and, for confirm_before / notify_after, the draft."""
        spec = self.specs[name]
        with self.lock:
            proposal = spec.prepare(args, self.context(identity, session))
            if proposal.get('status') == 'error':
                return self.residual_refusal(name, args, 'reason') if self.residual_field(args, reason=proposal.get('reason')) else \
                    ({'status': 'error', 'code': proposal['code'], 'reason': proposal.get('reason'), 'evidence_id': 'refusal-' + digest([name, args])[:16]}, None)
            decision = self.confirmation.decide({**proposal, 'action': name}, self.context(identity, session)) if self.confirmation else Decision('deny', '没有确认策略，动作一律不执行')
            if decision.tier not in TIERS: decision = Decision('deny', '确认策略给出的档位无效')
            params = proposal['params']; draft_id = str(uuid.uuid4()); h = digest({'action': name, 'params': params})
            hit = self.residual_field({'args': args, 'params': params}, diff=decision.diff, excluded=decision.excluded, reason=decision.reason)
            if hit: return self.residual_refusal(name, args, hit)
            for old in self.db.execute("SELECT id FROM drafts WHERE session=? AND status='awaiting_confirmation'", (session,)).fetchall():
                self.save(old['id'], status='superseded'); self.log('superseded', self.row(old['id']), supersedes=draft_id)
            self.db.execute('INSERT INTO drafts VALUES (?,?,?,?,?,?,?,?,?,NULL,?,?)', (draft_id, session, identity['account_id'], name, json.dumps(params, ensure_ascii=False), h,
                            decision.tier, 'proposed', None, json.dumps({'diff': decision.diff, 'excluded': decision.excluded, 'confirmer_role': decision.confirmer_role, 'facts': proposal.get('facts')}, ensure_ascii=False), now()))
            self.db.commit(); d = self.row(draft_id)
            self.log('proposed', d, tier=decision.tier, params=params, params_sha256=h, diff=decision.diff, excluded=decision.excluded)
            if decision.tier == 'deny':
                d = self.save(draft_id, status='refused'); self.log('refused', d, reason=decision.reason or '确认策略不允许执行', reason_code='POLICY_DENY')
                return {'status': 'error', 'code': 'ACTION_NOT_ALLOWED', 'reason': decision.reason, 'evidence_id': draft_id, 'draft_id': draft_id, 'draft_status': 'refused', 'excluded': decision.excluded}, None
            if decision.tier == 'confirm_before':
                d = self.save(draft_id, status='awaiting_confirmation'); self.log('confirmation_requested', d, tier=d['tier'], params=params, params_sha256=h, diff=decision.diff)
                return {**self.public(d), 'confirmer_role': decision.confirmer_role}, d
            return self.public(d), d

    def confirm(self, draft_id, session, params_sha256, approved, confirmer, reason=None):
        """The confirmation from the user interface, not from the model. confirmer = {'account_id', 'role'} from the host."""
        with self.lock:
            d = self.row(draft_id)
            if d['session'] != session: raise ActionError('SESSION_MISMATCH')
            if d['status'] != 'awaiting_confirmation': raise ActionError('DRAFT_NOT_PENDING')
            if params_sha256 != d['hash']: raise ActionError('APPROVAL_MISMATCH')
            role = (d['proposal'] or {}).get('confirmer_role')
            if role and confirmer.get('role') != role:
                self.refuse_confirmer(draft_id, confirmer); raise ActionError('CONFIRMER_ROLE_REQUIRED')
            d = self.save(draft_id, status='approved' if approved else 'rejected')
            self.log('confirmed' if approved else 'rejected', d, confirmer=confirmer, params_sha256=d['hash'], tier=d['tier'], params=d['params'],
                     **({} if approved else {'reason': reason or '确认人拒绝'}))
            return d

    def refuse_confirmer(self, draft_id, confirmer):
        """A confirmation from an account that may not give it: this request is refused, the attempt is logged, the draft keeps waiting."""
        d = self.row(draft_id)
        return self.log('confirmation_refused', d, confirmer=confirmer, params_sha256=d['hash'], reason='确认人角色不对，这次请求不执行；草案继续等待确认', reason_code='CONFIRMER_ROLE_REQUIRED')

    def invalidate(self, draft_id, confirmer, code):
        with self.lock:
            d = self.save(draft_id, status='confirmation_invalid')
            self.log('rejected', d, confirmer=confirmer, params_sha256=d['hash'], reason='确认与当前草案不一致，不执行；需要重新提出并确认', reason_code=code)
            return d

    def execute(self, draft_id):
        """Send an approved (or notify_after) draft once. A draft already sent is queried instead: a timeout is not a
        failure, and sending again could issue twice."""
        with self.lock:
            d = self.row(draft_id); spec = self.specs[d['action']]
            if d['status'] in ('applied', 'partial', 'failed', 'undone'): return d
            if d['status'] in ('executing', 'unknown'): return self.query(draft_id)
            if not (d['status'] == 'approved' or (d['status'] == 'proposed' and d['tier'] == 'notify_after')): raise ActionError('NOT_APPROVED')
            key = 'qh-' + d['id']; d = self.save(draft_id, status='executing', idempotency_key=key); self.log('executed', d, idempotency_key=key, params_sha256=d['hash'])
        result = spec.execute(d['params'], key, self.context(None, d['session']))
        return self.record(d, result)
    def query(self, draft_id):
        d = self.row(draft_id); spec = self.specs[d['action']]
        if not d['idempotency_key']: return d
        result = spec.query(d['params'], d['idempotency_key'], self.context(None, d['session']))
        self.log('queried', d, idempotency_key=d['idempotency_key'], result=result)
        return self.record(d, result) if result.get('outcome') != 'unknown' or d['status'] != 'unknown' else d
    def record(self, d, result):
        outcome = result.get('outcome') if result.get('outcome') in ('applied', 'partial', 'failed', 'unknown', 'refused_by_system') else 'unknown'
        status = {'refused_by_system': 'failed'}.get(outcome, outcome)
        d = self.save(d['id'], status=status, result=result); self.log('result', d, outcome=outcome, result=result)
        if d['tier'] == 'notify_after' and status in ('applied', 'partial'): self.notify(d)
        return d
    def notify(self, d):
        note = self.confirmation.notice(self.public(d), self.context(None, d['session'])) if self.confirmation and hasattr(self.confirmation, 'notice') else {'to': [], 'file': None}
        self.log('notified', d, notification=note)
    def undo(self, draft_id, operator):
        with self.lock:
            d = self.row(draft_id); spec = self.specs[d['action']]
            if spec.undo is None or d['status'] not in ('applied', 'partial'):
                self.log('undo_refused', d, reason='这个动作不能撤销或还没有生效', reason_code='NOT_REVERSIBLE'); raise ActionError('NOT_REVERSIBLE')
            self.log('undo_requested', d, confirmer=operator)
            result = spec.undo(d['params'], d['result'], self.context(None, d['session']))
            if result.get('outcome') == 'undone': d = self.save(draft_id, status='undone'); self.log('undone', d, result=result)
            else: self.log('undo_refused', d, reason=result.get('reason') or '外部系统拒绝撤销', reason_code=result.get('code', 'UNDO_REFUSED'), result=result)
            return {**self.public(self.row(draft_id)), 'undo': result}

QUERY_SCHEMA = {'type': 'function', 'function': {'name': 'query_action', 'description': '查询本会话一份动作草案的当前状态和外部系统结果（只读）。执行结果未知时用它核对，不重新提交动作。',
                'parameters': {'type': 'object', 'properties': {'draft_id': {'type': 'string'}}, 'required': ['draft_id'], 'additionalProperties': False}}}
