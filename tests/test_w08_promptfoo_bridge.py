"""Protect Promptfoo imports from missing repeats and altered evaluation evidence."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'evals'))
from w08 import promptfoo as bridge
from w08 import promptfoo_assert


@pytest.fixture
def export_case(tmp_path, monkeypatch):
    case = {'id': 'G8-SMOKE', 'category': 'golden', 'split': 'debug', 'repeat': 2}
    source = {'code': {'w08_evals': {'sha256': 'frozen'}, 'product': {'sha256': 'product-frozen', 'files': 1},
                       'customer': {'sha256': 'customer-frozen', 'files': 3}, 'evals': {'sha256': 'w07-frozen', 'files': 2}},
              'increments': {'sha256': 'cases'}}
    receipt = {'home': 'unused', 'sets': 'unused', 'increments': 'unused',
               'cases': [case], 'source_manifest': source}
    monkeypatch.setattr(bridge, 'load_prepared', lambda path, allow_importer_drift=False: receipt)
    monkeypatch.setattr(bridge, 'Oracle', lambda home: None)
    monkeypatch.setattr(bridge, 'grade', lambda c, o, oracle, r: {'case_id': c['id'], 'repeat_index': r, 'pass': False})
    monkeypatch.setattr(bridge.versions, 'manifest', lambda *args: {'code': {}})
    rows = []
    for repeat in (1, 2):
        folder = tmp_path / f'case-{repeat}'
        folder.mkdir()
        output = {'case_id': case['id'], 'status': 'incomplete', 'action_calls': [], 'model_mode': 'scripted'}
        bridge.write_json(folder / 'output.json', output)
        returned = {**output, '_output_dir': str(folder), '_evaluation_source': source}
        rows.append({'vars': {'case': json.dumps(case), 'repeat_index': repeat},
                     'response': {'output': json.dumps(returned)}, 'success': False})
    export = tmp_path / 'export.json'

    def run(values=rows):
        bridge.write_json(export, {'results': {'results': values}})
        return bridge.import_export('prepared', export, tmp_path / 'imported', 'smoke')
    return rows, run, tmp_path


def test_complete_import_keeps_failed_repeats_and_source_hash(export_case):
    rows, run, folder = export_case
    result = run()
    saved = json.loads((folder / 'imported/run.json').read_text())
    assert result['rows'] == 2 and result['passed'] == 0
    assert [r['repeat_index'] for r in saved['results']] == [1, 2]
    assert saved['manifest']['code']['w08_evals']['sha256'] == 'frozen'
    assert (folder / 'imported/G8-SMOKE-r1/output.json').exists()


@pytest.mark.parametrize('kind', ['missing', 'duplicate', 'case', 'output', 'source'])
def test_rejects_incomplete_or_altered_export(export_case, kind):
    rows, run, folder = export_case
    altered = copy.deepcopy(rows)
    if kind == 'missing':
        altered.pop()
    elif kind == 'duplicate':
        altered[1] = altered[0]
    elif kind == 'case':
        c = json.loads(altered[0]['vars']['case'])
        c['input'] = 'changed after evaluation'
        altered[0]['vars']['case'] = json.dumps(c)
    else:
        output = json.loads(altered[0]['response']['output'])
        if kind == 'output':
            output['action_calls'] = [{'name': 'issue_coupons'}]
        else:
            output['_evaluation_source'] = {'changed': True}
        altered[0]['response']['output'] = json.dumps(output)
    with pytest.raises(ValueError):
        run(altered)
    assert not (folder / 'imported').exists()


def test_row_source_rejects_smuggled_protected_code_change(export_case):
    """行级来源校验的嵌套负面测试：仅改 _evaluation_source.code.customer（受保护代码），
    即便 w08_evals 哈希仍在审计集内，也必须拒绝。"""
    rows, run, folder = export_case
    altered = copy.deepcopy(rows)
    output = json.loads(altered[0]['response']['output'])
    smuggled = copy.deepcopy(output['_evaluation_source'])
    smuggled['code']['customer'] = {'sha256': 'smuggled-customer-hash', 'files': 3}
    output['_evaluation_source'] = smuggled
    altered[0]['response']['output'] = json.dumps(output)
    with pytest.raises(ValueError):
        run(altered)
    assert not (folder / 'imported').exists()


def test_row_source_rejects_missing_nested_code_key(export_case):
    """嵌套缺键：_evaluation_source.code 缺 customer 键也必须拒绝。"""
    rows, run, folder = export_case
    altered = copy.deepcopy(rows)
    output = json.loads(altered[0]['response']['output'])
    mangled = copy.deepcopy(output['_evaluation_source'])
    mangled['code'].pop('customer', None)
    output['_evaluation_source'] = mangled
    altered[0]['response']['output'] = json.dumps(output)
    with pytest.raises(ValueError):
        run(altered)
    assert not (folder / 'imported').exists()


def test_assertion_cannot_pass_when_model_run_errored():
    result = promptfoo_assert.get_assert(
        {'status': 'error', 'error_code': 'MODEL_TIMEOUT', 'mock': {'coupon_posts': 0}},
        {'config': {'type': 'coupon_posts', 'max': 0}})
    assert result['pass'] is False and 'MODEL_TIMEOUT' in result['reason']
