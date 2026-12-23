"""W09 release switch: the four parts move together; a release whose code cannot read its config is refused; switching back
only the code is the counterexample check reports; one-click stop writes and removes the stop file."""
import json, subprocess, sys
from pathlib import Path

import pytest

from fde_product.w09 import release
from fde_product.w09.release import Releases, ReleaseError

TOOL = Path(__file__).resolve().parents[1] / 'tools/w09.py'


def engine(tmp_path):
    r = tmp_path / 'engine'
    for rel, text in {'customer/w08/connectors.py': 'def actions(context): return []\n', 'customer/w08/confirmation.py': '# v1\n',
                      'customer/w08/limits.yaml': 'coupon:\n  templates: []\n', 'customer/w07/prompt.md': '提示词 v1\n',
                      'work/w05-prepared/reconciliation.json': '{"v": 1}\n'}.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True); (r / rel).write_text(text, encoding='utf-8')
    return r


def make_v2(r):
    (r / 'customer/w08/limits.yaml').write_text('config_format: 2\ncoupon:\n  template_catalog: []\n', encoding='utf-8')
    (r / 'customer/w08/connectors.py').write_text('CONFIG_FORMATS = (1, 2)\ndef actions(context): return []\n', encoding='utf-8')


def test_full_switch_back_is_consistent(tmp_path):
    r = engine(tmp_path); rel = Releases(r)
    assert rel.snapshot('v1')['config_format'] == 1; rel.switch('v1'); assert rel.check()['consistent']
    make_v2(r); assert rel.snapshot('v2')['code_reads_config'] == [1, 2]; rel.switch('v2'); assert rel.check()['consistent']
    rel.switch('v1'); res = rel.check(); assert res['consistent'] and set(res['active'].values()) == {'v1'}
    assert 'templates' in (r / 'customer/w08/limits.yaml').read_text(encoding='utf-8')


def test_switching_back_only_the_code_is_reported(tmp_path):
    r = engine(tmp_path); rel = Releases(r); rel.snapshot('v1'); rel.switch('v1'); make_v2(r); rel.snapshot('v2'); rel.switch('v2')
    rel.switch('v1', only='code'); codes = {p['code'] for p in rel.check()['problems']}
    assert codes == {'MIXED_VERSIONS', 'CONFIG_FORMAT_UNREADABLE'}


def test_a_release_whose_code_cannot_read_its_config_is_refused(tmp_path):
    r = engine(tmp_path); (r / 'customer/w08/limits.yaml').write_text('config_format: 2\n', encoding='utf-8')
    rel = Releases(r); rel.snapshot('bad')
    with pytest.raises(ReleaseError) as e: rel.switch('bad')
    assert e.value.code == 'BUNDLE_INCONSISTENT'


def test_a_file_changed_after_the_switch_is_reported(tmp_path):
    r = engine(tmp_path); rel = Releases(r); rel.snapshot('v1'); rel.switch('v1')
    (r / 'customer/w07/prompt.md').write_text('改过的提示词\n', encoding='utf-8')
    assert [p['code'] for p in rel.check()['problems']] == ['FILES_DIFFER']


def test_stop_and_resume(tmp_path):
    home = tmp_path / 'home'; release.stop(home, '演示')
    assert json.loads((home / 'STOP.json').read_text(encoding='utf-8'))['reason'] == '演示'
    assert release.resume(home)['was_stopped'] and not (home / 'STOP.json').exists()


def test_command_line_check_reports_missing_artifacts(tmp_path):
    r = subprocess.run([sys.executable, str(TOOL), 'check', '--artifacts', str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1 and json.loads(r.stdout)['problems'][0]['code'] == 'MISSING'
