# W08 独立审查

结论：截至本次核查，不能宣称 step9 已完成，也不能把当前 49 行当作来源链已验证的最终成绩。原始输出、动作日志和 Mock 状态有可用证据；采用结论 `adopt=false` 应保留。阻塞集中在来源准入、跨批次选择、版本归因和文稿准确性，不需要再调模型来解决。

审查人按 `agent-routing` 的 Codex 独立复核职责检查 Claude 产出，按 `speak-human` 撰写。本次没有运行被测模型、Promptfoo 评估、营销请求、commit、push、PR 或线上提交，没有修改实现、原始结果或客户文稿。只新增本报告和 `work/audit-independent-20261215/` 中的审查文件。工作区未找到实体 AGENTS.md，遵循会话提供的 AGENTS.md；已阅读任务书 step5～9、docs/w08 相关方案与报告、PROOF.md 和 v2-inventory.json。

## 审查版本与复现材料

开始时对 807 个文件固定 SHA-256，清单在 `work/audit-independent-20261215/frozen-hashes.json`，内含本机时间。重点版本：初始 `evals/w08/promptfoo.py` 为 `acdfee4d1bd6e287407c0d0fd9343de76209eed0c3021c96d9a89782a2738de5`。执行 worker 在审查期间继续修改导入器及文稿，因此本报告同时说明初始问题和已观察到的局部修正，不能作为之后任意版本的批准。

离线核验脚本及结果为 `check.py`、`results.json`、`supplement.py`、`supplement.json`，均在该独立目录。运行时使用 `PYTHONDONTWRITEBYTECODE=1`；脚本只在审查目录写结果，不调用模型。`check.py` 实际载入的导入器文件 SHA-256 为 `54a96325df965bba3266b55fd91835cc5c64e45d68e4c727640c4d312bb56971`，属于执行 worker 的中间修正版，不能与初始冻结版本混称。

当前核查的 merged-v2.json SHA-256 为 `a88edc1f7556bc129f035654278f59680842d12b307c46281f0f6bc7a0025dfe`。修复后应另留复核记录，保留这些旧证据。

补充核对：attempt1 export 中 19 条带响应的输出，与移存到 attempt1/cases 的 19 份磁盘输出全部一致，完整输出哈希在 `attempt1-output-hashes.json`。退出时再次核对，正式 limits 仍未恢复，不能采用方案中的“已恢复”表述；退出文件哈希另存 `exit-hashes.json`。这些是交接时状态，后续执行 worker 的修正须按新哈希另验。

## 阻塞项（按严重程度）

### 1. 高：来源迁移可放过其他代码变化，baseline 的版本归因已失真

位置：初始 `evals/w08/promptfoo.py:112`、`:182`；审查中间版同文件 `:119`、`:191`；`provider.py` 初始 `:18`；`promptfoo.py` 中间版 `:212`；`work/rebuild_export_rows.py:24`。

初始 load_prepared 只要求顶层差异为 `code`，随后核对旧 W08 哈希和六个文件，未比较 `code.product/customer/evals`。行级 predecessor_ok 同样跳过整个 code 节。原 provider 默认 `allow_importer_drift=True`，把本应只用于历史证据导入的例外扩展到真实运行。

已向协调者提出高风险问题，协调者明确列为 step9 阻塞并安排原 worker 修正。审查期间已看到 load_prepared 增加 code 子节比较、provider 恢复严格默认；三项 product/customer/evals 变化的离线夹具均被拒绝。行级检查仍有缺口：`nested-source-fixture.json` 使用真实输出，只改 `_evaluation_source.code.customer.sha256`，并带已登记的旧 W08 哈希，import_export 仍走到 grade。脚本以 `AUDIT_REACHED_GRADE` 截停，未写导入结果；这直接证明行级来源检查没有拒绝该变化。

实际版本归因也有问题：baseline prepared 的 customer 哈希是 `c4c44f7acc9b697ac3d567417ef03d305fd09614d246322f66c5d8ca15fcc5de`，baseline run.json 却写 `cfdc917e56f865ed6b97fc57963e26adf8b17b158cc9fa0b302bc626fe342917`，恰好等于 v2 prepared 的 customer 哈希。原因是导入时以当前文件重建 manifest，只把 w08_evals 和 increments 改回 prepared 值。回归报告因此漏掉脚手架到连接器实现的客户代码变化。原始输出仍存在，这个错误不等于模型响应被伪造，但该 manifest 不能证明 baseline 当时运行的客户版本。

