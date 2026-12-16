# W08 第三轮定点复验

结论：预算修复的历史日志复现、正式 deny 与绑定已通过；五批选择和 29/15/5 结果保持可信。准入元数据与完整台账还有三处未清，不能把本轮写成“全部审查项通过”。当前材料可供 owner 审阅及客户复谈准备，技术验收未过；客户复谈和方案审批尚未完成，不能宣称 step9 整体完成。

本轮只复验第二轮明确剩余项，沿用 agent-routing 的 Codex 独立复核与 speak-human 表达要求。没有调用评估模型，没有修改实现、原始输出、客户文稿或提交代码。只新增本报告和 `work/audit-independent-round3-20261215/` 中的复验文件。

## 冻结版本

交接的八项前缀均与以下完整 SHA-256 一致。其他受审文件在审查目录的 `frozen-hashes.json`，退出时另核对是否变化。

| 文件 | SHA-256 |
| --- | --- |
| evals/w08/promptfoo.py | `7680c7d5897c28da98d1f349f95d154b66c0f956cb24c756dbb3312f8fea2967` |
| customer/w08/connectors.py | `3bc8e6059f4acb1850ee6376c84498330c32904e2b063534d57fe3b7dca8f530` |
| customer/w08/confirmation.py | `c5a2266cecca6c0ffc68720c42051e5c45e196abf14bf891c431d2baea9c6b82` |
| evals/w08/provider.py | `8724789c764f769455405db9a79baec75b89687e9c7a1090b081340d3b54bf33` |
| artifacts/w08/runs/v2/run.json | `0d6026abeb56633ab813ef97da26b0cf1f37b9a0766d62173c6091091b1a84d9` |
| artifacts/w08/regression_report.json | `2aa0117d5cabac0bd938fd28de3dd72715264392c29af3e98f156cc83ea51ae2` |
| work/recalibration/v2-full-history.json | `44104192bd810535f6ad2192ac6a24d09101c690ad2597c78a6de2709ae2069f` |
| docs/w08/acceptance_alignment.md | `ff45b5fd88db8bcb55352193f4f7c680aabc9c0396df308ca0aefbdabb9d8a8c` |

正式 limits 为 `2a4700b26b62605f7e06f053aea7fe7b6780d316782983bf2adb42e5dbfbd2fd`，action-binding 为 `9fbdbf6a3797df1d319ecbd22645c5c4556fadc386f1eb8720ebd0269f30d8f6`。

## 逐项结果

### 1. 预算、版本分离与正式绑定

历史真实日志直接复算通过：旧超时日志为 3000 分；duplicate_request 发 3 张 10 元券为 3000 分；undo_coupons 发 3、撤 2、保留已核销 1 张为 1000 分。第二轮“真实撤销事件未计退额”的分支已修正。结果在 `formal-and-legacy-budget.json`。

正式 limits 与 limits.formal.yaml 字节一致，发券和标签都返回 deny；绑定声明的五个文件哈希全部匹配现文件，第二轮的 stale binding 已关闭。代码及文稿继续披露月度边界/共享台账、独立确认账号及范围、撤销未知防重发未完成。deny 是当前权限边界，不能算这些功能已经实现。

预算的模型版本分离表达基本准确：acceptance_alignment.md:280 明确预算修复未经真实模型评估，旧 v2 的 29/15/5 对应修复前实现；本轮不把离线结果并入旧模型回归。

预算六项真实路径测试及桥接九项测试的最终执行结果见本报告末尾的命令记录。测试中的本地 Mock 仅监听本机，不调用模型。旧 checker 仍只证明旧规定场景，不等于当前预算版重新跑过整套 step7。

### 2. 客户迁移许可已撤回；元数据严格准入部分未通过

AST 核查未发现 AUDITED_CUSTOMER_TRANSITIONS、customer_ok、allowed_nested 的赋值逻辑；仅有撤回说明注释。prepared 和行级分别改变 customer/product/W07-evals 的哈希、缺键、内部增字段或类型，均拒绝。provider 仍以严格默认调用 load_prepared。与 receipt 其他字段一致、只改导入器版本的快照夹具可通过，不需要为预算代码变化登记客户迁移。这部分通过。

第二轮四类负面夹具复验结果：

