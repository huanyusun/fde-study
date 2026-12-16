# W08 访谈规则与额度审计（只读核查）

> 核查范围：`course-materials`、`docs`、`notes`、`artifacts`、`contracts`、`tools`、`platform`。只读，没有开访谈、发消息、结束会话或调真实模型；没有 commit/push；原始 JSON 未改。Orca 当前浏览器未启动，未导航到访谈页，未读取页面提示。

## 一、六问六答

| 问题 | 结论 | 证据等级 |
| --- | --- | --- |
| 每角色每周几场 | 最多 2 次正式访谈 | 官方规则 |
| 单场上限 | 12 条访谈者消息（提问，含收尾复述） | 既有项目记录 + W8 观察 |
| 计数方式 | 只算访谈者发出的 `user` 消息；开场（assistant）和回答（assistant）不计；复述计入 | 既有项目记录 + 观察 |
| 达到上限是否自动结束 | 观察到 12 条后按钮禁用、会话 `ended`；是否系统自动结束，机制未证实 | 实际观察 |
| 导出是否要求结束 | 不要求；`state=active` 时也能导出 | 官方契约 + 历史导出 |
| 失败返还与剩余额度字段 | `charged` 布尔；`false` 只证明未计入，是否返还要结合失败状态，不能由 `false` 反推原因；导出没有剩余次数字段，剩余只在页面 | 契约 + 观察 |

## 二、规则来源：W08 任务书 + 既有项目记录

下表前两行是 W08 任务书原文；预扣/返还、12 条、复述计入来自 W01/W02 的既有项目记录，不是 W08 任务书原文。

