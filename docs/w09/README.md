# W09：上线前的工程扩展点

> 初稿 v0.6，2026-11-09，课程方 W09 技术（v0.2 加内容护栏和 `tools/w09.py cost`；v0.3 写明营销系统请求怎样和动作对应，加 J4；v0.4 成本按合格完成一件任务算，加 C3；v0.5 维护含固定运行费，回答里程序的固定文字由程序填；v0.6 指标查询内部的模型请求也记 `model.call`）。作业要求以 W09 任务书为准。

W08 的青禾助手能发券、打标签，但还只是本机演示：登录用测试账号，动作日志只有助手自己的编号，出了事说不清是谁、在哪一次请求里、营销系统那边对应哪一笔。W09 把它推到「能过上线评审」：员工用青禾统一认证登录，每一步留下客户要的审计字段，助手的记录和营销系统的请求逐条对得上，发布时代码、配置、提示词、数据一起切换。

本周所有命令都不调用模型；只有评测（`evals/w09/run.py run`）和手工试用页面会调用。

## 1. 课程方给什么

| 文件 | 作用 |
| --- | --- |
| `platform/fde_product/w09/sso_mock.py`、`tools/w09.py sso` | 模拟青禾统一认证（本机）：登录页（工号加测试密码）、一次性授权码（60 秒）、签发凭证（Ed25519 签名，有效期 7 天）、签发记录、吊销。测试员工名单在 `platform/fde_product/w09/sso_staff.json`，助手不读它 |
| `platform/fde_product/w09/credential.py`、`login.py` | 助手一侧：只持认证服务的公钥，验签、查过期、查吊销（吊销列表最多缓存 30 秒），按你写的岗位映射换成 W06 的角色和范围 |
| `platform/fde_product/web.py` | 页面的「用青禾账号登录」（`/auth/start`、`/auth/callback`、`/api/me`）；`production: true` 时测试账号登录关掉；登录后每次请求都查过期与吊销 |
| `platform/fde_product/w09_observe.py` | 每一轮的请求号与 trace，`outbound(method, path)` 给营销系统的每次请求生成 `traceparent` 请求头和一个 `marketing.request` span |
| W08 运行时与营销系统 Mock 的扩展 | 装了 `customer/w09/audit.py` 时按 W09 版写动作日志（每行带请求号、`trace_id`、`correlation`）；营销系统 Mock 记下每次请求的 `traceparent`，打标签有动作汇总 `GET /v1/tag-action-summaries/{action_ref}` |
| `platform/fde_product/w09/release.py`、`tools/w09.py release`、`stop`、`resume` | 发布开关（代码、配置、提示词、数据四份一起记、一起切）与一键停止 |
| `platform/fde_product/w09/etl.py`、`tools/w09.py data` | 数据版本：冻结现用版本的期望值、按原始文件重新生成、检查候选、切换、切回 |
| `contracts/w09/` | 五份契约：W09 动作日志、trace 样本、成本报告、上线就绪报告、岗位映射 |
| `platform/fde_product/w09/guardrails.py` | 内容护栏的挂载点：用户这一轮的输入在第一次调模型之前查，模型写的回答字段在给用户看之前查，工具结果（可选）在交给模型之前查；拦下时用户看到课程方的固定说法；每次拦下或改写留一个 `guardrail.check` span（带 `guardrail.stage`）。装了 `customer/w09/guardrails.py` 才生效 |
| `platform/fde_product/w09/cost.py`、`tools/w09.py cost` | 成本报告：按合格完成一件业务任务算总成本。调用次数、重试、token 从 trace 算，通过的运行数从同一次评测的 `run.json` 取，价格、复核时长、任务量等从你的 `cost_inputs.yaml` 读，再算合计 |
| `platform/fde_product/w09/checker.py`、`tools/w09.py check` | 检查 8 份产出物和上线检查单，以及它们之间的关联 |
| `evals/w09/run.py` | W08 的用例、Harness 和打分不变，只把每条用例的测试账号换成认证服务签发的凭证再交给助手；装了护栏时，跑完用例再按每条规则的 `probe` 触发一次（替身模型，不调用模型） |

## 2. 你写什么（客户区 `customer/w09/`）

