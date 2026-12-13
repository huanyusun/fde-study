"""Expected values computed by program from the Qinghe data, independent of the Agent under test.

A program spec calls one member tool directly as an account, through the same SecureMemberService the Agent uses
(so the expected value respects the account's scope), and reads one field:
  {"account": "hq-ops-01", "tool": "member_cohort", "args": {...}, "field": "member_ids", "reduce": "count|sum|first"}
"reduce" applies to a list field (sum of a key with "key"). Results are cached per spec within one process.
"""
import json
from pathlib import Path
from .assertions import dig

class Oracle:
    def __init__(self, home):
        from fde_product.w06.runtime import SecureMemberService
        self.service = SecureMemberService(Path(home) / 'member-binding.json'); self.cache = {}

    def result(self, spec):
        key = json.dumps([spec['account'], spec['tool'], spec['args']], sort_keys=True, ensure_ascii=False)
        if key not in self.cache: self.cache[key] = self.service.call_as(spec['account'], spec['tool'], spec['args'])[0]
        return self.cache[key]

    def value(self, spec):
        value = dig(self.result(spec), spec['field'])
        how = spec.get('reduce')
        if how == 'count': return len(value or [])
        if how == 'sum': return sum(dig(x, spec['key']) or 0 for x in value or [])
        if how == 'first': return (value or [None])[0]
        return value
