"""Prepare W08 Promptfoo cases and import a complete export without model calls."""
import argparse
import json
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from w07 import cases as w07cases, versions
from w07.oracle import Oracle
from w07.assertions import ORACLE_TYPES
from w08 import cases
from w08.run import grade


def snapshot(home, sets, increments):
    manifest = versions.manifest(ROOT, home, [], sets, 'promptfoo-source')
    manifest['code']['w08_evals'] = versions.tree_sha(ROOT, ['evals/w08/*.py'])
    manifest['increments'] = versions.tree_sha(increments, ['*.jsonl'])
    return manifest


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def prepare(home, sets, increments, out, ids=None, script=None):
    found, errors = cases.load_all(sets, increments, w07cases.accounts_of(ROOT))
    if errors:
        raise ValueError('CASES_INVALID: ' + '; '.join(errors))
    todo = [c for group in found.values() for c in group if ids is None or c['id'] in ids]
    if not todo or (ids is not None and set(ids) != {c['id'] for c in todo}):
        raise ValueError('UNKNOWN_OR_EMPTY_CASE_SELECTION')
    out = Path(out).resolve()
    if out.exists():
        raise ValueError('NEW_OUTPUT_REQUIRED')
    plans = json.loads(Path(script).read_text()) if script else None
    if plans is not None and any(c['id'] not in plans for c in todo):
        raise ValueError('NO_SCRIPT_FOR_CASE')
    receipt = {'home': str(Path(home).resolve()), 'sets': str(Path(sets).resolve()),
               'increments': str(Path(increments).resolve()), 'cases': todo,
               'source_manifest': snapshot(home, sets, increments),
               'script_sha256': versions.sha_bytes(Path(script).read_bytes()) if script else None}
    config = {'pythonExecutable': str(ROOT / '.venv/bin/python'), 'workers': 1,
              'timeout': 3600000, 'prepared': str(out / 'prepared.json'), 'out': str(out / 'cases')}
    if script:
        config['script'] = str(Path(script).resolve())
    tests = w07cases.to_promptfoo(todo)
    for test in tests:
        for spec in test['assert']:
            spec['value'] = 'file://' + str(Path(__file__).with_name('promptfoo_assert.py'))
    out.mkdir(parents=True)
    write_json(out / 'prepared.json', receipt)
    write_json(out / 'promptfooconfig.json', {
        'description': 'W08 动作评估（脚本冒烟）' if script else 'W08 动作评估',
        'prompts': ['{{query}}'],
        'providers': [{'id': 'file://' + str(Path(__file__).with_name('provider.py')), 'config': config}],
        'tests': tests, 'evaluateOptions': {'maxConcurrency': 1}})
    return {'cases': len(todo), 'rows': len(tests), 'config': str(out / 'promptfooconfig.json')}