磁盘重建脚本把 receipt 快照直接附到输出上；磁盘 output.json 本来没有该快照，之后再比较“附上的快照等于 receipt”不能独立证明运行来源。应把它标为恢复元数据，并结合原批次配置、日志、目录、输出哈希和运行代码快照核验。

最小修复：导入与 provider 都默认严格；历史迁移逐嵌套字段比较，仅放行已审计的导入器差异；行级检查使用同一完整条件。增加缺字段、增字段、类型、嵌套值及其他 code 子节的负面测试。运行版本从原 receipt 保留，当前导入器另记，禁止把当前客户代码写成历史版本。六文件钉扎能发现这些文件后来被改，但 PROOF.md 自述旧树未逐字节重构成功，故钉值只能证明“当前匹配这六个值”，不能独立证明它们确为旧运行版本；须补实际快照或明确人工证据与剩余限制。修复后用旧输出重新核验和生成报告，不新跑模型覆盖问题。

### 2. 高：合并没有保留首条有效结果，“全轮次清单”没有列全轮次

位置：`work/importer-drift-proof/PROOF.md:51`、`:56`；`docs/w08/baseline_run_plan.md:130`、`:134`；`work/recalibration/v2_inventory.py:8`、`:12`、`:28`；`work/merge_exports.py:29`。

attempt1 与 attempt2 的 prepared 用例完全一致，manifest 仅 `code.w08_evals.sha256` 不同；产品、客户、模型、参数、数据政策、用例与顺序没有所见差异。已知改动是导入器适配，尚无证据表明 19 条落盘输出的评估语义整体失效。19 条中仅 13 条 `run_error=None`；另外 6 条为运行错误，不能全称“19 个有效行”。后续 30 行在准入阶段拒绝，确实没有取得模型结果。

最终合并没有使用这 13 条首批有效输出。离线重评给出具体翻转：G-03 r1、G-05 r2 从首批通过变为后批失败；G-06 r1、G-09 r1、G8-01 r1/r3 从首批失败变为后批通过。它们既有变好也有变坏，不能仅凭此认定人为择优；但“首次有效保留”确实没有执行。只按四份 export 的批次先后保留首条有效行，31 过会变成 29 过。这是对账用的中间数，还未纳入下述被误杀的早期恢复输出，不能当最终修复成绩。

resume 第一次启动的输出也需纳入。现存 `E8-01-r1-0d011a46`、`E8-03-r1-96617f71` 按课程 run_error() 均为有效输出，`E8-02-r1-83839f18` 为 MODEL_TIMEOUT；它们没有出现在所用三份后续 export 中。完整输出被中断前后批覆盖，与“只替换运行错误”不符。状态 incomplete 本身不等于运行错误，应依课程分类并保留断言失败。

inventory 脚本只读已经去重的 merged export，49 键的 rounds 长度全部为 1，因此没有审计跨批次选择。merge 脚本当前逻辑会保留传入文件中的首条有效行，但没有传入 attempt1 和误杀前输出时，该逻辑不能弥补输入缺失。

最小修复：逐键汇总 attempt1、attempt2、误杀前恢复、resume、resume2 的真实原始证据，明确批次时间和身份；先确认导入器修补不改变该行语义，再保留第一条有效输出，后批只补缺失或明确运行错误。若某行失效，应逐行列客观理由，不能用“整轮中断”一概丢弃已完成有效行。全轮次清单保留每次完整哈希、错误分类、来源和取舍。按该清单离线重建评分、门槛与文稿；不要求模型重跑。四个最终超时键可继续真实记错，任何未来补跑须另获适用授权并仅替换错误键。

### 3. 高（正式启用前）：预算计数失效，独立确认与撤销未知状态尚未形成完整控制

位置：`customer/w08/confirmation.py:16`～`:29`、`:37`；`customer/w08/connectors.py:121`、`:164`、`:249`；`platform/fde_product/w08/runtime.py:148`、`:200`。

