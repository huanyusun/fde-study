#!/usr/bin/env python3
"""W09 commands. None of them sends a model request. Run from the engine root: python tools/w09.py ...

  check [--artifacts artifacts/w09] [--checklist FILE]   check the eight W09 artifacts and their cross-file links
  cost --trace artifacts/w09/trace_sample.jsonl --run NEW_DIR/run/run.json [--inputs customer/w09/cost_inputs.yaml] [--out artifacts/w09/cost_report.json]
                                                        write cost_report.json: the cost of one task completed to standard
                                                        (all runs' cost / passed runs of the same evaluation), counts and tokens
                                                        from the trace, your estimates from cost_inputs.yaml (each with its basis)
  release snapshot VERSION                              record code, config, prompt and data in use as release VERSION
  release switch VERSION [--only code|config|prompt|data]   put release VERSION in place (all four parts unless --only)
  release check                                         is what is in place one release, and can its code read its config?
  stop --home HOME [--reason TEXT] [--file FILE]        one-click stop: no action is proposed or executed until resume
  resume --home HOME [--file FILE]
  data freeze --prepared DIR --home HOME --out FILE     record the data version in use and what the program expects of it
  data prepare --raw DIR --out NEW_DIR                  regenerate a W05 prepared snapshot from raw files (about 10 minutes)
  data check --prepared DIR                             does a candidate snapshot give the values the program expects?
  data switch --prepared DIR --home NEW_HOME            bind a checked candidate into a new home and make it active
  data rollback                                         make the previous data version active again (nothing regenerated)
  data active                                           print the data version in use
  sso serve --data DIR [--port 8790]                    run the simulated Qinghe sign-on (localhost only)
  sso public-key --data DIR --out customer/w09/sso_public_key.pem   export the public key for deploy.yaml
  sso issue --data DIR --employee-no NO [--expired] [--wrong-key] [--position CODE] [--out FILE]   a credential for tests
  sso revoke --data DIR --jti ID                        take a credential back (the page notices within 30 seconds)
  sso probe --data DIR --home HOME [--out artifacts/w09/login_checks.json]   valid, expired, wrong-key and unmapped
                                                        credentials through the page's verification and your mapping

The stop file is HOME/STOP.json unless FDE_STOP_FILE names another; the runtime reads the same place before every proposal and
again before sending a confirmed draft.
"""
import argparse, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'platform'))


def say(v, ok=True):
    print(json.dumps(v, ensure_ascii=False, indent=1)); return 0 if ok else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog='tools/w09.py'); sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check'); c.add_argument('--artifacts', default='artifacts/w09'); c.add_argument('--checklist')
    r = sub.add_parser('release'); r.add_argument('action', choices=['snapshot', 'switch', 'check']); r.add_argument('version', nargs='?'); r.add_argument('--only')
    for name in ('stop', 'resume'):
        s = sub.add_parser(name); s.add_argument('--home', required=True); s.add_argument('--file', default=os.environ.get('FDE_STOP_FILE'))
        if name == 'stop': s.add_argument('--reason', default='一键停止')
    co = sub.add_parser('cost'); co.add_argument('--trace', required=True); co.add_argument('--run', required=True); co.add_argument('--inputs', default='customer/w09/cost_inputs.yaml')
    co.add_argument('--out', default='artifacts/w09/cost_report.json')
    so = sub.add_parser('sso', add_help=False); so.add_argument('rest', nargs=argparse.REMAINDER)
    d = sub.add_parser('data'); d.add_argument('action', choices=['freeze', 'prepare', 'check', 'switch', 'rollback', 'active'])
    for opt in ('--prepared', '--home', '--out', '--raw'): d.add_argument(opt)
    a = p.parse_args(argv)
    if a.cmd == 'sso':
        if a.rest[:1] == ['probe']:
            q = argparse.ArgumentParser(prog='tools/w09.py sso probe'); q.add_argument('--data', required=True); q.add_argument('--home', required=True)
            q.add_argument('--out', default=str(ROOT / 'artifacts/w09/login_checks.json')); b = q.parse_args(a.rest[1:])
            from fde_product.w09.login import probe
            res = probe(ROOT, b.home, b.data, b.out); return say(res, all(c['accepted'] == (c['case'] == 'valid') for c in res['checks']))
        from fde_product.w09 import sso_mock
        return sso_mock.main(a.rest)
    if a.cmd == 'check':
        from fde_product.w09.checker import check
        res = check(ROOT / a.artifacts if not Path(a.artifacts).is_absolute() else a.artifacts, checklist=a.checklist); return say(res, res['passed'])
    if a.cmd == 'cost':
        from fde_product.w09.cost import report, CostError
        at = lambda p: Path(p) if Path(p).is_absolute() else ROOT / p
        try: res = report(at(a.trace), at(a.inputs), at(a.run))
        except CostError as e: return say({'ok': False, 'code': e.code, 'detail': e.detail}, False)
        out = at(a.out); out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        return say({'ok': True, 'out': str(out), 'runs': res['quality']['runs'], 'passed': res['quality']['passed'],
                    'per_passed_task': {k: res['per_passed_task'][k] for k in ('model_cost', 'total')}, 'not_included': [x['item'] for x in res['not_included']]})
    if a.cmd == 'release':
        from fde_product.w09.release import Releases, ReleaseError
        rel = Releases(ROOT)
        try:
            if a.action == 'check': res = rel.check(); return say(res, res['consistent'])
            if not a.version: raise ReleaseError('VERSION_REQUIRED')
            return say(rel.snapshot(a.version) if a.action == 'snapshot' else rel.switch(a.version, a.only))
        except ReleaseError as e: return say({'ok': False, 'code': e.code, 'detail': e.detail}, False)
    if a.cmd in ('stop', 'resume'):
        from fde_product.w09 import release
        return say(release.stop(a.home, a.reason, a.file) if a.cmd == 'stop' else release.resume(a.home, a.file))
    from fde_product.w09 import etl
    need = {'freeze': ('prepared', 'home', 'out'), 'prepare': ('raw', 'out'), 'check': ('prepared',), 'switch': ('prepared', 'home'), 'rollback': (), 'active': ()}[a.action]
    missing = [n for n in need if not getattr(a, n)]
    if missing: return say({'ok': False, 'code': 'ARGUMENT_REQUIRED', 'detail': '、'.join('--' + n for n in missing)}, False)
    try:
        if a.action == 'freeze': return say(etl.freeze(a.prepared, a.home, a.out))
        if a.action == 'prepare': return say(etl.prepare(a.raw, a.out))
        if a.action == 'check': res = etl.check(a.prepared); return say(res, res['passed'])
        if a.action == 'switch': return say(etl.switch(a.prepared, a.home))
        if a.action == 'rollback': return say(etl.rollback())
        return say(etl.active())
    except etl.DataError as e: return say({'ok': False, 'code': e.code, 'detail': e.detail}, False)


if __name__ == '__main__': sys.exit(main())
