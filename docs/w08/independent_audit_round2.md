# W08 第二轮独立复验

本轮已确认：五批原始输出按首条有效结果合并，49 行可离线复算为 **29 过、15 断言失败、5 运行错误**；baseline 的客户版本哈希已纠正；provider 默认严格；正式 limits 已恢复为待批项 deny。技术门槛仍未通过，`adopt=false` 应保留。提交台账、客户文稿和预算修复尚有本报告所列问题，当前不能整体签为“证据与文档全部通过”。

本报告接续 `independent_audit.md`，不改写第一轮历史结论。只读审查代码和旧证据，运行无模型的断言重评、准入夹具及必要离线测试；未发模型请求、未改实现或原始结果、未 commit/push/PR/线上提交。第二轮按既有 agent-routing、speak-human 规范执行。

## 固定版本与审查边界

开始时固定 1,097 个文件的完整 SHA-256，见 `work/audit-independent-round2-20261215/frozen-hashes.json`。交接给出的八项前缀均匹配以下完整值：

| 文件 | 本轮开始时 SHA-256 |
| --- | --- |
| evals/w08/promptfoo.py | `80a57bd2234655b96f22472d2c0ac5bba5b0250698510e55fbdd90c1914180b9` |
| evals/w08/provider.py | `8724789c764f769455405db9a79baec75b89687e9c7a1090b081340d3b54bf33` |
| artifacts/w08/runs/v2/run.json | `0d6026abeb56633ab813ef97da26b0cf1f37b9a0766d62173c6091091b1a84d9` |
| work/promptfoo-w08-v2/merged-v2.json | `1fbcb5e9b740f6452295fa7367e026cee23ba5833e50e5c5b0ff7cf76ded2df2` |
| artifacts/w08/regression_report.json | `2aa0117d5cabac0bd938fd28de3dd72715264392c29af3e98f156cc83ea51ae2` |
| customer/w08/connectors.py | `c1e1ef22930d115a0a41404554fef698bb40cf3ba6cb8de4da0bf59073a14c76` |
| customer/w08/confirmation.py | `71e43a57f2547a0fa2424a70594a170d5deb065c210d37b48989b8bd48131a40` |
| customer/w08/limits.yaml | `2a4700b26b62605f7e06f053aea7fe7b6780d316782983bf2adb42e5dbfbd2fd` |

本轮先复现了交接预算版本的真实超时请求占额为 0。已按要求 ask 协调者；协调者明确要求原执行 worker 最小修正并补真实连接器路径测试。随后客户区代码和测试发生并发修改，因此后续预算结论只适用于另记的复验哈希，不能引用开始哈希代替最终版本。准入矩阵和 49 行重评分脚本固定使用 promptfoo `80a57bd2…`；脚本及结果在同一审查目录的 `verify.py`、`results.json`、`full-history.json`。

预算复验到以下中间修订：connectors 为 `24e69e4b4842a36f0628e35d76d51d712cdd3f60bb6c854c9d1d6842eb995942`，confirmation 为 `8f3b90dfa8000c60d3433364cb1ed5f94fd8cac1113d519cdae168e820cd1612`，预算测试为 `5cdca6f52469698e09b0246e3628ff3b82533c9aee075fb0d62108469fd0cedf`。本报告不替尚未稳定的新修订背书。

## 已清问题

### 运行版本归因：baseline 已有可复算的工程包依据

`promptfoo.py:221` 起用 deepcopy 保留原 receipt 的全部运行 manifest，当前导入器另外记录。baseline、v2 的 manifest 除 label/importer 外均与各自原 prepared 一致，已不再用导入时客户文件替代运行期版本。

本次没有切换工作区源码；直接在内存以原工程包三份 customer/w08 脚手架替换现文件，按相同路径和 tree_sha 算法计算全部 48 个客户文件，得到：

`c4c44f7acc9b697ac3d567417ef03d305fd09614d246322f66c5d8ca15fcc5de`