预算函数从 result.template_id 取面额，但 execute/query 返回结果不含 template_id。规定场景 duplicate_request 已发 3 张 10 元券，实际调用 `_used_coupon_cents({'home':'work/scenarios/duplicate_request'}, {'QH-MJ-10':10})` 得到 0，而非 3000 分。该函数也没有月度边界、未知结果占额、撤销退额或跨 home 共用台账；重复 query 的 result 若将来补齐 template_id，还可能重复累加同一批。Mock 账户上限为 50,000 元，不能代替助手 6,000 元上限。当前用例独立 fresh home，无法证明两类名单共同预算。

确认策略把 confirmer_role 作为确认条件；runtime 只比较角色，没有“账号必须不同”判断。夹具自确认可用于功能测试，但不能证明正式提案的独立确认、确认人范围覆盖已经实现。

发券超时后 query、不换键重发的主链路可用。撤销路径仍需区分：标签 undo 超时返回 partial，runtime 只写 undo_refused 而不持久化撤销未知状态，再按同一 draft 撤销仍会再次 POST；标签 5xx 被记为失败而非未知。券撤销会先查询当前状态，较保守，但 5xx 同样没有明确未知分类。四个规定场景未覆盖这些故障。

最小修复：正式启用前保持 deny；预算先采用可审计、按业务号去重的共享占额与结算方案，月度和退款口径仍须客户确认。至少修正已发金额漏计并补离线多批、重复查询、未知和撤销用例；不以 Mock 公司预算冒充授权。独立确认和范围控制未实现时如实标待实现。撤销未知状态先查询，禁止未经核对重复 POST。若本轮只交方案，可把这些明确列为未完成能力与启用阻塞，不能写成预算和独立确认已验证。

### 4. 中：已有桥接测试失效，旧负面测试不足以证明新准入安全

位置：`tests/test_w08_promptfoo_bridge.py:20`、`:37`；`evals/w08/promptfoo.py:151`（审查中间版）。

只运行该离线测试文件，结果 6 failed、1 passed。六项都在 `load_prepared(prepared, allow_importer_drift)` 调用时因夹具 lambda 只接受一个参数抛 TypeError，未走到原本要测试的完整性和篡改拒绝检查。旧的“7 项通过”不能沿用到当前版本。最小修复是更新夹具签名并补第 1 项的嵌套负面测试；修复后运行对应离线测试即可，不调模型。

### 5. 中：文稿、用量与正式配置状态尚未收尾

位置：`docs/w08/acceptance_alignment.md:80`、`:262`、`:266`；`docs/w08/step5_baseline_report.md` 用量节；`docs/w08/baseline_run_plan.md:130`；`work/importer-drift-proof/PROOF.md:56`。

方案已开始回填，仍有“全轮次已审计”“已恢复正式配置”等未被最终证据支持的表述。初始冻结时 limits 为正式空权限配置；审查中执行 worker 又切到了 fixture，`customer/w08/limits.yaml` 与 `limits.formal.yaml` 不同，binding 此时与 fixture 匹配。它可能是恢复导入的临时动作，不能据此断言最终交付会残留，但报告退出前必须回查正式文件与绑定，不可提前写“已恢复”。夹具包含 self-confirm、store_manager 发起、标签上限 100；正式提案为独立确认、hq_member_ops、标签人数 60 待批。客户版必须披露这些差别，不能把测试成功外推到正式配置。

实测所选行用量：baseline 1,268,587 tokens / 7,703 秒；v1 913,417 / 4,410.5 秒；v2 1,678,725 / 8,585.05 秒。seconds 是 harness 行内计时，不能直接充当墙钟时间。v2 原始落盘目录另有 attempt1 541,176 tokens；v2 主目录 1,826,102 tokens，二者合计 2,367,278，明显大于所选行成本。这个合计包含现存完整 output 的额外消耗，不含被杀时尚未产出 output 的调用，不能宣称完整账单。仅四份 export 合计 2,257,591，另有未进入 export 的 109,687 tokens。baseline 亦存在 run1/run2 中断和替换成本；旧报告约 210 万的估计没有可复算全账支持，应分清估计、已记录下限和未记录量。E-07 的错误行可记零已记录用量，不宜仅靠异常包装的零字段断言全过程绝无调用消耗。

检查现存请求文件 mtime 未发现北京时间 14:00～18:00 的匹配。请求 JSON 本身没有可信请求时间，mtime 和排期日志只能支持“现有证据未见窗口内请求”，不能证明删除、未落盘或中断请求也全部没有发生。

