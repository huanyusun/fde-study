"""What one evaluation run was measured on: model, prompt, configuration, code and data, each as a hash.

Two runs are comparable only when the differences between their manifests are the ones the change intended.
The model key is never read; the endpoint is kept as its host only.
"""
import hashlib, json, os
from pathlib import Path
from urllib.parse import urlparse

def sha_bytes(b): return hashlib.sha256(b).hexdigest()

def tree_sha(root, patterns):
    """One hash over the files under root matching the patterns, path and content together, in sorted order.
    CRLF is read as LF, so an editor that switches a file's line endings on Windows does not show up as a change."""
    root = Path(root); h = hashlib.sha256(); n = 0
    for p in sorted({p for pat in patterns for p in root.glob(pat) if p.is_file() and '__pycache__' not in p.parts}):
        h.update(p.relative_to(root).as_posix().encode() + b'\0' + p.read_bytes().replace(b'\r\n', b'\n') + b'\0'); n += 1
    return {'sha256': h.hexdigest(), 'files': n}

MODEL_ENV = ('FDE_MODEL_NAME', 'FDE_MODEL_PROFILE', 'FDE_MODEL_MAX_TOKENS', 'FDE_MODEL_RETRY_MAX_TOKENS', 'FDE_MODEL_TIMEOUT',
             'FDE_MODEL_RETRY_TIMEOUT', 'FDE_MODEL_TOKEN_LIMIT_FIELD', 'FDE_MODEL_CACHE_BYPASS')

def manifest(engine, home, outputs, sets_dir, label):
    engine, home = Path(engine), Path(home)
    binding = json.loads((home / 'security-binding.json').read_text()) if (home / 'security-binding.json').exists() else {}
    prompts = sorted({o.get('prompt_sha256') for o in outputs if o.get('prompt_sha256')})
    # What was actually sent (all system messages after the account note and the policy hooks; W06 and later), per request
    sent = sorted({h for o in outputs for h in (o.get('prompt_sent_sha256') or [])})
    data = sorted({o.get('data_snapshot_sha256') for o in outputs if o.get('data_snapshot_sha256')})
    config = {k: os.environ.get(k) for k in MODEL_ENV}; config['FDE_MODEL_URL_HOST'] = urlparse(os.environ.get('FDE_MODEL_URL', '')).hostname
    modes = sorted({o.get('model_mode') for o in outputs})
    return {
        'label': label,
        'model': {'modes': modes, 'names': sorted({str(o.get('model_name')) for o in outputs})},
        'prompt': {'agent_prompt_sha256': prompts, 'sent_system_sha256': sent},
        'config': {**config, 'sha256': sha_bytes(json.dumps(config, sort_keys=True).encode())},
        'code': {'product': tree_sha(engine, ['platform/**/*.py', 'product/*']), 'customer': tree_sha(engine, ['customer/**/*']),
                 'evals': tree_sha(engine, ['evals/w07/*.py'])},
        'security_policy': {'sha256': binding.get('files', {}).get(binding.get('policy_file', ''))},
        'data': {'data_snapshot_sha256': data},
        'cases': tree_sha(sets_dir, ['*.jsonl']),
    }

def differences(a, b, prefix=''):
    """Dotted paths whose values differ between two manifests (label excluded)."""
    out = []
    for k in sorted(set(a) | set(b)):
        if k == 'label': continue
        x, y = a.get(k), b.get(k); path = prefix + k
        if isinstance(x, dict) and isinstance(y, dict): out += differences(x, y, path + '.')
        elif x != y: out.append(path)
    return out