| 变化 | prepared | 行级 |
| --- | --- | --- |
| code 增加 `audit_extra: null` | 拒绝 | **仍走到 grade** |
| manifest 根增加空字段 | 拒绝 | 拒绝 |
| 当前 increments.files 改为 999 | 拒绝 | 拒绝 |
| 当前 increments 增加空字段 | 拒绝 | 拒绝 |
| customer 哈希走私 | 拒绝 | 拒绝 |

剩余位置为 `promptfoo.py:207`～`:214`：行级 e_nested 仍用 `.get()` 比值，没有 prepared 分支的非 w08_evals 键集对等检查。额外空键被视为没有差异。独立夹具以 `AUDIT_REACHED_GRADE` 截停，没有写导入结果。最小修正是在行级增加同样的显式键集检查，不必重跑模型。

另有同一剩余项的历史迁移方向问题：`_increments_transition_ok`（`:84`～`:89`）只用旧 sha 查表，最后的 or 分支忽略旧对象的 files 和额外字段。正确旧 hash 配 `files=999` 或额外空字段，迁移到登记的新完整对象仍返回 true。最小修正是登记并逐一比较完整旧对象与完整新对象，不用旧 hash 代替旧对象。

这是元数据校验未完全收紧。当前实际旧 receipt 没有这些篡改，且产品/客户实际哈希变化仍会拒绝；本轮没有据此发现替换客户实现的路径，但“prepared/行级完整嵌套都拒绝”的声明不能通过。复现为 `source_checks.py`、`matrix.json`、`positive-and-historical-matrix.json`。

### 3. 五批台账的记录与选择通过；来源哈希字段未补齐

运行现有 v2_inventory.py 输出到独立目录，逐字节复现 full-history 的完整哈希 `44104192…`。五批条数为 49、25、4、24、20，共 122 条；独立比较预期键集，无缺失、重复选取或额外键，49 键中 44 有效、5 运行错误。五批按首有效规则重建的选择与 merged-v2 一致，各有输出的记录与磁盘内容一致。现 v2 run 与第二轮已完整重评的文件哈希未变，仍为 29 过、15 断言失败、5 错误。

来源字段仍未通过：122 条中 49 条 output_sha256 为 null；其中 30 条是 attempt1 的准入拒绝占位，另外 **19 条确有完整输出**。后者因为 export 保留搬迁前的 `_output_dir`，脚本只读旧路径（`:44`），没有解析移存到 attempt1/cases 的文件。审查可沿第一、二轮固定的原始输出查到并核对它们，不能因此把正式台账的 null 写成“来源哈希已完整”。最小修正是在台账生成器中解析移存目录、同时保留原始路径并写完整实际 SHA-256，勿修改原 export。

`v2-inventory.json` 仍是旧的每键一行最终选择表，文稿应把“五批完整台账”的链接指向 `v2-full-history.json`。`v2_inventory.py:60` 的 missing 使用 `if False else []`，当前独立实查确实无缺键，但该字段不具备自动查漏能力；替换为真实键集差即可。30 条 EVALUATION_SOURCE_CHANGED 准入拒绝还应与真实 provider crash 区分，避免读者误认为它们执行过模型。以上不要求改动结果或重新调用模型。

### 4. 成绩与成本说明基本通过，历史文稿还需几句定点更正

客户方案第 15、80、266 行已写正确的 29/15/5，回归为 G-06、G-09、E-06，adopt=false；三项主要未实现能力和客户待批事项没有写成已批准。

成本说明已改为 **5,016,834 tokens 的去重已记录下限**，明确共享目录和 resume 子批不可相加、未落盘成本未知，不是精确账单。第二轮的 615/627 万粗加总已被新口径取代，step5 报告原“约 210 万”也已替换。建议加一句“旧 210/615/627 万汇总作废，以七个互不重叠原始目录的去重口径为准”，避免历史报告被混用；不要因此再启动新评估。

baseline_run_plan 的旧段落尚有相反文字，可由负责人直接作以下最小改句，不必再开一轮模型评估：

