"""Promptfoo assertion entry for both W07 checks and W08 action checks."""
import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07.assertions import ORACLE_TYPES
from w07.harness import run_error
from w07.oracle import Oracle
from w08.assertions import check


@lru_cache(maxsize=1)
def oracle_for(home):
    return Oracle(home)


def get_assert(output, context):
    data = json.loads(output) if isinstance(output, str) else output
    spec = context['config']
    # The provider records the home in a separate prepared receipt; Promptfoo passes the
    # selected provider config to assertions as context.provider.config.
    oracle = None
    if spec['type'] in ORACLE_TYPES:
        provider = context.get('provider') or {}
        config = provider.get('config') or {}
        prepared = config.get('prepared')
        if not prepared:
            import os
            home = os.environ['FDE_W08_HOME']
        else:
            home = json.loads(Path(prepared).read_text())['home']
        oracle = oracle_for(home)
    result = check(data, spec, oracle)
    error = run_error(data)
    passed = error is None and result['pass']
    return {'pass': passed, 'score': float(passed),
            'reason': ('运行出错：' + error + '；' if error else '') + result['reason']}