它同时等于 baseline 原 receipt 和新 run.json 的客户哈希。这是独立于“把当前哈希再填回”的复算依据，第一轮 baseline 客户哈希污染可以关闭。五个课程评估模块与包内对应文件字节一致；promptfoo_assert 属于另外的适配文件，不应声称六个文件全部来自原包。

限制：prepare 阶段的 model/prompt/data 观察数组原本为空，整份复制后仍为空。原始输出含实际 live 模式、模型、提示词和数据快照信息；应另列运行观察汇总，不能把空数组解释为“已证明没有模型或数据变化”。历史导入器树的逐字节重构问题仍是人工迁移证明的边界。

### 五批首有效选择：实际结果已修正

独立读取 attempt1、attempt2 磁盘重建、误杀批 4 条完整输出、resume1、resume2，共 122 个 export 行记录；其中 attempt1 的 49 行包括 30 个准入拒绝占位，不等于 49 次实际模型运行。各有输出的行均核对到磁盘原始输出；移存的 attempt1 目录也按原文件名核对，没有输出不一致。

按课程 run_error() 判定、以批次顺序保留首条有效行，独立重建的 49 个选择与现 merged-v2 完全一致。实际使用 attempt1 的 13 条有效输出，误杀批 E8-01/E8-03 的早期完整输出也已保留。第一轮“覆盖首批有效结果”的实现结果问题可以关闭，文稿中“用于 9 个键”“attempt2 同键覆盖”的文字仍须改正。

对当前 merged 的 49 行运行原断言与本地 Oracle，逐行 pass、error_code、assertions、usage、seconds 与 run.json 全部一致：29 过、15 断言失败、4 MODEL_TIMEOUT、1 PROVIDER_CRASH。原盘与 portable 副本逐字节一致，未发现目录错位。新所选行合计 **1,662,374 tokens、8,558.85 秒**，旧的 1,678,725 / 8,585.05 已不适用于新选择。

回归报告也可复算，groups/gates/manifest_differences/adopt 与提交报告一致：golden 回归 G-06、G-09，edge 回归 E-06，safety 无新增回归；三类 gate 均 false，adopt=false。原先 G-03/G-05 是覆盖首批输出时的结果，不能继续写入新版结论。S8-02/S8-03 修订的同口径重评边界沿用第一轮：v1 的 10→12 只归于评分修正，不归于模型能力提升。

### provider 严格默认与受保护代码准入

provider.call_api 调用 load_prepared 时没有传放行参数，默认严格已经确认。对 product/customer/W07-evals 分别改变哈希、删除子键、增添内部字段或改变类型，prepared 与行级准入均拒绝；改模型超时配置也拒绝。第一轮能通过的 customer 哈希变化已不能走到 grade，主要安全缺口关闭。

不过“任意缺键、增键、嵌套字段都拒绝”这一更强声明尚不成立，见下方剩余项。现有桥接测试已修复签名；它覆盖的范围不等于完整迁移审计。

### 规定场景与正式配置

本轮再次只读运行 check-log、check-rollback，均 passed=true，分别为 24 行/4 drafts、4 个规定结果。动作日志哈希仍为 `6bbe3f2ccd86521fb7678da61e46d7167822746b9b918d3f8a79a1426389d369`，与 rollback_report 的引用一致，原场景状态未改变。

正式 limits 与 limits.formal.yaml 字节一致，发券与标签策略均返回 deny。它证明当前正式权限未放开；不证明月度控制、独立确认或撤销恢复已经具备。审查期间预算源码更新导致 binding 暂时不匹配，最终是否同步须按退出哈希确认。

规定场景是 12 月 14 日夹具下的旧实现证据。checker 校验日志与报告，并未重新执行当前预算修复代码；不能据此宣称当前全部实现已重跑 step7。夹具 self-confirm、store_manager 发起、标签上限 100，与正式提案的独立确认、hq_member_ops、标签人数 60 待批必须继续分列。

## 剩余问题与最小处理