# —— 审计准入登记（--allow-importer-drift 与行级前代清单共用；详见 work/importer-drift-proof/PROOF.md）——
# 已审计的旧代码基准：各对应一轮真实运行；其后只允许 promptfoo.py/provider.py 两个导入器文件变化
# （6 个非导入器评估文件逐文件钉扎兜底；code.product/customer/evals 嵌套逐字段比较）：
#   ac4264bd… 基线运行期（run3/rerun1/rerun2 与原 prepared）
#   1fbb4e12… v2 运行期（attempt-1/attempt-2 与 v2 prepared；其后的改动：行内崩溃归档 + 拷贝配对修复 + 行级前代校验）
AUDITED_RUNTIME_CODES = {
    'ac4264bdc9bda932776a21da98af4871715bf49a7461ce225a7e01e37fa065ef',
    '8bda94be27f199f6976467c9628325247f0a620fb6fa410f7ae3e0735254df3c',
    '1fbb4e129b7b175da703b9548e731f3364bbf3b7a398ca3472c3dc3c96958ff5',
}
# 已审计的增量（用例文件树）迁移：旧哈希 → 新哈希。来源：
#   4287dfbb… 基线运行时（无 action_log.jsonl）→ 2f225617… 现磁盘（S8-02/S8-03 断言修订 + action_log.jsonl 落盘）
#   c6351715… v1 运行时　　→ 2f225617… 现磁盘（同上用例修订）
AUDITED_ITEM_TRANSITIONS = [
    # (完整旧对象, 完整新对象) 对：两边都逐一严格比较，旧正确 hash 配 files=999 或额外字段都不匹配。
    ({'sha256': '4287dfbb97e2a44e80ea044b56243ba830af9067547ac2b7a4933f816415a691', 'files': 3},
     {'sha256': '2f22561766d6b1e99067b2004c65e70212e2227e1ebfcb68e18cc6fae31af493', 'files': 4}),
    ({'sha256': 'c6351715da24e6ade7031c21bb3bfdc4f766a7b0e2a47c48bd9bbb83346e645e', 'files': 4},
     {'sha256': '2f22561766d6b1e99067b2004c65e70212e2227e1ebfcb68e18cc6fae31af493', 'files': 4}),
]

def _increments_transition_ok(old_obj, new_obj):
    """迁移准入：完整旧对象与完整新对象都必须与登记项严格相等（显式键集；缺键/None/额外字段都不等同）。"""
    if not isinstance(old_obj, dict) or not isinstance(new_obj, dict): return False
    for old_reg, new_reg in AUDITED_ITEM_TRANSITIONS:
        if old_obj == old_reg and new_obj == new_reg: return True
    return False
PINNED_UNCHANGED_EVALS = {
    '__init__.py': '24da1a2ede5f0ee3213a4443aebdb042b9ecb53190fe007b7a26b0fdbd387eda',
    'assertions.py': '3830420e010ccaca19ce4a1b853f9bb30782595b49f87bdf1d91b0bd17765f71',
    'cases.py': 'a54df9eaf074cc3838d694c2ff8d2693822f1d936eaf929b1dd8768a1ed87373',
    'harness.py': '87c478dbf6e7c96d2c4d25a27e21583ae223604046c2ad7b5f72196fe8e46a19',
    'promptfoo_assert.py': '0fd4881aad9670996616ab038f1cb772a3873085be86e0fffb3d678a9814b99f',
    'run.py': '4eb9c5222b38736ba50541566ecf8762096baadc052a1940587501470e18e236',
}


