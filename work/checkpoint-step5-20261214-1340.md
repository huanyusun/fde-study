# W08 step5 检查点（2026-12-14 13:40，阶段暂停，等 18 点 wait667678e2-f1a2-4413-8333-e80e4c6b20ea 续接）

## 状态一句话

demo 5 行完成并 import（work/runs/demo-real）；原轮 run3 49 行 export 已写出；rerun1 6 行完成；rerun2 配置已生成未执行；合并与 import 未做；step6/7/8/9 未开始（customer/w08/ 仍是脚手架，未改）。

## 18:00 续接步骤（按序，全部命令在工程根目录）

1. **rerun2 eval**（16 行真实模型，约 40–70 分钟）：
   `zsh work/evening_step5_finish.sh`（内部用 setsid+nohup 起 node，env 去代理直连，glm-5.3-flash 180/131072，串行 no-cache；等进程退出再继续）
2. **合并 export**：`.venv/bin/python work/merge_exports.py work/promptfoo-w08-baseline/merged.json work/promptfoo-w08-baseline/export.json work/promptfoo-w08-baseline-rerun1/export.json work/promptfoo-w08-baseline-rerun2/export.json` —— 按 (case_id, repeat_index) 去重、后批覆盖前批、无 response 的 provider 崩溃行剔除；只替换运行错误行，未错行保持原轮来源。
3. **import 全量校验**：`FDE_MODEL_NAME=glm-5.3-flash FDE_MODEL_TIMEOUT=180 FDE_MODEL_MAX_TOKENS=131072 .venv/bin/python evals/w08/promptfoo.py import --prepared work/promptfoo-w08-baseline/prepared.json --promptfoo work/promptfoo-w08-baseline/merged.json --out artifacts/w08/runs/baseline --label baseline` —— 逐行核指纹/case 一致性/磁盘 output.json/来源一致性；NEW_OUTPUT_REQUIRED 表示目录已存在要排查。
4. **分析**：`.venv/bin/python work/analyze_baseline.py artifacts/w08/runs/baseline` → 回填 docs/w08/step5_baseline_report.md 的「受校验的最终基线」「脚手架断言核对」「W07 三类集对照」三节。
5. 若 import 拒绝（INCOMPLETE_EXPORT 等）：如实报缺口，不手拼 run.json。
6. rerun2 中 G-01/S-04/S8-01C 是整用例重跑，但其 repeat 本来就全是运行错误，替换安全；G8-01 不在 rerun2，r3 保留错误行。

## 源指纹确认（18:00 配置与原轮一致）

- 原轮 prepared：`work/promptfoo-w08-baseline/prepared.json`（source_manifest sha256 见文件内 config.sha256=075a0012…）
- rerun1 prepared：`work/promptfoo-w08-baseline-rerun1/prepared.json` —— manifest 与原轮一致（已核，True）
- rerun2 prepared：`work/promptfoo-w08-baseline-rerun2/prepared.json` —— manifest 与原轮一致（已核，True）
- rerun1 export 行内 `_evaluation_source` == 原轮 manifest（已核，True）
- 三个 prepared 的快照输入：customer/**、platform/**/*.py、evals/w07/w08/*.py、artifacts/w07/*.jsonl、artifacts/w08/*.jsonl、home 绑定、模型 env（glm-5.3-flash/180/131072）。18:00 前（13:40 起）不再改任何受指纹保护的源。

## 证据路径

- 原轮 export（49 行，原样保留，不再改动）：`work/promptfoo-w08-baseline/export.json`
- 逐行对账（机器可读/长表/报告内嵌表）：`work/run3_row_map.json`、`work/run3_row_table.md`、docs/w08/step5_baseline_report.md
- run1（9 行）/run2（1 行）中断证据：`work/promptfoo-w08-baseline/cases/` 内对应时间戳目录 + eval.log / eval2.log
- rerun1 export（6 行）：`work/promptfoo-w08-baseline-rerun1/export.json`
- rerun2（未执行）：`work/promptfoo-w08-baseline-rerun2/`（promptfooconfig.json、prepared.json 已就绪）
- demo：`work/runs/demo-real/run.json`
- E-07 崩溃调用链：`~/.promptfoo/logs/promptfoo-error-2026-12-14_01-33-08-265Z.log`

## 运行错误 23 行的构成（最终清单）

14×MODEL_HTTP_429（testIdx 35–48）+ 8×MODEL_TIMEOUT（testIdx 0,1,2,17,18,23,26,28）+ 1×E088 provider 崩溃（testIdx 25）。
补跑覆盖 22 行（rerun1 6 + rerun2 16），保留 1 行：G8-01 r3（testIdx 17）——整用例重跑会重做有效 r1/r2，违反「未错行不重跑」，如实保留错误。
