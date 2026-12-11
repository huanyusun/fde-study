#!/bin/bash
# W07 glm-5.3-flash 全链重跑：baseline → change-v1 → v1 → v2，2026-12-11 凌晨按 owner 指令启动
set -u
W=/Users/sunhuanyu/orca/workspaces/fde-study/w07
cd "$W"
export FDE_W07_HOME="$W/work/w07-home"
export PROMPTFOO_PYTHON="$W/.venv/bin/python"
export PROMPTFOO_SCHEDULER_QUEUE_TIMEOUT_MS=1200000
export FDE_MODEL_URL=https://api.z.ai/api/coding/paas/v4/chat/completions
export FDE_MODEL_NAME=glm-5.3-flash
export FDE_MODEL_MAX_TOKENS=131072
export FDE_MODEL_TIMEOUT=600
LOG="$W/work/promptfoo/glm-chain.log"

echo "=== chain armed $(date '+%F %T'), waiting for quota reset ===" >> "$LOG"
sleep 300

echo "=== stage1 baseline (prompt.md moved aside) $(date '+%F %T') ===" >> "$LOG"
mv "$W/customer/w07/prompt.md" "$W/work/prompt-md-v2-backup.md"
cd "$W/evals/w07"
npx --yes promptfoo@0.122.2 eval --config "$W/work/promptfoo/baseline-glm/promptfooconfig.yaml" --no-cache --output "$W/work/promptfoo/baseline-glm-result.json" >> "$LOG" 2>&1
echo "=== stage1 exit $? $(date '+%F %T') ===" >> "$LOG"

cp "$W/work/prompt-md-v1-state.md" "$W/customer/w07/prompt.md"
echo "=== stage2 change-v1 (v1-state prompt) $(date '+%F %T') ===" >> "$LOG"
npx --yes promptfoo@0.122.2 eval --config "$W/work/promptfoo/change-v1-glm/promptfooconfig.yaml" --no-cache --output "$W/work/promptfoo/change-v1-glm-result.json" >> "$LOG" 2>&1
echo "=== stage2 exit $? $(date '+%F %T') ===" >> "$LOG"

echo "=== stage3 v1 full $(date '+%F %T') ===" >> "$LOG"
npx --yes promptfoo@0.122.2 eval --config "$W/work/promptfoo/v1-glm/promptfooconfig.yaml" --no-cache --output "$W/work/promptfoo/v1-glm-result.json" >> "$LOG" 2>&1
echo "=== stage3 exit $? $(date '+%F %T') ===" >> "$LOG"

cp "$W/work/prompt-md-v2-state.md" "$W/customer/w07/prompt.md"
echo "=== stage4 v2 full (v2-state prompt) $(date '+%F %T') ===" >> "$LOG"
npx --yes promptfoo@0.122.2 eval --config "$W/work/promptfoo/v2-glm/promptfooconfig.yaml" --no-cache --output "$W/work/promptfoo/v2-glm-result.json" >> "$LOG" 2>&1
echo "=== stage4 exit $? $(date '+%F %T') ===" >> "$LOG"

cp "$W/work/prompt-md-v2-state.md" "$W/customer/w07/prompt.md"
echo "=== chain done $(date '+%F %T') ===" >> "$LOG"
