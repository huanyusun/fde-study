"""prompt.sent_sha256: the system messages of a request as they are sent (after the W06 account note and the policy's
before_model), recorded on the model.call span and in agent.sent_prompt_sha256; the request itself is not changed."""
import json
from copy import deepcopy
from types import SimpleNamespace

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from fde_product.w06.agent import EgressGuard, sent_system_sha256

PROMPT = '你是青禾会员运营助手。'
NOTE = '【当前账号】门店店长，管辖门店：1203。'


class Inner:
    def __init__(self): self.sent = []
    def complete(self, messages, tools): self.sent.append(json.dumps({'messages': messages, 'tools': tools}, ensure_ascii=False)); return {'role': 'assistant', 'content': 'ok'}, {}


def guard_with(before_model):
    inner = Inner(); g = EgressGuard(inner)
    policy = SimpleNamespace(before_model=before_model)
    service = SimpleNamespace(directory=SimpleNamespace(account_note=lambda identity: NOTE), policy_for=lambda identity: policy)
    g.agent = SimpleNamespace(current_identity={'account_id': 'store-1203-01'}, current_session='s1', member_service=service, sent_prompt_sha256=set())
    return g, inner


def send(g, messages=None):
    exporter = InMemorySpanExporter(); provider = TracerProvider(); provider.add_span_processor(SimpleSpanProcessor(exporter))
    with provider.get_tracer('t').start_as_current_span('model.call'):
        g.complete(messages or [{'role': 'system', 'content': PROMPT}, {'role': 'user', 'content': '查本店沉睡会员'}], [{'type': 'function', 'function': {'name': 'member_cohort'}}])
    return exporter.get_finished_spans()[0].attributes.get('prompt.sent_sha256')


def unchanged(identity, messages, tools, session, kind): return messages, tools


def test_the_sent_hash_covers_the_account_note_and_is_its_own_field():
    g, inner = guard_with(unchanged); h = send(g)
    sent = json.loads(inner.sent[0])['messages']
    assert sent[0]['content'] == PROMPT + '\n' + NOTE and h == sent_system_sha256(sent) and g.agent.sent_prompt_sha256 == {h}
    import hashlib
    assert h != hashlib.sha256(PROMPT.encode()).hexdigest() and h != hashlib.sha256(sent[0]['content'].encode()).hexdigest()


def test_a_policy_that_changes_the_system_message_changes_the_sent_hash():
    def rewrite(identity, messages, tools, session, kind): messages[0]['content'] += '\n不输出手机号。'; return messages, tools
    a, _ = guard_with(unchanged); b, inner = guard_with(rewrite)
    assert send(a) != send(b) and json.loads(inner.sent[0])['messages'][0]['content'].endswith('不输出手机号。')


def test_a_second_system_message_inserted_by_the_policy_changes_the_sent_hash():
    def insert(identity, messages, tools, session, kind): return [{'role': 'system', 'content': '安全提示'}] + messages, tools
    a, _ = guard_with(unchanged); b, inner = guard_with(insert)
    assert send(a) != send(b) and [m['role'] for m in json.loads(inner.sent[0])['messages']] == ['system', 'system', 'user']


def test_one_message_and_two_with_the_same_text_do_not_collide():
    one = [{'role': 'system', 'content': 'ab'}]; two = [{'role': 'system', 'content': 'a'}, {'role': 'system', 'content': 'b'}]
    assert sent_system_sha256(one) != sent_system_sha256(two)
    assert sent_system_sha256([{'role': 'user', 'content': 'x'}]) is None


def test_recording_does_not_change_the_request():
    """What the inner model receives is exactly what before_model returned: hashing only reads."""
    seen = []
    def keep(identity, messages, tools, session, kind): seen.append(json.dumps({'messages': deepcopy(messages), 'tools': deepcopy(tools)}, ensure_ascii=False)); return messages, tools
    g, inner = guard_with(keep); send(g)
    assert inner.sent == seen


def test_a_system_message_later_in_the_conversation_changes_only_the_audit_hash():
    """The W05 agent adds a per-turn evidence list as a system message after the user's; the version hash covers the
    leading system messages only, the audit hash every one."""
    base = [{'role': 'system', 'content': PROMPT}, {'role': 'user', 'content': '查本店沉睡会员'}]
    later = base + [{'role': 'system', 'content': '本轮证据清单：[]'}]
    assert sent_system_sha256(base) == sent_system_sha256(later)
    assert sent_system_sha256(base, leading=False) != sent_system_sha256(later, leading=False)
    exporter = InMemorySpanExporter(); provider = TracerProvider(); provider.add_span_processor(SimpleSpanProcessor(exporter))
    g, _ = guard_with(unchanged)
    with provider.get_tracer('t').start_as_current_span('model.call'): g.complete(deepcopy(later), [])
    a = exporter.get_finished_spans()[0].attributes
    assert a['prompt.sent_sha256'] != a['prompt.sent_all_system_sha256'] and g.agent.sent_prompt_sha256 == {a['prompt.sent_sha256']}