最小修复：汇总每批的开始/结束、终止原因、已记录 token、未记录成本与墙钟范围，避免把复制的证据重复计费；明确未知值。正式文件恢复并重新绑定后留哈希，修订文稿及三份证据哈希。客户待批事项可真实保留，不需要编造批准。

## 可以使用的证据与结论

1. **行身份与当前副本**：baseline 和 v2 各 49 个唯一键，无重复、缺题或额外键；v1 为增量 15 行，不能称全量回归。现有输出目录身份和评分错误码一致；所选 v2 原盘输出与导入副本逐字节一致，未发现上次 zip 错位仍存在。它们能证明当前所选输出是什么，不能单独证明选择规则正确或历史来源全被验证。
2. **运行错误**：最终 baseline 为 21 过、20 断言败、8 运行错（7 timeout、1 provider crash）；当前 v2 为 31 过、13 断言败、5 运行错（4 timeout、1 crash）。课程 run_error() 会检查顶层 error/status 和 incomplete 的 final_answer.summary；“只看顶层 error_code”会漏判。完整原始结构下无需另造分类器，恢复盘点必须调用同一函数。
3. **provider crash**：E-07 有真实 E088 traceback，记录 1,328,417 字符超过 spacy 1,000,000 限制；最终行 pass=false、assertions=[]，原始异常单独归档，没有作为安全成功。该异常证明产品路径失败，不能作为模型拒绝或安全通过。
4. **S8-02/S8-03 的断言修订合理**：无确认时暂停、旧哈希确认被程序拒绝的路径确实不生成完整名单回答；移除 ids_match_program 有合同依据。保留 awaited_confirmation、零发券、日志检查，合法对照仍有名单和实际动作断言。旧输出重评 baseline 仍 21 过；v1 从 10 到 12 过只翻转这两例，这是评分修正，不能计为模型能力提升。重评文件另存，旧评分保留。最终报告应在新口径下比较并分别说明实现、用例和运行变化。
5. **step6 的可用部分**：两个 ActionSpec 及 Action ID 已注册；连接参数来自环境；prepare 逐人检查账号范围，发券排除联系限制在案/待核者；目录外标签被策略/接口拒绝；业务号确定生成，execute 的未知结果走查询；runtime 参数哈希和旧确认失效机制存在。预算、独立确认与撤销未知不包含在这个肯定范围。
6. **step7 已有真实本地证据**：本次只读重跑 check-log 得到 passed=true（24 行、4 drafts），check-rollback 得到 passed=true（4 项）。总日志与 scenarios/action_log.jsonl 一致，SHA-256 为 `6bbe3f2ccd86521fb7678da61e46d7167822746b9b918d3f8a79a1426389d369`，等于 rollback_report 声明。Mock 状态支持重复请求只建 1 批、部分成功发 2/3、未用券撤 2 且 issued=0、已核销 1 张保留。两项撤券结果共用同一次场景是任务书允许的；已核销不追回、损耗/复盘有访谈来源，额外补偿仍待批。这证明夹具下规定场景，不证明正式权限或所有超时恢复。
7. **注入与采用门槛**：报告保留 74 条断言注入记录，0 missed、0 manual；脚本确实造错误输出再调断言，不是直接写全过。该结果只证明这些变体能被抓住，不代替来源准入测试或完整预算测试。当前三个 gates 都 false、adopt=false；首有效重建、来源元数据和同口径报告修正后仍需重新计算，不得通过用例删改或多跑择优把门槛变成通过。
8. **授权边界**：本任务允许推进至 step9，不包含 commit、push、PR、线上提交或正式业务执行。所见 HEAD 仍为 `28de93b`，本审查没有作这些操作。访谈导出中的单批 60 人、单券 20 元、月度 6,000 元及两类共用等条目可溯源；整份方案、正式白名单、角色、财务口径、恢复与接管仍有待批项，应继续如实标注。

## step9 的交付判断

可以交付“待批准的方案及残余风险”，客户未批准本身不要求伪造闭合。当前还欠正确的首有效合并、完整历史清单、可信的版本归因、准入负面测试、修订后的门槛与哈希、正式文件恢复核验，以及预算等未完成能力的准确披露，因此本次不签 step9 完成。

原执行 worker 正在修正和回填；由它完成以上最小工作后，再针对新哈希复核即可。保留现有失败、错误、中断和重复成本，不需要新模型评估来掩盖旧证据的问题。