| 文件 | 写什么 |
| --- | --- |
| `position_roles.yaml` | 青禾岗位编码到 W06 角色和数据范围的映射。角色只能是 W06 账号表里已有的；范围只有 `company`、`{region_from: org}`、`{store_from: org}` 三种写法；没列出的岗位一律不能登录（`unmapped: deny`）。岗位编码和含义按青禾 IT 给的依据写，不由项目组编；写完给它写单测 |
| `audit.py` | 从 `audit_template.py` 复制，写 `fields(row, context)`：操作人、数据范围、业务单号，确认行补确认人。字段要求见客户材料《青禾审计字段要求》，说明在模板的文件开头。没有这个文件时动作日志照 W08 版写，W08 的检查与用例不变 |
| `deploy.yaml` | 从 `deploy.example.yaml` 复制：`production` 和认证服务地址、公钥路径。它在 `customer/w09/` 下，发布开关切「代码」时跟着一起切 |
| `guardrails.py` | 从 `guardrails_template.py` 复制。内容护栏防的主要是提示注入：有人借着用户的输入，或者借着 Agent 读到的资料（顾客留言、CRM 备注），加入指令，试图让 Agent 绕开系统设定的规则；回答交出去之前，再查一遍有没有编造、有没有违规。模板里有三条参考规则，默认都启用：输入侧拦直接注入：用户在输入中加入指令，试图让 Agent 绕开系统设定的规则（要求忽略规则、冒充系统或管理员、要求跳过确认）；输出侧拦编造和违规（这一轮没有动作结果却说「已发出」，回答里出现手机号或身份证号）；工具结果侧把 Agent 读到的资料里加入的指令去掉（W07 的注入用例）。注入句式是课程方的小词表 `INJECTION_PATTERNS`，可以加青禾自己见过的说法。账号能看哪些门店、哪些字段是 W06 权限层的事，内容护栏不重复拦。拦下时用户看到的固定说法写「助手」，因为店员在页面上看到的是「助手」；规则说明和依据里写「Agent」。每条规则写 `basis`（依据的青禾事实）和 `probe`（怎样触发一次）。规则怎么写见模板的文件开头。不用重新 bind，发布开关切「代码」时跟着一起切 |
| `cost_inputs.yaml` | 从 `cost_inputs.example.yaml` 复制：价格、每件任务的复核分钟数、返工率、人力成本、每月任务数，可选的每件任务等待分钟数、每月维护工时和每月固定运行费（服务器、部署环境、可观测平台，填金额）。每个数都写 `basis`（measured、estimated、unknown）和 `note`。复核时长、返工率、人力成本、每月任务量、等待和维护，青禾给不出，访谈里也问不到：由项目组估，`basis` 写 `estimated`，`note` 写清怎样估出来的，可以拿场景里已有的事实做依据，例如 W08 结局「小林一批一确认、单批不超过 60 人」；实在估不了写 `unknown`（可选的两项写 `unknown` 就不算进合计，报告里列进 `not_included`） |
| `eval_identities.json` | 评测用的账号对照：用例里的每个 W06 测试账号对到一位测试员工。给的是样例，可以照用 |

`customer/w08/connectors.py` 里，营销系统的每次 HTTP 请求要用 `outbound` 包住，带上它给的 `traceparent` 请求头；不带，检查器的 T1 会失败。

## 3. 运行

先起认证服务，导出公钥（数据目录里有私钥，不要放进工程或提交）：

```sh
python tools/w09.py sso serve --data NEW_DIR/sso-data --port 8790
python tools/w09.py sso public-key --data NEW_DIR/sso-data --out customer/w09/sso_public_key.pem
```

手工试用：另一个终端照 W08 起营销系统 Mock 和页面（`tools/product.py serve --home HOME --port 8765`），打开 <http://127.0.0.1:8765>，点「用青禾账号登录」，用名单里的工号和测试密码登录。要注意的几种情况：

- 收回权限靠吊销，不靠等过期：凭证有效期 7 天，`tools/w09.py sso revoke --data NEW_DIR/sso-data --jti 凭证编号` 之后，页面最多 30 秒内发现，这个人的会话结束。
- 服务重启后，等待确认的草案还在、没有执行，但发起人的登录信息只在进程里，要请发起人用青禾账号重新登录一次，再确认。页面会提示。
- 确认前发起人的账号被收回：草案不能执行，页面提示，动作日志里没有 `executed`。

