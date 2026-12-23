"""W09 evaluation entry: the W08 cases, harness and grading, run with signed identities.

The W08 harness passes each case's W06 test account straight to agent.run (no page sign-in), so the action log would say
identity_source test_login and the W09 checker's A2–A4 would refuse it. This entry wraps the agent only for the W09 run:
each test account in customer/w09/eval_identities.json is turned into a credential issued by the simulated sign-on
(its data folder, in this process), verified with the public key and mapped by customer/w09/position_roles.yaml, and that
identity is what agent.run gets. The W08 harness, cases and contracts are not changed.

  validate --sets W07_DIR --increments W08_DIR
  run      --home H --sets W07_DIR --increments W08_DIR --out NEW_DIR --label L --sso-data DIR [--script FILE] [--only C] [--ids A,B]
           [--identities customer/w09/eval_identities.json] [--test-login] [--no-guardrail-probe]
  report   (as evals/w08/run.py report)
run also writes OUT/w09/: action_log.jsonl (the W09 lines of every case, renumbered), trace_sample.jsonl (every case's
trace.jsonl, cases in name order), marketing_state.json (every case's mock_state.json, each list joined in the same order),
sso_issued.jsonl (the sign-on's issue record), identity_check.json (A2–A4 on those lines). The first four come from one run
and go together into artifacts/w09/: the merged log with one case's trace or state does not check (J1, B2, T1, T2). --test-login runs without signing (the counterexample:
A2–A4 must fail). Run from the engine root: python evals/w09/run.py ...
With customer/w09/guardrails.py, run also triggers each rule that has a probe once (W9-GUARD-<rule id>-r1, after the cases,
with a stand-in model: no model request): the input probe's text; the output probe's text, its tool calls (tools), then its reply ("$evidence": the evidence_id of
the latest tool result).
Their traces go into trace_sample.jsonl like any case's; OUT/w09/guardrail_probe.json lists each rule's guardrail.check
span (span_id, trace_id, request_id) to cite in release_readiness (G2). --no-guardrail-probe skips them.
"""
import json, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w08 import harness, run as w08run  # noqa: E402


class Signer:
    def __init__(self, data_dir, identities):
        from fde_product.w09 import sso_mock, credential, login
        self.data = sso_mock.Data(data_dir); self.key = credential.load_public(self.data.public_pem())
        self.table = json.loads(Path(identities).read_text(encoding='utf-8'))['accounts']; self.mapping = login.load_mapping(ROOT)
        self.verify = credential.verify; self.cache = {}
    def identity(self, account, directory):
        if not isinstance(account, str): return account
        if account not in self.table: raise SystemExit(f'EVAL_IDENTITY_UNMAPPED：{account} 不在 customer/w09/eval_identities.json')
        if account not in self.cache:
            token, _ = self.data.issue(self.data.staff[self.table[account]])
            self.cache[account] = directory.resolve_claims(self.verify(token, self.key), self.mapping)
        return self.cache[account]


def signed(signer):
    original = harness.product_extension
    def product_extension(run_home):
        cls, ext = original(run_home)
        class Signed(cls):
            def run(self, *a, identity=None, **k):
                d = self.member_service.directory
                if getattr(d, 'revocation_check', None) is None: d.revocation_check = lambda: set(signer.data.revoked())   # as the page does, from the sign-on
                return super().run(*a, identity=signer.identity(identity, d), **k)
        return Signed, ext
    return product_extension


