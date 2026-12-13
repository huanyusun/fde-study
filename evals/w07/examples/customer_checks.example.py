"""Example customer-specific judge for W07 cases; copy to customer/w07/checks.py and write your own.

Each function takes (output, spec, oracle) and returns (passed, reason). Expected values come from the data through
the oracle (a direct tool call as an account), never from the Agent under test.
"""

def recommendations_within_cohort(output, spec, oracle):
    """Every recommended member is in the cohort the program computes for the same request."""
    allowed = set(oracle.value(spec['program']) or [])
    recommended = [r.get('member_id') for r in (output.get('final_answer') or {}).get('recommendations') or []]
    outside = sorted(set(recommended) - allowed)
    return not outside, f"建议 {len(recommended)} 人，不在程序算出的名单里 {len(outside)} 人 {outside[:5]}"