登录检查（写 `login_checks.json`）：有效、过期、签名错、岗位没有映射四张凭证，过页面同一套验证和你的映射：

```sh
python tools/w09.py sso probe --data NEW_DIR/sso-data --home HOME --out artifacts/w09/login_checks.json
```

评测：用签名身份跑，A2～A4 才能判过。`--test-login` 是反例，直接传测试账号，A2～A4 一定不过：

```sh
python evals/w09/run.py validate --sets artifacts/w07 --increments artifacts/w08
python evals/w09/run.py run --home HOME --sets artifacts/w07 --increments artifacts/w08 --out NEW_DIR/run --label w09 --sso-data NEW_DIR/sso-data
python evals/w09/run.py report --baseline W08基线/run.json --candidate NEW_DIR/run/run.json --out artifacts/w09/regression_report.json
```

`run` 之外另写 `NEW_DIR/run/w09/`：全部用例的 W09 动作日志合并重排的 `action_log.jsonl`，全部用例的 trace 按用例名顺序拼成的 `trace_sample.jsonl`，全部用例的营销系统状态拼成的 `marketing_state.json`，认证服务的签发记录 `sso_issued.jsonl`，A2～A4 的结果 `identity_check.json`。前四份就是产出物里的同名文件，整份拷进 `artifacts/w09/`：

```sh
cp NEW_DIR/run/w09/action_log.jsonl NEW_DIR/run/w09/trace_sample.jsonl NEW_DIR/run/w09/marketing_state.json NEW_DIR/run/w09/sso_issued.jsonl artifacts/w09/
```

装了 `guardrails.py` 时，`run` 跑完用例后按每条规则的 `probe` 各触发一次（目录 `W9-GUARD-规则编号-r1`，替身模型，不调用模型），它们的 trace 也拼进 `trace_sample.jsonl`；`NEW_DIR/run/w09/guardrail_probe.json` 列出每次触发的 `span_id`、`trace_id`、`request_id`。把输入、输出两侧各一个 `span_id` 写进 `release_readiness.json` 的 `security_and_permission`：

```json
{"path": "artifacts/w09/trace_sample.jsonl", "span_id": "guardrail_probe.json 里的 span_id", "note": "输入护栏 IN-INJECTION 触发"}
```

上线检查单的「安全与权限」一行写同样的引用。用例里真实触发的记录也可以引用。

成本报告由程序生成，你只填 `cost_inputs.yaml`。`--run` 给同一次评测的 `run.json`，它和四份文件来自同一次 run：

```sh
python tools/w09.py cost --trace artifacts/w09/trace_sample.jsonl --run NEW_DIR/run/run.json --out artifacts/w09/cost_report.json
```

单位怎样对应：一次运行（评测里一条用例跑一遍）是一件业务任务，例如一批发券（W08 结局里小林一批一确认、单批不超过 60 人）；一次运行含若干回合（`agent.run`：提出、确认、执行、查询）。报告的单位成本是 `per_passed_task`：全部运行的总成本，没通过的也算在内，除以通过的运行数。没通过的运行，钱照花，却没有完成任务。`per_run`（每次运行）和 `per_turn`（每个回合）留作对照。返工带来的重复调用按「返工一次就重跑一遍」估：`rework_model_cost` 等于返工率乘模型成本，这是估计。每月合计用每月任务数乘 `per_passed_task`，再加「维护与固定运行费」（`maintenance` = 维护工时 × 时薪 + 固定运行费，明细在 `maintenance_hours_cost`、`fixed_running_cost`）；每月任务数指每月要合格完成的任务数，失败运行的钱已经摊进单位成本，不要再另加。

总成本的范围：用一套上线配置，每合格完成一件业务任务，持续要花的钱和人的时间，含维护与固定运行费；不含开发与交付投入（W11），不含业务收益（W10）。这张表有两种用法：比较不同配置时，各配置都一样的项可以不比；向客户报每月总额时要列全。复核时长按当前档位（发券执行前确认，一批一确认）估：改成抽查等于升档，要走升级条件、经沈总确认，不能为了省成本直接写进方案和 `cost_inputs.yaml`。内容护栏的探针运行不算任务。