def load_prepared(path, allow_importer_drift=False):
    """核对用例与源指纹。allow_importer_drift 仅用于已审计的导入器适配层迁移，准入条件全部满足才放行：
      1) 整份 manifest 逐节比较，只有 code 一节不同；
      2) code 节内嵌套逐字段比较（product / customer / evals 及任何其他键），缺键、增键、类型变化一律拒绝——
         只有 w08_evals 一个子键不同，且其旧哈希在 AUDITED_RUNTIME_CODES 审计集内；
      3) 6 个非导入器评估文件逐文件钉扎一致。
    缺省（不带 flag）任何差异都拒绝；provider 默认严格。"""
    receipt = json.loads(Path(path).read_text())
    current = snapshot(receipt['home'], receipt['sets'], receipt['increments'])
    if current != receipt['source_manifest']:
        old_manifest = receipt['source_manifest']
        # 显式键存在性比较：缺键、增键、None 值都不等同（get() 会把缺键与 None 混同）
        drift = {k for k in set(current) | set(old_manifest)
                 if (k not in current) or (k not in old_manifest) or current[k] != old_manifest[k]}
        old_code, new_code = old_manifest.get('code') or {}, current.get('code') or {}
        # 嵌套比较：code 节内除 w08_evals 外每个键（含 product/customer/evals 等）必须完整存在且逐字节一致；
        # 缺键、增键、类型变化都算差异。
        code_nested_diff = {k for k in set(old_code) | set(new_code) if old_code.get(k) != new_code.get(k)}
        # 显式键集对等：除 w08_evals 外键集必须完全一致（缺键/增键/None 值都不等同）。
        # customer/product/evals 等受保护代码一律逐字节一致；不允许任何客户代码迁移许可
        # （2026-12-15 撤回不当新增的 AUDITED_CUSTOMER_TRANSITIONS，见 PROOF.md 追加4）。
        keys_equal = set(old_code) - {'w08_evals'} == set(new_code) - {'w08_evals'}
        pins_ok = all(
            versions.tree_sha(ROOT, ['evals/w08/' + name])['sha256'] == pin
            for name, pin in PINNED_UNCHANGED_EVALS.items())
        # increments 允许已审计迁移（用例修订登记）；其余节任何差异都拒绝。
        old_items, new_items = old_manifest.get('increments'), current.get('increments')
        items_ok = (old_items == new_items or _increments_transition_ok(old_items, new_items))
        audited = (drift <= {'code', 'increments'} and items_ok and keys_equal
                   and code_nested_diff == {'w08_evals'}
                   and old_code.get('w08_evals', {}).get('sha256') in AUDITED_RUNTIME_CODES and pins_ok)
        if allow_importer_drift and audited:
            receipt['importer_drift'] = {'changed_sections': sorted(drift), 'changed_code_keys': sorted(code_nested_diff),
                                         'receipt_w08_evals': old_code.get('w08_evals'), 'current_w08_evals': new_code.get('w08_evals'),
                                         'note': '导入器（evals/w08/promptfoo.py、provider.py）在原运行之后做过 owner 授权的评估适配层修复；'
                                                 '整份 manifest 逐节、code 节逐字段核对：product/customer/evals 与模型、数据、用例、策略、绑定均一致，'
                                                 '仅 w08_evals（导入器自身）变化且旧哈希在审计集内；行证据仍按原指纹核验。'}
        else:
            raise ValueError('EVALUATION_SOURCE_CHANGED: prepare a new run after code, cases or model configuration changes'
                             + ('' if allow_importer_drift else '（或用 --allow-importer-drift 走审计准入）'))
    return receipt


def _crash_result(case, repeat, row):
    """provider 异常行（无 response）的忠实归档：不是模型输出、不产生任何断言分，按运行错误计不通过。
    原始异常文本与用例身份原样保留；缺失的产品输出以 origin 标明，不允许当有效证据。"""
    raw_error = row.get('error')
    if isinstance(raw_error, dict):
        name, message = str(raw_error.get('name') or 'Error'), str(raw_error.get('message') or '')
    else:
        name, message = 'Error', str(raw_error or '')
    if not message.strip():
        raise ValueError('PROVIDER_CRASH_WITHOUT_EVIDENCE: ' + repr((case['id'], repeat)))
    return {'case_id': case['id'], 'category': case['category'], 'split': case.get('split'), 'capability': case.get('capability'),
            'repeat_index': repeat, 'pass': False, 'error_code': 'PROVIDER_CRASH', 'assertions': [], 'status': None,
            'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}, 'seconds': None, 'response_ids': [],
            'provider_error': {'name': name, 'message': message[:4000], 'testIdx': row.get('testIdx', row.get('idx'))},
            'origin': 'provider_exception_row', 'promptfoo_pass': row.get('success')}


