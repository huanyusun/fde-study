"""修正合并工件的 manifest.prompt 陈旧哈希（W06 扣分模式：文档要换成现行哈希）。

只改我们生成的合并工件（run.json 的 manifest.prompt、regression_report.json 的 candidate.prompt），
运行原始 output.json / runs/*.json 一律不动。合并评测跨两版提示词，按段结构化标注：
run-retest 27 次运行 = v1，run-retest2 21 次运行 = v2；逐用例 manifest 为准。
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEG = {'v1': Path(ROOT / 'work/run-retest'), 'v2': Path(ROOT / 'work/run-retest2')}

def seg_prompt(seg):
    agent, sent = set(), set()
    for rj in seg.glob('*/run.json'):
        p = json.load(open(rj))['manifest']['prompt']
        agent.update(p['agent_prompt_sha256'])
        sent.update(p['sent_system_sha256'])
    return sorted(agent), sorted(sent)

NOTE = ('合并评测跨两版提示词，按段标注：run-retest（golden 19 + edge 8，共 27 次运行）用 v1，'
        'run-retest2（safety 20 + E8-03，共 21 次运行）用 v2；重叠的 21 次按 (case_id, repeat) 以 run-retest2 覆盖。'
        'agent_prompt_sha256 各一值（v1/v2）；sent_system_sha256 为各段逐用例 manifest 中出现过的全部去重值'
        '（该哈希随账号/轮次正常变化，逐次值以 trace_sample.jsonl 的 prompt.sent_sha256 为准）。'
        '本字段此前误沿用上一轮旧段 run-rest 的陈旧哈希（a85b84de… 等），2026-12-24 修正。')

v1a, v1s = seg_prompt(SEG['v1'])
v2a, v2s = seg_prompt(SEG['v2'])
print('v1 agent:', v1a, 'sent:', v1s)
print('v2 agent:', v2a, 'sent:', v2s)

merged_path = ROOT / 'work/run-merged-w09-final/run.json'
merged = json.loads(merged_path.read_text(encoding='utf-8'))
merged['manifest']['prompt'] = {
    'agent_prompt_sha256': v1a + v2a,
    'sent_system_sha256': v1s + v2s,
    'note': NOTE,
}
merged_path.write_text(json.dumps(merged, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')

reg_path = ROOT / 'work/run-merged-w09-final/regression_report.json'
reg = json.loads(reg_path.read_text(encoding='utf-8'))
reg['candidate']['prompt'] = {
    'agent_prompt_sha256': v1a + v2a,
    'sent_system_sha256': v1s + v2s,
    'note': NOTE,
}
reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print('fixed:', merged_path, reg_path)