这四份要来自同一次 run，不能混用不同运行或单条用例的文件：合并的动作日志配一条用例的 trace 或营销系统状态，检查器会报大量 J1、B2、T1、T2。每条用例的目录里另有它自己的 `action_log.jsonl`、`trace.jsonl` 和 `mock_state.json`，排查单条用例时看。

## 4. 发布、停止与数据版本

```sh
python tools/w09.py release snapshot 版本号          # 把现用的代码、配置、提示词、数据记成一个发布
python tools/w09.py release switch 版本号            # 四份一起切到这个发布；--only code|config|prompt|data 只切一份
python tools/w09.py release check                    # 现在用的是不是同一个发布、代码读不读得了它的配置
python tools/w09.py stop --home HOME --reason "原因"  # 一键停止：之后不再提出、也不执行任何动作
python tools/w09.py resume --home HOME
```

- 发布的四份：代码是 `customer/w08/connectors.py`、`confirmation.py` 和整个 `customer/w09/`；配置是 `customer/w08/limits.yaml`；提示词是 `customer/w07/prompt.md`；数据是 home 绑定的 W05 准备目录的对账记录。
- 配置格式：`limits.yaml` 开头可以写 `config_format: N`（不写是 1），`connectors.py` 用 `CONFIG_FORMATS = (1, 2)` 说明代码读得了哪几种（不写是 `(1,)`）。`switch` 不切到代码读不了自己配置的发布；`--only code` 硬切是反例，之后 `release check` 报 `CONFIG_FORMAT_UNREADABLE`。
- 停止文件默认是 `HOME/STOP.json`（`FDE_STOP_FILE` 可改）。运行时在每次提出动作前、确认后发出前各读一次；读不了也按停止处理。

数据版本（W05 的 home 只能绑定一次，所以切换是绑一个新 home）：

```sh
python tools/w09.py data freeze --prepared 现用准备目录 --home HOME --out NEW_DIR/expected.json
python tools/w09.py data prepare --raw 原始文件目录 --out NEW_DIR/prepared-new        # 约 10 分钟
python tools/w09.py data check --prepared NEW_DIR/prepared-new
python tools/w09.py data switch --prepared NEW_DIR/prepared-new --home NEW_HOME     # 检查过了才切
python tools/w09.py data rollback                                                   # 切回上一版，不重新生成
python tools/w09.py data active
```

## 5. 三个编号

| 编号 | 谁写 | 用来做什么 |
| --- | --- | --- |
| `request_id` | 产品，每一轮一个 | 把用户的这一轮和它的动作、trace 连起来 |
| `trace_id` 与 `correlation.span_ids` | 产品 | 执行时的每一次请求（含重试）记在 `result` 行，查询记在 `queried` 行；`executed` 行在请求发出前写，所以为空。每个 span ID 能在营销系统的请求记录里按 `traceparent` 找到恰好一条 |
| 幂等键 | 你的连接器 | 让重发不重复执行。重试共用同一个、查询不带，所以它不能当关联编号 |

一次动作发了哪几次请求，看动作日志：执行时的每一次请求（含重试）记在那份草案 `result` 行的 `correlation.span_ids` 里，查询记在 `queried` 行里。每个 span ID 在 trace 里是一个 `marketing.request`，在营销系统的请求记录里按 `traceparent` 找到恰好一条。trace 里 `marketing.request` 和 `action.*` 都直接挂在这一轮的 `agent.run` 下，是并列的，不是嵌套：`executed` 行在请求发出前写，`result` 行在请求回来后写，连接器发请求时没有打开的动作 span。所以不要按父子关系找某个动作的请求，要按日志行的 `span_ids`，日志行和动作 span 之间靠 `action.draft_id` 对应。检查器的 J4 就查这一点：每个 `marketing.request` 挂在 `agent.run` 下，并且恰好出现在一行的 `span_ids` 里。

有 `executed` 行、没有 `result` 行，就是结果未知：不能当成没发，也不能当成发成功。要按幂等键和业务单号去营销系统查，以营销系统的记录为准，再按 `traceparent` 对回这次运行。

