#!/usr/bin/env python3
"""W10 commands. None of them sends a model request. Run from the engine root: python tools/w10.py ...

  check --package V3_DIR [--artifacts artifacts/w10] [--catalog W03_CATALOG.json]
        self-check of attribution_result.json and attribution_checks.json: the contracts and the writing only. Nothing is
        compared with the standard result; those items are listed as not judged (批改时由课程方判), never as passed.
        Exit 0 when every item judged passes.
  check --practice [PRACTICE_DIR] [--artifacts artifacts/w10]
        on the practice package (练习数据包, default examples/w10_practice): the same self-check against its v3/, then each
        step compared with answers/steps.json; says which step first differs and by how much. Exit 0 when every step matches.
  check --standard STANDARD.json [--artifacts artifacts/w10]      course team: the full check against the standard
  reconcile --package V3_DIR      the v3 package's reconciliation (same as reconcile.py in the package)
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'platform'))


def main(argv=None):
    p = argparse.ArgumentParser(description='W10 commands (no model request)'); sub = p.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check'); c.add_argument('--artifacts', default='artifacts/w10'); c.add_argument('--package'); c.add_argument('--standard'); c.add_argument('--catalog')
    c.add_argument('--practice', nargs='?', const=str(ROOT / 'examples/w10_practice'), help='练习数据包目录（默认 examples/w10_practice）')
    r = sub.add_parser('reconcile'); r.add_argument('--package', required=True)
    a = p.parse_args(argv)
    if a.command == 'check':
        from fde_product.w10.checker import check, practice_check, self_check
        if a.practice: out = practice_check(a.artifacts, a.practice, catalog=a.catalog); print(out['notice'])
        elif a.standard: out = check(a.artifacts, a.standard, catalog=a.catalog)
        elif a.package: out = self_check(a.artifacts, a.package, catalog=a.catalog); print(out['notice'])
        else: p.error('check 要给 --package（自查）、--practice（练习数据包）或 --standard（课程方）')
        print(json.dumps(out, ensure_ascii=False, indent=1)); return 0 if out['passed'] else 1
    from fde_product.w10.reconcile import reconcile
    out = reconcile(a.package); print(json.dumps(out, ensure_ascii=False, indent=1)); return 0 if out['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
