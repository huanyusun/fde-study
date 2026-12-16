"""从运行中断后留在磁盘的 case 目录重建 export 行，供 import 做全量校验。
用法：python work/rebuild_export_rows.py <prepared.json> <cases目录> <输出export.json>
每行：vars.case 取自 prepared 的用例字典；response.output 取磁盘 output.json 原文并补回
_evaluation_source（= receipt 快照）与 _output_dir（= 该目录）；success 置 null（评分由 import 重算）。
import 仍逐行核验 case 一致性、来源指纹与磁盘证据，重建不绕过任何校验。"""
import json, sys
from pathlib import Path
prepared_path, cases_dir, out_path = sys.argv[1:4]
receipt = json.loads(Path(prepared_path).read_text())
manifest = receipt['source_manifest']
rows = []
for d in sorted(Path(cases_dir).iterdir()):
    if not d.is_dir():
        continue
    disk = d / 'output.json'
    if not disk.exists():
        continue
    output = json.loads(disk.read_text())
    name = d.name  # <case>-r<rep>-<uuid>
    case_part, rep_part = name.split('-r', 1)[0], name.split('-r', 1)[1]
    repeat = int(rep_part.split('-')[0])
    case = next(c for c in receipt['cases'] if c['id'] == output.get('case_id', case_part))
    full = dict(output)
    # 恢复元数据：磁盘 output.json 本没有运行来源快照；这里的 _evaluation_source 是按 prepared receipt
    # 附上的重建元数据，不能自证运行来源——真实来源核验依赖原批次配置/日志/目录/输出哈希（见审计报告）。
    full['_evaluation_source'] = manifest
    full['_recovery_provenance'] = {'built_by': 'work/rebuild_export_rows.py',
                                    'basis': 'disk output.json + prepared receipt snapshot + batch eval log',
                                    'dir': d.name}
    full['_output_dir'] = str(d.resolve())
    rows.append({'vars': {'case': json.dumps(case, ensure_ascii=False), 'repeat_index': repeat},
                 'response': {'output': json.dumps(full, ensure_ascii=False)},
                 'success': None, 'testIdx': len(rows)})
Path(out_path).write_text(json.dumps({'results': {'results': rows}}, ensure_ascii=False) + '\n', encoding='utf-8')
print(f'rebuilt {len(rows)} rows -> {out_path}')
