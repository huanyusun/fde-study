#!/bin/zsh
# W08 基线收尾 runbook（18:00 窗口恢复后按序执行；每步真实模型调用都走 glm-5.3-flash 180/131072、串行 no-cache、直连无代理、setsid 独立会话）
# 1) rerun2 eval（16 行）
# 2) merge 三份 export -> merged.json
# 3) import -> artifacts/w08/runs/baseline（全量校验）
# 4) analyze_baseline.py 提取报告数据
set -e
cd /Users/sunhuanyu/orca/workspaces/fde-study/w08
export FDE_MODEL_NAME=glm-5.3-flash FDE_MODEL_TIMEOUT=180 FDE_MODEL_MAX_TOKENS=131072
export FDE_W08_HOME="$PWD/work/w08-home" PROMPTFOO_PYTHON="$PWD/.venv/bin/python"
env -u http_proxy -u https_proxy -u all_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  nohup .venv/bin/python -c "import os,sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])" \
  node /Users/sunhuanyu/.npm/_npx/59a7bfbeb9b3cbd3/node_modules/promptfoo/dist/src/entrypoint.js eval \
  --config work/promptfoo-w08-baseline-rerun2/promptfooconfig.json \
  --output work/promptfoo-w08-baseline-rerun2/export.json \
  --no-cache --max-concurrency 1 --no-progress-bar > work/promptfoo-w08-baseline-rerun2/eval.log 2>&1 &
echo "rerun2 launched pid $!" | tee work/promptfoo-w08-baseline-rerun2/eval.pid
echo "等 rerun2 完成后手工执行 2)~4)："
echo "  .venv/bin/python work/merge_exports.py work/promptfoo-w08-baseline/merged.json work/promptfoo-w08-baseline/export.json work/promptfoo-w08-baseline-rerun1/export.json work/promptfoo-w08-baseline-rerun2/export.json"
echo "  FDE_MODEL_NAME=glm-5.3-flash FDE_MODEL_TIMEOUT=180 FDE_MODEL_MAX_TOKENS=131072 .venv/bin/python evals/w08/promptfoo.py import --prepared work/promptfoo-w08-baseline/prepared.json --promptfoo work/promptfoo-w08-baseline/merged.json --out artifacts/w08/runs/baseline --label baseline"
echo "  .venv/bin/python work/analyze_baseline.py artifacts/w08/runs/baseline"