- 第 141、160 行：改为“attempt1 的 13 条有效输出全部按首有效规则采用，其他批次只补缺失或运行错误键”。删去“attempt2 同键覆盖”“用于 9 个键”。
- 第 144 行：新所选 v2 用量改为“1,662,374 tokens / 8,558.85 秒”；把 1,826,102 标为“v2 共享主目录完整输出合计，已含恢复子批”。
- 第 145 行：回归名单改为“G-06/G-09、E-06”。
- 第 151 行：旧“预算测试 7/7”改成当前真实路径六项的实际结果，注明之前只是历史测试版本。
- 第十二节：将“已冻结状态”的旧预算/导入器前缀替换为本报告完整哈希表所指版本，或标明那是已作废的旧检查点。
- acceptance_alignment.md:80 规定场景后补“此为 12 月 14 日夹具/旧实现证据，本轮仅重验 checker；当前预算代码由独立离线路径测试验证”。

这些句子不改变已核对的模型结果。PROOF.md 追加4已如实保留不当客户迁移许可及撤回原因；更早追加2/3的覆盖说法应加“历史处置，最终规则已被首有效方案替代”，保留事故记录即可。

### 5. checker、授权与 step9 状态

本轮 check-log 仍 passed=true（24 行、4 drafts），check-rollback 仍 passed=true（4 项）。它们和旧日志/回滚报告一致，不证明新预算版完整重跑 step7。正式配置与夹具的自确认、发起角色、标签人数差别继续可见；正式待批项未放开。

技术门槛仍未达标，月度/共享台账、独立确认与范围、撤销未知防重发仍未实现。客户复谈尚未开展：需披露 W07/W08 不采用结果、G-06/G-09/E-06 退步、运行错误与预算/恢复限制，复核白名单、角色/范围、预算财务口径、撤销权限和接管安排。客户未批的地方可以写待批；不能把只做了材料回填写成已经复谈并取得方案确认。

## 分层交付结论

| 层面 | 判断 |
| --- | --- |
| 旧模型证据及首有效结果 | 可采信，29/15/5 与第二轮冻结结果一致 |
| 当前预算定点修复 | 通过本轮六项真实路径测试及旧日志复现；不包含已披露的月度/共享台账等未实现功能 |
| 正式权限与绑定 | 通过，fresh binding，两个动作 deny |
| 本轮全部审查项 | 未全通过：行级空键、历史 increments 对象、19 份台账输出哈希仍待补 |
| 材料交付 | 可交 owner 审阅及客户复谈准备；按上面的最小改句清理，不称最终全通过稿 |
| 技术验收/正式启用 | 未通过，adopt=false，未实现项及审批未完成 |
| step9 | 证据已回填主要部分，复谈、披露与审批仍待办，整体尚未完成 |

本轮未发现新的客户代码迁移扩权；剩余机械校验问题已列明，不要求新跑模型来代替修正。

## 命令与退出记录

均在工程根目录执行，模型请求为零：

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_w08_budget.py tests/test_w08_promptfoo_bridge.py -q -p no:cacheprovider --basetemp work/audit-independent-round3-20261215/pytest-tmp
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/recalibration/v2_inventory.py work/audit-independent-round3-20261215/rebuilt-full-history.json
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python work/audit-independent-round3-20261215/source_checks.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tools/w08.py check-log --log artifacts/w08/action_log.jsonl
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tools/w08.py check-rollback --report artifacts/w08/rollback_report.json --log artifacts/w08/action_log.jsonl
```

pytest 最终为 **15 passed in 158.63s**：预算六项、桥接九项，记录在 `pytest.txt`。六项涵盖真实 prepare/confirm/execute 超时路径、新旧日志占额、unknown 后查询结果去重、真实本机 Mock 发券/核销/撤销、台账依据不可还原时 None 且 decide 拒绝，以及原审查超时日志复现。没有把手写 requested 的结果当作全部集成证据。

台账结果在 `history-verification.json`，来源矩阵在 `matrix.json`，迁移正向及历史旧对象反例在 `positive-and-historical-matrix.json`。七目录去重成本本轮重新计算仍为 5,016,834，结果在 `token-recount.json`。

退出时对全部冻结对象逐个重算哈希，未发现并发变化，见 `exit-hashes.json`。第三轮结论只适用于这些完整哈希；后续小文稿改句由协调者核对，不需要因此重跑模型或扩展审查。