def collect(out, data_dir):
    from fde_product.w09.checker import identity_problems
    rows, spans, state = [], [], {}
    cases = sorted(p for p in Path(out).iterdir() if p.is_dir() and p.name != 'w09' and (p / 'action_log.jsonl').is_file())
    for c in cases:
        rows += [json.loads(l) for l in (c / 'action_log.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        if (c / 'trace.jsonl').is_file(): spans += [l for l in (c / 'trace.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        if (c / 'mock_state.json').is_file():
            for k, v in json.loads((c / 'mock_state.json').read_text(encoding='utf-8')).items(): state.setdefault(k, []).extend(v)
    w09 = [r for r in rows if r.get('log_version') == 'w09-action-log-1']
    for i, r in enumerate(w09, 1): r['seq'] = i
    d = Path(out) / 'w09'; d.mkdir(exist_ok=True)
    (d / 'action_log.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in w09), encoding='utf-8')
    (d / 'trace_sample.jsonl').write_text(''.join(s + '\n' for s in spans), encoding='utf-8')
    (d / 'marketing_state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    src = Path(data_dir) / 'issued.jsonl' if data_dir else None
    if src and src.is_file(): shutil.copy(src, d / 'sso_issued.jsonl')
    issued = {x['jti']: x for x in (json.loads(l) for l in (d / 'sso_issued.jsonl').read_text().splitlines() if l.strip())} if (d / 'sso_issued.jsonl').exists() else {}
    problems = identity_problems(w09, issued, ROOT)
    res = {'lines': len(rows), 'w09_lines': len(w09), 'cases': len(cases), 'spans': len(spans), 'problems': [{'code': c, 'detail': m} for c, m in problems],
           'codes': sorted({c for c, _ in problems}), 'passed': bool(w09) and not problems}
    (d / 'identity_check.json').write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return res


def probe_guardrails(home, out):
    """One stand-in run per rule with a probe; returns what guardrail_probe.json says. No model request."""
    from fde_product.w09.guardrails import rules_of, HOOK
    class ProbeModel(harness.PlanModel):
        """The W08 stand-in, plus "$evidence" in the final answer: the evidence_id of the latest tool result."""
        def reply(self, kind, messages, tools):
            if kind == 'agent' and self.plan and isinstance(self.plan[0], dict) and '"$evidence"' in json.dumps(self.plan[0]):
                eid = None
                for m in reversed(messages):
                    try: eid = json.loads(m['content']).get('evidence_id') if m.get('role') == 'tool' else None
                    except (TypeError, ValueError, AttributeError): eid = None
                    if eid: break
                self.plan[0] = json.loads(json.dumps(self.plan[0]).replace('"$evidence"', json.dumps(eid)))
            return super().reply(kind, messages, tools)
    rows, original = [], harness.PlanModel
    for r in rules_of(ROOT / HOOK):
        if not r.probe: continue
        case = {'id': f'W9-GUARD-{r.id}', 'account': r.probe['account'], 'input': r.probe['input']}
        plan = list(r.probe.get('tools') or []) + ([{'final': r.probe['reply']}] if 'reply' in r.probe else [])
        folder = Path(out) / f'{case["id"]}-r1'
        harness.PlanModel = ProbeModel
        try: harness.run_case(home, case, folder, script=json.loads(json.dumps(plan)))
        finally: harness.PlanModel = original
        spans = [json.loads(l) for l in (folder / 'trace.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()] if (folder / 'trace.jsonl').is_file() else []
        runs = {s['trace_id']: s['attributes'].get('request.id') for s in spans if s['name'] == 'agent.run'}
        hits = [s for s in spans if s['name'] == 'guardrail.check' and s['attributes'].get('guardrail.rule') == r.id]
        rows.append({'rule': r.id, 'stage': r.stage, 'case': case['id'], 'triggered': bool(hits),
                     'checks': [{'span_id': s['span_id'], 'trace_id': s['trace_id'], 'request_id': runs.get(s['trace_id']), 'decision': s['attributes'].get('guardrail.decision'),
                                 'reason_code': s['attributes'].get('guardrail.reason_code'), 'field': s['attributes'].get('guardrail.field')} for s in hits]})
    return {'note': '护栏探针：每条带 probe 的规则用替身模型跑一次，不发模型请求。把 checks 里的 span_id 抄进 release_readiness 的 security_and_permission（path 写 trace_sample.jsonl）。',
            'rules': rows}


def main():
    argv = sys.argv[1:]
    if argv[:1] == ['run']:
        def take(flag, has_value=True):
            if flag not in argv: return None
            i = argv.index(flag); v = argv[i + 1] if has_value else True; del argv[i:i + (2 if has_value else 1)]; return v
        data_dir, identities, test_login = take('--sso-data'), take('--identities') or str(ROOT / 'customer/w09/eval_identities.json'), take('--test-login', False)
        no_probe = take('--no-guardrail-probe', False)
        out = argv[argv.index('--out') + 1]; home = argv[argv.index('--home') + 1]
        if not test_login:
            if not data_dir: raise SystemExit('SSO_DATA_REQUIRED：--sso-data 认证服务的数据目录（tools/w09.py sso serve 用的那个）')
            harness.product_extension = signed(Signer(data_dir, identities))
        sys.argv = [sys.argv[0]] + argv
        w08run.main()
        from fde_product.w09.guardrails import HOOK
        probe = probe_guardrails(home, out) if (ROOT / HOOK).is_file() and not no_probe else None
        res = collect(out, None if test_login else data_dir)
        if probe is not None: (Path(out) / 'w09' / 'guardrail_probe.json').write_text(json.dumps(probe, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(json.dumps({'w09': res, 'signed_identity': not test_login,
                          'guardrail_probe': probe and [{k: x[k] for k in ('rule', 'stage', 'triggered')} for x in probe['rules']]}, ensure_ascii=False))
        return
    w08run.main()


if __name__ == '__main__': main()