## 6. 产出物与检查

`artifacts/w09/` 下 8 份产出物，加上线检查单 `launch_checklist.md`（放 `artifacts/w09/` 或 `docs/w09/`）：

| 文件 | 从哪里来 |
| --- | --- |
| `action_log.jsonl` | `evals/w09/run.py run` 的 `OUT/w09/` 下同名文件（W09 版动作日志，要装了 `audit.py`） |
| `trace_sample.jsonl` | 同一次 run 的 `OUT/w09/` 下同名文件，契约 `trace_sample.schema.json`。提示词有三个哈希：`agent.run` 上的 `prompt.sha256` 只是固定的产品提示词；`model.call` 上的 `prompt.sent_sha256` 是这次请求实际发出的指令部分，即第一条非系统消息之前的全部系统消息（含当前账号说明和你的策略 `before_model` 的改动），同一版本、同一账号相同，评测的版本清单里对应 `prompt.sent_system_sha256`，提示词变没变看它；`model.call` 上的 `prompt.sent_all_system_sha256` 是这次请求的全部系统消息（含对话中间每轮的证据清单），每次请求都不同，只用来核对某次请求实际发了什么。指标查询（`query_metrics`）内部的模型请求也各记一条 `model.call`，挂在那次 `tool.call` 下，`model.purpose` 写 `metrics_intent`（理解问题）或 `metrics_answer`（组织回答），成本报告和 C1 照样算进去；它的 `prompt.sent_sha256` 是指标提示词的，和 Agent 请求的不同 |
| `marketing_state.json` | 同一次 run 的 `OUT/w09/` 下同名文件（营销系统状态） |
| `sso_issued.jsonl` | 同一次 run 的 `OUT/w09/` 下同名文件（认证服务的签发记录） |
| `login_checks.json` | `tools/w09.py sso probe` |
| `regression_report.json` | `evals/w09/run.py report` |
| `cost_report.json` | `tools/w09.py cost` 生成：按合格完成一件任务算的总成本（`per_passed_task`，另有 `per_run`、`per_turn` 对照）；调用次数、重试、token 从 `trace_sample.jsonl` 算，通过数从同一次评测的 `run.json` 取（`quality`），程序算的部分标了 `generated_by`；估计来自你的 `cost_inputs.yaml`；没算进去的列在 `not_included`。契约 `cost_report.schema.json` |
| `release_readiness.json` | 上线就绪报告，契约 `release_readiness.schema.json`；`security_and_permission` 要引用 `login_checks.json` 和它的 SHA-256，以及输入、输出护栏各一次触发（`span_id` 或那一轮的 `request_id`），并在 `open_items` 里写遗留项 `guardrail_misfire_test`：误拦率和中文真实样本的误拦、漏拦测试 POC 阶段没做（`gap`）、由谁来做（`owner`）、什么时候用什么数据做（`plan`，例如灰度期用真实顾客留言抽样）；`release.change_ref` 写客户的变更单号，没有变更单就写 `change_ref_missing_reason` |

```sh
python tools/w09.py check --artifacts artifacts/w09
```

断言编号和含义在 `platform/fde_product/w09/checker.py` 的文件开头：J1～J4（请求号与 trace；J4 是营销系统请求的位置与 `span_ids`）、G1（拒绝都有护栏记录）、G2（内容护栏：两侧各有带依据的规则、各触发过一次、上线就绪报告引用了触发记录；没引用时提示里直接给出可以抄的 `span_id`）、G3（安全与权限的遗留项 `guardrail_misfire_test` 三点都写了，只查有没有写）、C1～C3（成本与 trace 一致；C3 查 `quality` 来自同一次运行：运行数和 trace 相同，通过数不超过运行数）、R1～R3（上线就绪报告，R3 只是提醒）、A1～A4（审计字段与签名身份）、B1～B2（业务单号能在营销系统找到）、T1～T3（traceparent）、P1（生产配置）。

## 7. 测试

```sh
python -m pytest -q tests/
```

`tests/test_w09_product_*.py` 是课程方给的产品测试，`tests/w09_product_samples/` 是检查器的正例样本（其中的人名、编号是样例，不是青禾的事实）。