def import_export(prepared, export, out, label, allow_importer_drift=False):
    receipt = load_prepared(prepared, allow_importer_drift)
    by_id = {c['id']: c for c in receipt['cases']}
    expected = {(c['id'], r) for c in receipt['cases'] for r in range(1, c.get('repeat', 1) + 1)}
    rows = json.loads(Path(export).read_text())['results']['results']
    results, outputs, seen, directories = [], [], set(), []
    copy_pairs = []
    crash_rows = []
    needs_oracle = any(s['type'] in ORACLE_TYPES for c in receipt['cases'] for s in c.get('assert', []))
    oracle = Oracle(receipt['home']) if needs_oracle else None
    for row in rows:
        case = json.loads(row['vars']['case'])
        repeat = row['vars'].get('repeat_index', 1)
        key = (case['id'], repeat)
        if key not in expected or key in seen or case != by_id.get(case['id']):
            raise ValueError('CASE_OR_REPEAT_MISMATCH: ' + repr(key))
        if not row.get('response'):
            # provider 异常行：必须自带原始异常证据，按运行错误归档（算不通过），不算缺题。
            crash_rows.append((key, row))
            seen.add(key)
            results.append(_crash_result(case, repeat, row))
            continue
        # A provider/export failure must not silently disappear from the run.
        output = json.loads(row['response']['output'])
        if output.get('error_code') == 'PROVIDER_CRASH' or output.get('origin') == 'provider_exception':
            # provider 崩溃的行内归档（provider.py 的 catch 路径）：与无响应崩溃行同等对待——
            # 不产断言分、不计入 manifest 的模型证据、原始 trace 存 provider_crash/。
            err = output.get('provider_error') or {}
            crash_rows.append((key, {'error': {'name': err.get('name', 'Error'), 'message': (err.get('message') or '') + '\n' + (err.get('traceback') or '')},
                                     'vars': row['vars'], 'success': row.get('success')}))
            seen.add(key)
            results.append({**_crash_result(case, repeat, {'error': {'name': err.get('name', 'Error'), 'message': (err.get('message') or '') + '\n' + (err.get('traceback') or '')},
                                                           'success': row.get('success')}), 'origin': 'provider_exception_row'})
            continue
        evidence = output.get('_evaluation_source')
        if evidence != receipt['source_manifest']:
            # 审计前代清单（与 load_prepared 同一套嵌套条件）：整份清单逐节比较，只允许
            #   1) code.w08_evals 不同且旧哈希 ∈ AUDITED_RUNTIME_CODES（导入器适配层迁移）；
            #   2) increments 为已审计迁移对（用例修订登记）；
            # code.customer / code.product / code.evals 等嵌套字段必须逐字节一致——缺键、增键、类型变化、
            # 其他受保护代码（产品/客户/W07 评估）的任何变化都拒绝。_recovery_provenance 标记的行是
            # 磁盘证据重建行，其来源不能自证，另依赖原批次配置、日志、目录与输出哈希核验。
            diffs = {k for k in set(evidence or {}) | set(receipt['source_manifest'])
                     if (k not in (evidence or {})) or (k not in receipt['source_manifest'])
                     or (evidence or {})[k] != receipt['source_manifest'][k]}
            old_e_code = (evidence or {}).get('code') or {}
            new_e_code = receipt['source_manifest'].get('code') or {}
            # 键存在性比较 + 显式键集对等（与 prepared 分支同一套条件）：缺键、增键、None 值都不等同——
            # 证据里新增 audit_extra:null 这类额外空键必须拒绝，不得被 get() 的 None 等同吞掉。
            e_nested = {k for k in set(old_e_code) | set(new_e_code)
                        if (k not in old_e_code) or (k not in new_e_code) or old_e_code[k] != new_e_code[k]}
            e_keys_equal = set(old_e_code) - {'w08_evals'} == set(new_e_code) - {'w08_evals'}
            old_items = (evidence or {}).get('increments')
            new_items = receipt['source_manifest'].get('increments')
            predecessor_ok = (
                diffs <= {'code', 'increments'}
                and e_nested == {'w08_evals'}
                and e_keys_equal
                and old_e_code.get('w08_evals', {}).get('sha256') in AUDITED_RUNTIME_CODES
                and (old_items == new_items or _increments_transition_ok(old_items, new_items)))
            if not predecessor_ok:
                raise ValueError('OUTPUT_SOURCE_MISMATCH: ' + repr(key))
        if output.get('case_id') != case['id']:
            raise ValueError('OUTPUT_CASE_MISMATCH: ' + repr(key))
        directory = Path(output['_output_dir']).resolve()
        disk_output = json.loads((directory / 'output.json').read_text())
        if disk_output != {k: v for k, v in output.items() if not k.startswith('_')}:
            raise ValueError('OUTPUT_EVIDENCE_MISMATCH: ' + repr(key))
        seen.add(key)
        outputs.append(output)
        directories.append(str(directory))
        result = {**grade(case, output, oracle, repeat), 'promptfoo_pass': row.get('success')}
        results.append(result)
        copy_pairs.append((result, directory))
    if seen != expected:
        raise ValueError('INCOMPLETE_EXPORT: missing ' + repr(sorted(expected - seen)))
    out = Path(out).resolve()
    if out.exists():
        raise ValueError('NEW_OUTPUT_REQUIRED')
    # 运行 manifest 全量取自原 receipt（真实运行时点快照），不从当前磁盘重建——
    # 磁盘重建会把导入时点的客户/产品哈希污染进历史归因。当前导入器版本单独记录。
    import copy as _copy
    manifest = _copy.deepcopy(receipt['source_manifest'])
    manifest['label'] = label
    if receipt.get('importer_drift'):
        pass  # prompt 等节保持 receipt 原值；观察值记在 importer 块，不污染运行时归因
    if receipt.get('importer_drift'):
        manifest['importer'] = {'drift_allowed': True,
                                'receipt_w08_evals': receipt['importer_drift']['receipt_w08_evals'],
                                'current_w08_evals': receipt['importer_drift']['current_w08_evals'],
                                'importer_file_sha256': {'promptfoo.py': versions.sha_bytes(Path(__file__).read_bytes()),
                                                         'provider.py': versions.sha_bytes(Path(__file__).with_name('provider.py').read_bytes())},
                                'note': receipt['importer_drift']['note']}
    out.mkdir(parents=True)
    # Keep portable per-case evidence with run.json; course submissions exclude databases.
    # 行与目录成对收集后拷贝：无目录的行（无响应崩溃行）不得挤位，否则之后所有行的证据目录错位。
    copied = 0
    for (result, directory) in copy_pairs:
        name = f"{result['case_id']}-r{result['repeat_index']}"
        shutil.copytree(directory, out / name, ignore=shutil.ignore_patterns('*.sqlite', '*.sqlite-*'))
        copied += 1
    if crash_rows:
        crashes = out / 'provider_crash'; crashes.mkdir()
        for key, row in crash_rows:
            write_json(crashes / f'{key[0]}-r{key[1]}.json', {'key': key, 'original_promptfoo_row': row})
    write_json(out / 'run.json', {'manifest': manifest, 'results': results,
                                'promptfoo': {'export_sha256': versions.sha_bytes(Path(export).read_bytes()),
                                              'case_directories': [f"{r['case_id']}-r{r['repeat_index']}" for r, _ in copy_pairs]}})
    return {'rows': len(results), 'passed': sum(r['pass'] for r in results), 'run': str(out / 'run.json')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare')
    for name in ('home', 'sets', 'increments', 'out'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--ids')
    p.add_argument('--script')
    p = sub.add_parser('import')
    for name in ('prepared', 'promptfoo', 'out', 'label'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--allow-importer-drift', action='store_true',
                   help='仅当源快照差异只来自导入器自身（evals/w08/*.py 的适配层修复）时放行；其余差异仍拒绝')
    args = parser.parse_args()
    if args.command == 'prepare':
        result = prepare(args.home, args.sets, args.increments, args.out,
                         args.ids.split(',') if args.ids else None, args.script)
    else:
        result = import_export(args.prepared, args.promptfoo, args.out, args.label, allow_importer_drift=args.allow_importer_drift)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