| 规则 | 原文（节选） | 位置 |
| --- | --- | --- |
| 每角色每周最多 2 次 | “每位角色本周最多 2 次正式访谈，**不按访谈次数和角色数评分**。” | `/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w08/05_作业任务书.md:598` |
| 必访/建议/选访 | “赵总监、沈总、老周必访，小林建议访，王经理、陈姐按需要选访。” | 同上 |
| 预约预扣、失败返还、主动结束不返还 | “正式访谈按每周每角色最多 2 次预扣，系统失败返还，主动结束不返还。” | `/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w01/05_作业任务书.md:17`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w01/沈总访谈准备_W1.md:7` |
| 按对话条数计，预算 12 条 | “访谈平台按**对话条数**计，预算 **12 条**” | `/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w01/interview_questions.md:3` |
| 12 条是硬上限 | “**条数纪律(12 条硬上限)**：每节引文块 = 平台上**一次发送的 1 条消息**” | `/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w01/interview_questions.md:23` |
| 收尾复述计入预算 | “按所有已发送消息计，已用 9/12，剩余 3 条，收尾复述也计入预算。” | `/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_transcript.md:156`（另见 164、176、186） |

W08 任务书只写了“每角色每周 2 次”，没有写 12 条。12 条来自既有项目记录（W01/W02 的平台规则和逐场计数）加上 W08 观察（沈总场 12 问后结束），**不是 W08 任务书直接规定**。

## 三、单场计数方式

- 计数对象是访谈者发出的 `user` 消息。开场由 `assistant` 发出，不计；角色回答也是 `assistant`，不计；收尾复述是访谈者的 `user` 消息，计入。
- W8 沈总场共 25 条 = 1 条开场 + 12 条提问 + 12 条回答，随后 `ended`。如果开场计入，12 条会在第 11 问用完；如果回答也计入，6 问后就有 12 条，走不到第 12 问。两种都不符合观察结果，所以只算访谈者发出的消息。
- 文字依据：`docs/w02/interview_transcript.md:156` “按所有已发送消息计，已用 9/12”；同段 164、176、186 反复用“已发送 9/12、10/12”计数。
- 边界：没有 W08 文档逐字写“12 条”。这个上限来自既有项目记录（W01/W02）加 W08 观察，不是 W08 任务书直接规定。

## 四、导出 JSON 字段与语义

W8 沈总公开导出（`/Users/sunhuanyu/orca/workspaces/fde-study/w08/artifacts/w08/interviews/W8-interview-8ad568e7-3823-585e-b95f-ed43823db2cb-public.json`）：

| 字段 | 行 | 含义 | W8 值 |
| --- | --- | --- | --- |
| `state` | 5 | 会话状态：`active`/`busy`/`ended`/`failed`；公开导出还可能出现 `compensated`，转换时映射为 `ended` | `ended` |
| `charged` | 7 | `true` = 计入额度；`false` = 未计入。`false` 只证明没有计入，是否返还要结合失败状态，不能由 `false` 反推原因 | `true` |
| `summary_state` | 11 | 摘要状态 | `requires_human_review` |
| `project_decisions` | 10 | 项目决定 | `[]` |
| `messages` | 12 | 消息数组，元素只有 `id`/`speaker`/`content` | 25 条 |

- `charged` 是公开导出才有的可选字段；transcript 导出没有。`tools/w02_interviews.py:29` 把 `charged`、`project_decisions`、`summary_state` 列为允许的可选键；`:36` 把 `compensated` 转成 `ended`。
- transcript 的 `state` 枚举只有 `active`、`busy`、`ended`、`failed`（`artifacts/w02/runs/RUN-9a528fc3a26c4f6fab38a710aba6f097/contracts/transcript.schema.json` 的 `state.enum`）。
- **没有剩余额度字段**。导出里没有 `remaining`、`quota`、`sessions_remaining` 之类的键；“剩余 1 次”只在页面显示，见 W8 复核材料第 25 行。
- **导出不要求会话已结束**。W01 的导出文件在 `state: "active"` 时就已落盘（`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w01/interview_export_extract.json:5`）；W02 交接记录直接写明“文件内 state 为 active 因导出先于结束，再点击结束会议”（`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_handoff.md:166`），另一处写“导出于结束时取得，文件内 state 为 active（导出先于结束）”（`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_transcript.md:634`）。schema 也允许 `active`。所以“导出文件存在”不能反推会话已结束，只能说明导出那一刻的状态。
- W8 两场都是 `charged: true`，没有出现 `charged: false`；`false` 只证明未计入，是否返还要结合失败状态（W01 规则说系统失败返还，但 `charged=false` 本身不说明原因）。`compensated` 映射为 `ended` 来自契约，不是 W8 直接观察。

## 五、W08 实际观察

| 场次 | 文件 | 消息数 | 提问数 | 状态 | `charged` |
| --- | --- | --- | --- | --- | --- |
| 沈总第一场 | `W8-interview-8ad568e7-3823-585e-b95f-ed43823db2cb-public.json` | 25（1 开场 + 12 问 + 12 答） | 12 | `ended`（第 5 行） | `true`（第 7 行） |
| 赵总监第一场 | `W8-interview-946175cd-4733-563c-af3c-5ff4fc6dbe92-public.json` | 13（1 开场 + 6 问 + 6 答） | 6 | `ended`（第 5 行） | `true`（第 7 行） |

- 沈总场：12 条提问用满，发送第 13 条时按钮已 disabled，页面显示 `ended`，最后的复述没发出。是否系统在第 12 条处自动结束：只有页面和按钮证据，没有服务器结束事件时间戳，机制标为未知。
- 赵总监场：6 问就 `ended`，明显低于 12，`charged` 仍为 `true`。这与“主动结束不返还”一致，但只有一次观察，不能单独证明所有主动结束都不返还。
- 两场 `summary_state` 都是 `requires_human_review`，`project_decisions` 都是空数组。
- 导出 mtime：两份沈总文件都是 `2026-12-13T12:47:54Z`（20:47:54 CST），赵总监文件是 20:33。mtime 是文件写入时间，不是会话结束时间。

## 六、时序证据边界（复核材料的修正依据）

- 两条检查点的 `created_at` 是 `2026-12-13T12:45:24Z`（`msg_0bc4d4f3dd84`）和 `12:45:39Z`（`msg_c46c317631a9`）；两条都是 `delivered_at=null`、`read=1`，实际读取时间没有落盘。
- 导出 mtime `12:47:54Z` 只能证明“导出时会话已是 `ended`”，不能证明会话结束发生在检查点到达之前或之后，也不能证明检查点是结束之后才收到。
- 因此原复核材料里“在检查点之前结束：**是**”和“该检查点在结束之后才收到”都缺证据，已改为“**无法判定**”，并写明依据。
- 能说的边界：会话在导出前已 `ended`；检查点创建于 12:45:24Z/12:45:39Z；读取时间未知；结束精确时间未知；三者的先后无法从现有文件确定。

## 七、按真实额度的逐题预算与复核停点

真实额度：每角色每周 2 场；每场 12 条访谈者消息，复述也算在内。沈总已用 1 场（12/12），本周只剩 1 场；赵总监已用 1 场（6/12），本周只剩 1 场；王经理、老周、小林、陈姐本周各 2 场未用。

单场 12 条的建议预算（留出复述和纠错空间）：

| 用途 | 条数 | 说明 |
| --- | --- | --- |
| 实质提问 | 9 | 按提纲优先级排，先问只有该角色能定的 |
| 收尾复述 | 1 | 逐条复述已确认/待确认，请对方说“对/不对” |
| 纠正或补问 | 1 | 复述被纠正时用 |
| 保留不发 | 1 | 不到必要时不发，避免再次用满没有复述 |

如果提纲更紧，可以用“10 实质 + 1 复述 + 1 纠错”，不再留保留位；但复述和纠错各至少 1 条，不能把 12 条全用在实质提问上。

协调者复核停点：

1. 第 4 问后：核对方向是否跑偏，确认剩下 5 个实质问题还成立。
2. 第 7 问后：核对已拿到的确认/待确认，决定第 8、9 问是否调整。
3. 实质问题问完、发复述前：协调者给“可以复述/还要补问”的明确指令；补问只能用纠错位，不能挤掉复述。
4. 复述发出后：不再发新问题，等对方确认或纠正；纠正只用最后 1 条。

“第 8 问复核留 2 问”是此前的临时安排，不是官方规则；上面的预算按真实 12 条额度排，不沿用这个临时口径。

## 八、证据清单

- 每角色每周 2 次：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w08/05_作业任务书.md:598`
- 预扣/返还：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w01/05_作业任务书.md:17`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/course-materials/w01/沈总访谈准备_W1.md:7`
- 12 条与计数：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w01/interview_questions.md:3`、`:23`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_transcript.md:156`、`:164`、`:176`、`:186`
- 导出字段与状态：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/artifacts/w08/interviews/W8-interview-8ad568e7-3823-585e-b95f-ed43823db2cb-public.json:5`、`:7`、`:10`、`:11`、`:12`
- 赵总监导出：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/artifacts/w08/interviews/W8-interview-946175cd-4733-563c-af3c-5ff4fc6dbe92-public.json:5`、`:7`
- 导出不要求结束：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w01/interview_export_extract.json:5`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_handoff.md:166`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w02/interview_transcript.md:634`；`/Users/sunhuanyu/orca/workspaces/fde-study/w08/artifacts/w02/runs/RUN-9a528fc3a26c4f6fab38a710aba6f097/contracts/transcript.schema.json` 的 `state.enum`
- `charged`/`compensated` 语义：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/tools/w02_interviews.py:29`、`:36`
- 复核材料时序：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/artifacts/w08/interviews/W8-Shen-01-review.md:7`、`:8`、`:9`、`:16`–`:25`

## 九、本次修改与未改

- 已改（上一轮）：`artifacts/w08/interviews/W8-Shen-01-review.md` 第 7–9、18–19、21、23、25 行，把“在检查点之前结束：是”“检查点在结束之后才收到”等缺证据的先后断言改成“无法判定”，并写明 mtime 只是导出上界、读取时间未知、结束精确时间未知。
- 已改（本轮）：
  - `artifacts/w08/interviews/W8-Shen-01-summary.md:7` 改为“本场已结束，检查点到达/读取时间未记录，与会话结束的先后无法判定”；`:8` 补注 12 条来自既有项目记录加 W08 观察，不是任务书直接规定。
  - `docs/w08/acceptance_alignment.md:3`、`:17`、`:132` 把“未访谈/0 场/目录为空”改为赵总监、沈总各完成第一场并有原始记录；`:49`、`:51`、`:65`、`:69`、`:110`、`:116`–`:121`、`:134` 按 MSG-08228/08230/08232/08234 写入 60 人、20 元、不新增面额、不追回计损耗复盘、验收签字；档位/白名单/确认角色/预算仍写待确认；`:33`、`:136` 记 W07 `adopt=false` 未在沈总首场披露的缺口。
  - 本报告第 10、14、16–18、29、36、45、54 行把 12 条依据标为“既有项目记录 + W08 观察”，明确不是 W08 任务书直接规定；`charged=false` 改为“只证明未计入，是否返还要结合失败状态”。
  - 新增 `docs/w08/lao-zhou-interview-01-outline.md`：老周首场提纲，9 实质 + 1 复述 + 1 纠错 + 1 余量，第 4/7 问后与复述前停点，待审未用；王经理预算列为独立依赖。
- 未改：原始 transcript/public JSON、代码实现、其他文档；没有开访谈、没有调真实模型、没有 commit/push。
