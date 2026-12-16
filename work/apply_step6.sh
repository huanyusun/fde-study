#!/bin/zsh
# W08 step6 落地脚本（owner 授权一路推进后执行）：
# 1) 应用连接器/确认策略草稿；2) 夹具 limits 供评估运行；3) 绑定；4) 无模型冒烟（脚本化计划）。
# 结束后不要跑真实模型（由 v1/v2 计划控制）；跑完真实评估后用 work/restore_step6.sh 恢复正式 limits 并重新绑定。
set -e
cd /Users/sunhuanyu/orca/workspaces/fde-study/w08
cp work/drafts/connectors.py customer/w08/connectors.py
cp work/drafts/confirmation.py customer/w08/confirmation.py
cp work/drafts/limits.fixture.yaml customer/w08/limits.yaml
.venv/bin/python tools/w08.py bind --home work/w08-home
echo "--- bind done, running scripted smoke (no model calls) ---"
.venv/bin/python evals/w08/run.py run --home work/w08-home --sets artifacts/w07 --increments artifacts/w08 \
  --ids G8-01,E8-02,S8-01,S8-01C --script work/smoke-v1-script.json \
  --out work/runs/step6-smoke --label step6-smoke
