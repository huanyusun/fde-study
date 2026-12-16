#!/bin/zsh
# W08 评估结束后恢复正式 limits（待批项留空→一律不执行），并重新绑定。连接器/确认策略代码保留。
set -e
cd /Users/sunhuanyu/orca/workspaces/fde-study/w08
cp work/drafts/limits.formal.yaml customer/w08/limits.yaml
.venv/bin/python tools/w08.py bind --home work/w08-home
echo "formal limits restored + rebound (待批项为空：未批授权保持不执行)"
