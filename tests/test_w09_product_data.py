"""W09 data version switch rules, with binding and the program expectations stubbed (the real snapshot is about 430 MB):
switch only after a passed check, into a new home; rollback makes the previous pair active without binding anything."""
import json
from pathlib import Path

import pytest

from fde_product.w09 import etl


@pytest.fixture
def stubbed(tmp_path, monkeypatch):
    values = {'A': {'G-EX-01#0:x': [1, 2]}, 'B-ok': {'G-EX-01#0:x': [1, 2]}, 'B-bad': {'G-EX-01#0:x': [100, 200]}}
    def bind_home(prepared, home, root=None):
        Path(home).mkdir(parents=True, exist_ok=True); (Path(home) / 'member-binding.json').write_text(json.dumps({'prepared': str(prepared)})); return Path(home)
    def expectations(home, root=None): return values[Path(json.loads((Path(home) / 'member-binding.json').read_text())['prepared']).name]
    monkeypatch.setattr(etl, 'bind_home', bind_home); monkeypatch.setattr(etl, 'expectations', expectations)
    root = tmp_path / 'engine'; root.mkdir(); bind_home(tmp_path / 'A', tmp_path / 'home-A')
    etl.freeze(tmp_path / 'A', tmp_path / 'home-A', tmp_path / 'frozen.json', root=root)
    return root, tmp_path


def test_a_faulty_snapshot_fails_the_check_and_is_not_switched_in(stubbed):
    root, t = stubbed; res = etl.check(t / 'B-bad', root=root)
    assert not res['passed'] and res['differing'] == ['G-EX-01#0:x']
    with pytest.raises(etl.DataError) as e: etl.switch(t / 'B-bad', t / 'home-B', root=root)
    assert e.value.code == 'CHECK_NOT_PASSED' and etl.active(root)['active']['prepared'] == str(t / 'A')


def test_switch_after_a_passed_check_and_roll_back(stubbed):
    root, t = stubbed; assert etl.check(t / 'B-ok', root=root)['passed']
    with pytest.raises(etl.DataError) as e: etl.switch(t / 'B-ok', t / 'home-A', root=root)
    assert e.value.code == 'NEW_HOME_REQUIRED'
    assert etl.switch(t / 'B-ok', t / 'home-B', root=root)['active'] == {'prepared': str(t / 'B-ok'), 'home': str(t / 'home-B')}
    assert etl.rollback(root=root)['active'] == {'prepared': str(t / 'A'), 'home': str(t / 'home-A')}


def test_nothing_to_roll_back_to(stubbed):
    root, _ = stubbed
    with pytest.raises(etl.DataError) as e: etl.rollback(root=root)
    assert e.value.code == 'NO_PREVIOUS_DATA'
