"""W09 release switch, rollback and one-click stop. No model request.

A release is four parts that move together: code (customer/w08 connectors and confirmation, customer/w09), config
(customer/w08/limits.yaml), prompt (customer/w07/prompt.md) and data (the reconciliation record of the W05 prepared snapshot
the home is bound to). snapshot copies them into releases/<version>/ with the SHA-256 of every file; switch puts all four of
a release back; check says whether what is in place is one release, unmixed.

Config format: limits.yaml may say config_format: N at the top (no key = 1). The code says which formats it reads with
CONFIG_FORMATS = (1, 2) in customer/w08/connectors.py (no constant = (1,)). switch refuses a release whose code cannot read
its own config; switch --only code does it anyway (the counterexample) and check then reports CONFIG_FORMAT_UNREADABLE.
"""
import ast, hashlib, json, shutil, time
from pathlib import Path

PARTS = {'code': ['customer/w08/connectors.py', 'customer/w08/confirmation.py', 'customer/w09'], 'config': ['customer/w08/limits.yaml'],
         'prompt': ['customer/w07/prompt.md'], 'data': ['work/w05-prepared/reconciliation.json']}


class ReleaseError(Exception):
    def __init__(self, code, detail=''): self.code, self.detail = code, detail; super().__init__(f'{code}：{detail}' if detail else code)


def _stamp(): return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def _files(root, part):
    out = {}
    for rel in PARTS[part]:
        p = root / rel
        for f in ([p] if p.is_file() else sorted(p.rglob('*')) if p.is_dir() else []):
            if f.is_file() and '__pycache__' not in f.parts: out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def config_format(limits_file):
    import yaml
    try: data = yaml.safe_load(Path(limits_file).read_text(encoding='utf-8')) or {}
    except (OSError, yaml.YAMLError): return None
    return int(data.get('config_format', 1)) if isinstance(data, dict) else None


def code_reads(connectors_file):
    """CONFIG_FORMATS from the connectors source, read without importing it."""
    try: tree = ast.parse(Path(connectors_file).read_text(encoding='utf-8'))
    except (OSError, SyntaxError): return [1]
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'CONFIG_FORMATS' for t in node.targets):
            v = ast.literal_eval(node.value); return [int(x) for x in (v if isinstance(v, (list, tuple)) else [v])]
    return [1]


class Releases:
    def __init__(self, root):
        self.root = Path(root).resolve(); self.dir = self.root / 'releases'
    def meta(self, version):
        p = self.dir / version / 'release.json'
        if not p.is_file(): raise ReleaseError('RELEASE_UNKNOWN', version)
        return json.loads(p.read_text(encoding='utf-8'))
    def active(self):
        p = self.dir / 'ACTIVE.json'; return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None

    def snapshot(self, version):
        d = self.dir / version
        if d.exists(): raise ReleaseError('RELEASE_EXISTS', version)
        missing = [rel for rels in PARTS.values() for rel in rels if not (self.root / rel).exists() and rel != 'customer/w09']
        if missing: raise ReleaseError('RELEASE_PART_MISSING', '、'.join(missing))
        for part, rels in PARTS.items():
            for rel in rels:
                src = self.root / rel
                if src.is_dir(): shutil.copytree(src, d / part / rel, ignore=shutil.ignore_patterns('__pycache__'))
                elif src.is_file(): (d / part / rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, d / part / rel)
        meta = {'version': version, 'at': _stamp(), 'config_format': config_format(self.root / PARTS['config'][0]),
                'code_reads_config': code_reads(self.root / PARTS['code'][0]), 'parts': {p: _files(self.root, p) for p in PARTS}}
        (d / 'release.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        return {'snapshot': version, 'config_format': meta['config_format'], 'code_reads_config': meta['code_reads_config'], 'files': {p: len(x) for p, x in meta['parts'].items()}}

    def switch(self, version, only=None):
        meta = self.meta(version); cur = self.active(); parts = [only] if only else list(PARTS)
        if only and only not in PARTS: raise ReleaseError('PART_UNKNOWN', only)
        if not only and meta['config_format'] not in meta['code_reads_config']:
            raise ReleaseError('BUNDLE_INCONSISTENT', f"{version} 的代码读配置格式 {meta['code_reads_config']}，它的配置是格式 {meta['config_format']}")
        for part in parts:
            for rel in PARTS[part]:
                src, dst = self.dir / version / part / rel, self.root / rel
                if dst.is_dir(): shutil.rmtree(dst)
                elif dst.is_file() and not src.exists(): dst.unlink()
                if src.is_dir(): shutil.copytree(src, dst)
                elif src.is_file(): dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, dst)
        state = {'active': {**((cur or {}).get('active') or {}), **{p: version for p in parts}}, 'previous': (cur or {}).get('active'), 'at': _stamp()}
        (self.dir / 'ACTIVE.json').write_text(json.dumps(state, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        return {'switched': True, 'parts': parts, 'active': state['active']}

    def check(self):
        cur = self.active()
        if not cur: return {'consistent': False, 'active': None, 'problems': [{'code': 'NO_ACTIVE_RELEASE', 'detail': '还没有 switch 过任何版本'}]}
        problems = []
        if len(set(cur['active'].values())) > 1 or set(cur['active']) != set(PARTS):
            problems.append({'code': 'MIXED_VERSIONS', 'detail': cur['active']})
        code_meta = self.meta(cur['active'].get('code')); cfg_fmt = config_format(self.root / PARTS['config'][0])
        if cfg_fmt not in code_meta['code_reads_config']:
            problems.append({'code': 'CONFIG_FORMAT_UNREADABLE', 'detail': f"代码 {code_meta['version']} 读配置格式 {code_meta['code_reads_config']}，现在的配置是格式 {cfg_fmt}"})
        for part, v in cur['active'].items():
            if _files(self.root, part) != self.meta(v)['parts'][part]: problems.append({'code': 'FILES_DIFFER', 'detail': f'{part} 和发布记录 {v} 不一致'})
        return {'consistent': not problems, 'active': cur['active'], 'problems': problems}


def stop_file(home, file=None): return Path(file) if file else Path(home) / 'STOP.json'


def stop(home, reason='一键停止', file=None):
    f = stop_file(home, file); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({'stopped': True, 'at': _stamp(), 'reason': reason}, ensure_ascii=False) + '\n', encoding='utf-8')
    return {'stopped': True, 'file': str(f)}


def resume(home, file=None):
    f = stop_file(home, file); existed = f.is_file(); f.unlink(missing_ok=True)
    return {'stopped': False, 'file': str(f), 'was_stopped': existed}