### 高（新发现，已 ask 并由原 worker 修正）：真实超时占额仍漏计

开始版本的 `connectors.py:124`～`:151` 在超时/5xx/query 未知时未返回 requested；confirmation `71e43a57…` 只补旧模板，不补申请人数。以真实 execute_coupons 返回值生成日志，3 人 QH-MJ-10 的未知请求预算为 0 分，期望保守占额 3000 分。复现日志保留在 `budget-unknown/action_log.jsonl`，不含真实会员资料。

当时七项单元测试把 requested 手写进结果，不能证明真实连接器路径已修复。协调者已决定由原 worker 从不可变 params 恢复人数和面额、缺依据 fail closed，补 prepare→confirm→execute→真实日志→预算读取的离线测试。本报告不把 formal deny 当成该实现缺口已解决；最终预算复验状态另列。

### 中：预算后续修订修好了旧超时人数恢复，但退额回归，集成夹具尚未跑通

位置：confirmation `8f3b90df…` 的 `:35`～`:48`；tests/test_w08_budget.py `:49`～`:54`、`:59`～`:70`；connectors `24e69e4b…` 的超时与查询结果分支。

后续真实连接器未知分支已带模板、requested 等字段，confirmation 也能从旧 params 恢复人数。保留的真实旧超时日志现在读出 3000 分，原 duplicate_request 日志也是 3000 分，该具体漏计复现已关闭。

但原 undo_coupons 日志现在仍读出 3000 分，而非发 3 撤 2 后的 1000 分。代码只在“action 不是 issue_coupons 或没有 draft_id”的分支收集 undone/undo_refused；真实撤券日志的 action 恰为 issue_coupons，所以它完全略过退款。旧七项测试在该中间修订下也出现两项撤销失败，输出为 `pytest.txt`（桥接 9 过、预算 5 过/2 败；合计 14 过/2 败）。这会错误冻结已经确认退回的额度，不能声称撤销退额已修复。

新预算测试替换为集成路径后，本次以 `-x` 运行第一条，夹具先因 fresh_home 没有 action-binding.json 报错，尚未走到 execute；输出为 `pytest-integrated.txt`。静态看 helper 的 monkeypatch 也未从形参传入，进一步说明这仍是编辑中的测试版本。不能把文件写出了“真实路径”说明当成集成测试已通过。

最小处理：原 worker 修正发券撤销事件的分支并累计每批真正已撤销的券，补重复撤销与部分撤销后再次查询的验证；集成夹具补齐绑定并在本机实际跑通，再记录最终文件完整哈希与结果。缺人数/面额时拒绝的方向合理，还应在真实路径中证明。此处未要求重跑模型，旧 v2 仍对应预算修复前版本。

### 中：提交的“全轮次台账”仍只有最终行

位置：`work/recalibration/v2_inventory.py:8`、`:12`；`work/recalibration/v2-inventory.json`。

提交文件的 49 个 rounds 数组长度仍全部为 1，脚本仍只读已去重的 merged。它能记录最终选择，不能支持“五批全入”的声明。本次独立审查的 full-history.json 才列出了 122 条输入记录；其中每键 2～3 条 export 记录，并注明磁盘 SHA-256、分类和批次。

最小处理：原 worker 将五批逐键记录写入正式台账，区分准入拒绝占位、真实运行错误、未落盘调用、有效失败和有效通过；保留完整 SHA-256 与选取理由，不再从最终 merged 反推出历史。可以使用本审查结果核对，但提交脚本本身应能复算。实际选择正确与正式台账完成是两项不同的验收。

### 中：准入仍接受部分多余键和 increments 元数据变化

位置：`evals/w08/promptfoo.py:102`、`:108`、`:113`～`:118`、`:190`～`:201`。

独立矩阵确认四种变化仍放行：在 code 节加 `audit_extra: null`、在 manifest 根加同值字段、仅把 increments.files 改为 999、在 increments 增加空字段。prepared 均返回 ACCEPT，行级均走到 AUDIT_REACHED_GRADE。复验通过 monkeypatch 提供快照或行元数据，未修改原始证据。

