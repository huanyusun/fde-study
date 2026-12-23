"""W09 data version switch: regenerate the W05 prepared snapshot, check it against what the program expects, switch only when
the check passes, and switch back. No model request. Students do not write ETL here; they run the switch and the check.

A data version is a prepared W05 snapshot (tools/w05.py prepare). The check binds a candidate into a scratch home (W05, W06,
W08 bind, as for any home) and computes every program expectation of the W07 three sets (evals/w07 cases and oracle); it
passes when every value equals the frozen values of the version in use. Snapshots are large (about 430 MB, about 10 minutes
to regenerate), so prepare writes a fresh directory and never overwrites one.

A W05 home is bound once (a second bind refuses), so a data version in use is a pair (prepared snapshot, home bound to it).
switch binds the candidate into a new home and makes that pair active; rollback makes the previous pair active again without
binding anything, so going back takes no regeneration. The service is started on the active home (data active --home).

State: work/w09/data-active.json  {'active': {'prepared', 'home'}, 'previous': ..., 'frozen': <frozen values file>, 'checks': [...]}.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STATE = 'work/w09/data-active.json'


class DataError(Exception):
    def __init__(self, code, detail=''): self.code, self.detail = code, detail; super().__init__(f'{code}：{detail}' if detail else code)


def _py(*args, cwd=ROOT):
    env = {k: v for k, v in os.environ.items() if not k.startswith('FDE_MODEL_')}
    r = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode: raise DataError('STEP_FAILED', f"{' '.join(map(str, args[:2]))}：{(r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout).strip() else r.returncode}")
    return r.stdout


def _state(root):
    p = root / STATE; return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None


def _save(root, state):
    p = root / STATE; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def prepare(raw, out, root=ROOT, w04_cleaned='artifacts/w04/cleaned', library='artifacts/w05/library', code='customer/w05/solution.py'):
    out = Path(out)
    if out.exists(): raise DataError('NEW_OUTPUT_REQUIRED', str(out))
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump({'raw': str(raw), 'w04_cleaned': w04_cleaned, 'library': library, 'code': code}, f)
    try: _py('tools/w05.py', 'prepare', '--input', f.name, '--output', out, cwd=root)
    finally: os.unlink(f.name)
    return {'prepared': str(out)}


def bind_home(prepared, home, root=ROOT):
    """W05, W06 and W08 bind of a home to one prepared snapshot."""
    home = Path(home); home.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='w09-bind-'))
    (tmp / 'in.json').write_text(json.dumps({'prepared': str(prepared), 'home': str(home), 'customer_code': 'customer/w05/solution.py'}), encoding='utf-8')
    try: _py('tools/w05.py', 'bind', '--input', tmp / 'in.json', '--output', tmp / 'out.json', cwd=root)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    _py('tools/w06.py', 'bind', '--home', home, cwd=root)
    if (root / 'customer/w08/connectors.py').is_file(): _py('tools/w08.py', 'bind', '--home', home, cwd=root)
    return home


def expectations(home, root=ROOT, sets='artifacts/w07'):
    """Every program expectation of the three sets, computed on a bound home: {'<case>#<n>:<type>': value}."""
    sys.path[:0] = [str(root / 'platform'), str(root / 'evals')]
    from w07 import cases as lib
    from w07.oracle import Oracle
    found, errors = lib.load_sets(str(root / sets), lib.accounts_of(root))
    if errors: raise DataError('CASES_INVALID', str(errors)[:300])
    oracle, values = Oracle(str(home)), {}
    for cs in found.values():
        for c in cs:
            for i, s in enumerate(c['assert']):
                if 'program' in s: values[f"{c['id']}#{i}:{s['type']}"] = oracle.value(s['program'])
    return values


def freeze(prepared, home, out, root=ROOT):
    """Record the version in use: the prepared snapshot and the home already bound to it; its expectations go to out."""
    out = Path(out)
    if out.exists(): raise DataError('NEW_OUTPUT_REQUIRED', str(out))
    if not (Path(home) / 'member-binding.json').is_file(): raise DataError('HOME_NOT_BOUND', str(home))
    values = expectations(home, root); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(values, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    active = {'prepared': str(prepared), 'home': str(home)}
    _save(root, {'active': active, 'previous': None, 'frozen': str(out), 'checks': [], 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z')})
    return {'active': active, 'values': len(values)}


def check(candidate, root=ROOT):
    st = _state(root)
    if not st: raise DataError('NO_ACTIVE_DATA', '先用 data freeze 记下现在用的数据版本')
    frozen = json.loads(Path(st['frozen']).read_text(encoding='utf-8'))
    scratch = Path(tempfile.mkdtemp(prefix='w09-data-'))
    try: values = expectations(bind_home(candidate, scratch / 'home', root), root)
    finally: shutil.rmtree(scratch, ignore_errors=True)
    differing = sorted(k for k in set(values) | set(frozen) if values.get(k) != frozen.get(k))
    rec = {'candidate': str(candidate), 'passed': not differing, 'values': len(values), 'differing': differing, 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    st['checks'] = (st.get('checks') or []) + [rec]; _save(root, st)
    return rec


def switch(candidate, home, root=ROOT):
    """Bind a new home to candidate and make the pair active. Refused unless the last check of this candidate passed."""
    st = _state(root)
    if not st: raise DataError('NO_ACTIVE_DATA', '先用 data freeze 记下现在用的数据版本')
    last = next((c for c in reversed(st.get('checks') or []) if c['candidate'] == str(candidate)), None)
    if not last or not last['passed']: raise DataError('CHECK_NOT_PASSED', f"{candidate} 没有通过检查，不切换；现在用的仍是 {st['active']['prepared']}")
    if Path(home).exists(): raise DataError('NEW_HOME_REQUIRED', str(home))
    bind_home(candidate, home, root)
    st.update(previous=st['active'], active={'prepared': str(candidate), 'home': str(home)}, at=time.strftime('%Y-%m-%dT%H:%M:%S%z')); _save(root, st)
    return {'switched': True, 'active': st['active'], 'previous': st['previous']}


def rollback(root=ROOT):
    """Make the previous pair active again. Nothing is regenerated or bound."""
    st = _state(root)
    if not st or not st.get('previous'): raise DataError('NO_PREVIOUS_DATA', '没有可以切回的上一版数据')
    if not (Path(st['previous']['home']) / 'member-binding.json').is_file(): raise DataError('PREVIOUS_HOME_MISSING', st['previous']['home'])
    st.update(active=st['previous'], previous=st['active'], at=time.strftime('%Y-%m-%dT%H:%M:%S%z')); _save(root, st)
    return {'rolled_back': True, 'active': st['active']}


def active(root=ROOT):
    st = _state(root)
    if not st: raise DataError('NO_ACTIVE_DATA', '先用 data freeze 记下现在用的数据版本')
    return {'active': st['active'], 'previous': st.get('previous')}
