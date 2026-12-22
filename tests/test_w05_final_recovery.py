"""validate_final: a recoverable input error that a later cited ok call of the same tool replaced no longer blocks completed
(author 2026-11-08, only on main). Denials, unreplaced errors and uncited replacements still do."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'platform'))
from fde_product.w05.integration import validate_final

def obs(name, status, code=None, eid=None, **extra):
    r = {'status': status, 'evidence_id': eid}
    if code: r['code'] = code
    r.update(extra)
    return {'name': name, 'args': {}, 'result': r}

def answer(cites, status='completed'):
    return {'status': status, 'evidence_ids': cites, 'recommendations': []}

DETAIL_OK = obs('get_member', 'ok', eid='OK')

def test_input_error_replaced_by_a_cited_ok_call_can_complete():
    o = [obs('get_member', 'error', 'INVALID_ARGUMENTS', 'BAD'), DETAIL_OK]
    assert validate_final(answer(['OK']), o) == (True, 'GROUNDED')
    assert validate_final(answer(['BAD', 'OK']), o) == (True, 'GROUNDED')

def test_input_error_not_replaced_still_blocks():
    o = [DETAIL_OK, obs('get_member', 'error', 'INVALID_ARGUMENTS', 'BAD')]       # the failure came after the success
    assert validate_final(answer(['OK', 'BAD']), o) == (False, 'PARTIAL_RESULT_CANNOT_COMPLETE')
    o = [obs('get_member', 'error', 'INVALID_ARGUMENTS', 'BAD'), obs('member_relations', 'ok', eid='OK')]   # another tool
    assert validate_final(answer(['BAD', 'OK']), o) == (False, 'PARTIAL_RESULT_CANNOT_COMPLETE')

def test_a_denial_followed_by_success_still_blocks():
    for code in ('SCOPE_DENIED', 'TOOL_DENIED', 'STORE_NAME_AMBIGUOUS', 'MEMBER_DATA_UNAVAILABLE'):
        o = [obs('get_member', 'error', code, 'BAD'), DETAIL_OK]
        assert validate_final(answer(['BAD', 'OK']), o) == (False, 'PARTIAL_RESULT_CANNOT_COMPLETE'), code

def test_a_replacement_the_answer_does_not_cite_does_not_count():
    o = [obs('get_member', 'error', 'INVALID_ARGUMENTS', 'BAD'), DETAIL_OK]
    assert validate_final(answer(['BAD']), o) == (False, 'PARTIAL_RESULT_CANNOT_COMPLETE')

def test_incomplete_answers_are_unchanged():
    o = [obs('get_member', 'error', 'INVALID_ARGUMENTS', 'BAD'), DETAIL_OK]
    assert validate_final(answer(['OK'], 'incomplete'), o) == (True, 'GROUNDED')