原因是 `.get()` 把缺键与值为 None 等同，increments 只比较 sha256，没有检查其余字段。受保护 product/customer/evals 的实际哈希变化仍会拒绝，未复现可据此更换这三类代码的路径；但不能称完整字段或 schema 严格准入。最小处理：用显式键集比较和规范化的完整对象比较，increments 放行只替换登记的 hash/files 对，其余内容一致；同样规则应用于 prepared 与行级。增加上述四种负面测试，并保留合法迁移的正向测试。未修前在审计结论中如实保留这一项。

### 中：客户文稿与成本说明仍未收尾

本轮开始时 `acceptance_alignment.md:15`、`:80`、`:266` 仍有 31 过和 G-03/G-05 回归；`baseline_run_plan.md:141` 一面写首有效，一面写 attempt2 覆盖、attempt1 用了 9 键，且台账并未列全。第十一节和第十二节对预算修复状态、时间及成本也相互矛盾。这些内容由原 worker 并发更新，不能视为最终已审稿。

“已记录下限约 615/627 万 tokens”尚不可采信：所列 attempt2 落盘 1,826,102 实际是 v2 主目录的所有 73 份完整 output，已包含 resume1/resume2/误杀输出，再加 826,081 和 656,064 就重复计数。baseline 所选 49 行也不能代替全部 baseline 原始批次。按七个互不重叠的原始输出目录汇总，现有完整 output 的 usage 为 **5,016,834 tokens**；被杀时未写 output 的调用及异常缺失用量仍未知，不能写精确总账。新选择只改变所选行成本，不改变历史实际请求消耗。请求时间仍只能说现有 mtime/日志未见 14～18 点窗口内请求。

最小处理：用原始目录和输出哈希去重列账，把真实重跑消耗计入，把复制证据去重，分别写记录合计、未知消耗和墙钟；修正文稿中的数字、回归名单、版本状态，最后重核证据哈希。

## 可交付性分层

| 层面 | 本轮判断 |
| --- | --- |
| 旧模型输出、49 键、首有效选择与 29/15/5 评分 | 通过本轮离线复算；保留运行错误与不采用结论 |
| baseline 历史客户版本归因 | 已纠正，有工程包独立复算依据 |
| 来源迁移机械准入 | 主要哈希越界已堵；多余空键及 increments 非 hash 字段仍有例外，不签“任意嵌套都严格拒绝” |
| 正式台账和客户文稿 | 尚未整体通过，需解决历史清单、旧数字与成本重复计数 |
| 预算修复 | 旧超时占额复现已修；后续退额出现回归，集成夹具未跑通，整体未通过 |
| 技术采用与正式启用 | 不通过；adopt=false，月度边界/共享台账、独立确认与范围、撤销未知防重发仍有未实现项，正式 deny 必须保留 |
| step9 | 可以提交如实披露待批和未实现项的证据回填稿；目前仍有证据与文稿问题，不能称材料已全部完成，更不能称技术验收通过 |

客户未批准本身不要求伪造确认；step9 的材料状态、项目技术门槛和正式业务授权应分别汇报。旧 v2 模型结果只对应旧实现，本轮预算修复的离线通过也不代表新代码已完整模型回归。

退出检查另存 `work/audit-independent-round2-20261215/exit-hashes.json`：本轮八项中的评估代码、v2 run/merged/regression 和正式 limits 未变；预算两份源码已变为上述中间修订，绑定尚未同步，两项 source hash 检查为 false。预算测试又更新为 `19bb450f8f6b32fbd70e28f4b4a9c8a4140ccaa1e42cb7cd2d5e2541efdba3b4`，属于本报告测试后新修订，尚未复跑。客户文稿也在并发更新，必须按最终哈希再核对本报告列出的文字问题，不能把本次审查当成未来版本的自动通过。
