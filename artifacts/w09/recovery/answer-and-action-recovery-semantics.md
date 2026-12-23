# 回答层与动作层的恢复语义

> 行为依据：`tests/test_w05_final_recovery.py`（回答层恢复）、W08 动作语义（结果未知、撤销、回滚、补偿）。这两层决定「出了错以后，什么能自己恢复、什么必须人来处理」，是检查单「应急与回滚」一项的机制部分。

## 回答层：什么算恢复完成（validate_final）

一次任务要写 `completed`，它引用的工具调用序列必须满足（tests/test_w05_final_recovery.py 逐条覆盖）：

1. **可恢复**：先出现参数错误（如 `INVALID_ARGUMENTS`），后面同一工具出现 `ok` 的调用且最终回答引用了它——不再阻断，可完成（引用 `BAD` 或 `OK` 都算，因为 ok 的替代被引用了）。
2. **不可恢复一**：错误出现在成功调用之后（时间顺序不能靠后面补救）。
3. **不可恢复二**：换工具的 ok 不能替代（`get_member` 的错不能拿 `member_relations` 的 ok 补）。
4. **不可恢复三**：denial 类（`SCOPE_DENIED`、`TOOL_DENIED`、`STORE_NAME_AMBIGUOUS`、`MEMBER_DATA_UNAVAILABLE`）即使后面成功也不可恢复——权限拒绝不是参数问题，重试无意义。
5. **不可恢复四**：替代调用没有被最终回答引用（`evidence_ids` 里没有它）不算恢复。
6. **incomplete 不受影响**：状态本来就不是 completed 的，语义不变。

## 动作层：结果未知与业务恢复（W08 语义，本周沿用不改）

1. 有 `executed` 行、没有 `result` 行 = **结果未知**：不能当成没发，也不能当成发成功；按幂等键和业务单号去营销系统查，以营销系统记录为准（本次评测 trace 里营销请求 83 条全部有记录、幂等键逐条对上，J/T 检查零问题）。
2. 发券：撤销按批次走 W08 的撤销流程；预算超限由 `limits.yaml` 的月度共享预算在提出侧拦截。
3. 打标签：动作号在营销系统的动作汇总可查（member_count 与 received 一致，B2 检查覆盖）。
4. 一次动作发了哪几次请求看 `result` 与 `queried` 行的 `correlation.span_ids`；trace 里营销系统请求和动作 span 并列。

## 与应急预案的衔接

- 回答层恢复失败（`PARTIAL_RESULT_CANNOT_COMPLETE`）只是该次任务不完成，不触发按停；批量出现（如本次评测的 validation 残留 10/48）才升级为版本问题，走回滚预案。
- 动作层结果未知必须人工按幂等键核对后才算处置完成，不允许跳过——这是「停止-恢复」后清理存量草案的一部分。
