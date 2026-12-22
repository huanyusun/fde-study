"""The answer check fixed at the root (W09 .6, author 11-08). The program fills its own texts into the final answer, the fixed
fact summary and each recommendation's fixed suggestion (const in the contract), instead of refusing an answer that did not
copy them word for word; the model's words stay in model_claim. A clarification whose words are in summary, with no program
fact summary, asks in them (action_reply) instead of being refused (ACTION_REPLY_REQUIRED). Facts, sets, citations and
policy are checked as before. No home, model or network."""
import copy, json, sys
from pathlib import Path
from types import MethodType, SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'platform')]
from fde_product.w05.integration import MemberAgent, final_contract, program_fill
from fde_product.w05.presentation import fact_summary
from fde_product.w08.agent import ActionMemberAgent


def cohort():
    return [{'name': 'member_cohort', 'args': {'store_id': '9895', 'reference_date': '2026-09-01', 'start': '2025-09-01', 'end': '2026-09-01', 'dormant_days': 60,
                                                'metric_filters': [{'metric': 'net_sales_cents', 'op': 'gte', 'value': 300000}], 'channel': 'sms'},
             'result': {'status': 'ok', 'evidence_id': 'e', 'result_scope': {'financial_quarantine_review': 'not_assessed'}, 'member_ids': ['U1'], 'unknown_members': [],
                        'blocked_members': [], 'unresolved_sources': [], 'condition_hit_count': 1, 'operational_excluded_count': 0, 'coverage_complete': True, 'channel': 'sms',
                        'members': [{'member_id': 'U1', 'metric_values': {'net_sales_cents': 309790}, 'window': {'start': '2025-09-01', 'end_exclusive': '2026-09-01'},
                                     'last_effective_purchase': '2026-02-14', 'dormant_days': 199}],
                        'page': {'total': 1, 'returned': 1, 'offset': 0, 'limit': 100, 'complete': True, 'next_offset': None}}}]


def through_model_node(cls, obs, answer, actions=False):
    stub = SimpleNamespace(prompt='', formal_result_contract=True, final_description=MemberAgent.final_description, schemas=lambda action_mode: [],
                           actions=SimpleNamespace(enabled=lambda: actions, specs={}),
                           model=SimpleNamespace(complete=lambda messages, tools: ({'role': 'assistant', 'content': json.dumps(answer, ensure_ascii=False)}, {})))
    if cls is ActionMemberAgent:
        a = ActionMemberAgent.__new__(ActionMemberAgent); a.__dict__.update(stub.__dict__); a.tracer = None
        return MemberAgent.model_node(a, {'messages': [{'role': 'user', 'content': 'q'}], 'observations': obs, 'steps': 0, 'usage': {}})['result']
    for name in ('final_check', 'model_node', 'prepare_final', 'final_schema'): setattr(stub, name, MethodType(getattr(MemberAgent, name), stub))
    return stub.model_node({'messages': [{'role': 'user', 'content': 'q'}], 'observations': obs, 'steps': 0, 'usage': {}})['result']


def read_only(obs, summary):
    return {'status': 'completed', 'summary': summary, 'evidence_ids': ['e'], 'recommendations': [], 'member_ids': ['U1'], 'unknown_member_ids': [], 'blocked_member_ids': [],
            'unresolved_source_ids': [], 'task_scope': {'recommendations_requested': False, 'statement': '只要名单'}, 'non_recommendations': []}


def test_a_reworded_fact_summary_is_filled_by_the_program_and_the_words_kept():
    """R7 G-EX-01: the model rewrote the fixed summary; before .6 the answer was FINAL_TYPED_CONTRACT and incomplete."""
    obs = cohort(); fixed = fact_summary(obs); words = '本轮按门店 9895（北京王府井社区店）圈选，有 1 名短信复核候选。'
    out = through_model_node(MemberAgent, obs, read_only(obs, words))
    assert out['validation_passed'] is True and out['status'] == 'completed' and out['summary'] == fixed and out['model_claim'] == {'summary': words}
    assert through_model_node(MemberAgent, obs, read_only(obs, fixed)).get('model_claim') is None   # copied: nothing kept aside


def test_facts_and_sets_are_still_checked():
    obs = cohort(); wrong = {**read_only(obs, fact_summary(obs)), 'member_ids': ['U2']}
    out = through_model_node(MemberAgent, obs, wrong)
    assert out['validation_passed'] is False and out['status'] == 'incomplete' and out['model_claim']['member_ids'] == ['U2']
    extra = {**read_only(obs, 'x'), 'recommendations_requested': False}   # a field in the wrong place is still refused
    assert through_model_node(MemberAgent, obs, extra)['validation_code'] == 'FINAL_TYPED_CONTRACT'


def test_program_fill_leaves_answers_without_a_fixed_summary_alone():
    obs = [{'name': 'retrieve_knowledge', 'result': {'status': 'ok', 'evidence_id': 'k', 'hits': []}}]; assert fact_summary(obs) is None
    answer = {'status': 'clarification', 'summary': '要发哪种面额？', 'evidence_ids': ['k'], 'recommendations': []}
    assert program_fill(answer, obs) == answer


def test_a_clarification_written_in_summary_asks_in_it():
    """Rerun TYPO-02 r2: STORE_NOT_FOUND, then a good question in summary and no action_reply; before .6 ACTION_REPLY_REQUIRED."""
    obs = [{'name': 'member_cohort', 'args': {'store_id': '上海豫园店'}, 'result': {'status': 'not_found', 'code': 'STORE_NOT_FOUND', 'evidence_id': 'n', 'member_ids': []}}]
    assert fact_summary(obs) is None
    q = '没有找到「上海豫园店」。请确认是不是本账号管辖的 1203 上海豫园邻里店，或给出门店编号。'
    a = ActionMemberAgent.__new__(ActionMemberAgent); a.actions = SimpleNamespace(enabled=lambda: True, specs={})
    r = a.prepare_final({'status': 'clarification', 'summary': q, 'evidence_ids': ['n'], 'recommendations': []}, obs)
    assert r['action_reply'] == q and a.final_check(r, obs) == (True, 'GROUNDED')
    kept = a.prepare_final({'status': 'clarification', 'summary': q, 'action_reply': '别的话', 'evidence_ids': ['n'], 'recommendations': []}, obs)
    assert kept['action_reply'] == '别的话'   # the model's own action_reply is not replaced
    none = ActionMemberAgent.__new__(ActionMemberAgent); none.actions = SimpleNamespace(enabled=lambda: False, specs={})
    assert 'action_reply' not in none.prepare_final({'status': 'clarification', 'summary': q, 'evidence_ids': ['n'], 'recommendations': []}, obs)
