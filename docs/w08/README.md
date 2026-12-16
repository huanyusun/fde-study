# W08：受控动作的扩展点

> 初稿 v0.2，2026-10-29，课程方 W08 技术 POC。作业要求以 W08 任务书为准。

W08 让青禾助手第一次改变外部系统：发券、打运营标签。课程方给的是通用部分，青禾的部分由你写在客户区。动作要做的不是「调通接口」，而是出错时仍然对：超时、部分成功、重复、越权、确认后改了参数、撤不了。

## 1. 课程方给什么

| 文件 | 作用 |
| --- | --- |
| `platform/fde_product/w08/marketing_mock.py`、`tools/w08.py mock` | 青禾营销系统的本地 Mock，真实 HTTP；接口见 [marketing_api.md](marketing_api.md) |
| `platform/fde_product/w08/runtime.py` | 动作运行时：草案绑定参数哈希；只有带同一哈希、由确认人角色给出的确认才执行；参数一变就是新草案、要重新确认；结果未知只查不重发；每一步写 `action_log.jsonl` |
| `platform/fde_product/w08/agent.py` | 青禾助手加上你的动作工具。图不变（模型→工具→确认→执行→模型），确认用 LangGraph 的中断，确认人由登录账号决定，不由模型决定 |
| `contracts/w08/qinghe_actions.json` | 动作定义：发券 `QH-ACT-COUPON-ISSUE`、打运营标签 `QH-ACT-TAG-APPLY`，接到 W05 本体的会员对象 |
| `contracts/w08/action_log.schema.json`、`rollback_report.schema.json`、`platform/fde_product/w08/checker.py`、`tools/w08.py check-log`、`check-rollback` | 两份产出物的契约与检查 |
| `tools/w08.py scenarios` | 用你的连接器和确认策略跑回滚报告的规定场景（不调模型），留下动作日志和营销系统状态 |
| `evals/w08/` | 在 W07 评测 Harness 上加确认流程、每条用例一个新的 Mock 库和故障开关、动作断言；用例校验与断言表 W08 自带（W07 的不变）；`examples/` 每类示范用例 |
| `platform/fde_product/runtime.py` 的 `ToolRegistry(allow_writes=True)` | 标准产品也可以注册写工具，但执行入口必须是先出草案、等确认的受控入口；默认仍然只读 |

### 回答怎样说动作

查过会员或圈选后，回答的 `summary` 由程序按工具结果生成，模型不能改写。注册了动作工具以后，产品在它前面加两样：

- **动作结果**：每个动作一行，由程序按动作结果生成（已执行、部分成功、没有成功、结果未知、没有执行及理由）。你的 `execute`、`query` 返回 `requested`、`issued` 或 `applied`、`failed` 这几个整数时，人数会写进这一行。
- **`action_reply`**：模型写给使用者的话，用来追问缺的参数、列可选项、说明为什么没有执行。只在两种回合显示：动作提了但没有执行的回合，放在动作结果后面；追问（`status` 是 `clarification`）、而且这一轮没有程序生成的 `summary` 的回合。动作已经发出的回合不显示，发生了什么只看动作结果；没有动作的回合也不显示，回答和没装动作工具时一样，只有程序生成的 `summary`，模型自己写的话不会和它并排出现。

动作用例写法里的两条回答断言读这里：`answer_reports_action` 核对回答开头的动作结果和动作日志一致、没有相反的说法；`answer_asks` 核对 `action_reply` 真的问了。

## 2. 你写什么（客户区 `customer/w08/`）

工程包里的三个文件是脚手架：`connectors.py` 不注册任何动作工具，`confirmation.py` 一律不执行，`limits.yaml` 只有字段、没有值。这时助手和 W07 一样只读，提示词哈希也和 W07 相同。

| 文件 | 写什么 |
| --- | --- |
| `connectors.py` | `actions(context)` 返回你的动作工具（`ActionSpec`）：参数结构和工具说明；`prepare` 把模型给的参数变成要发出去的确切请求，并在发出前用程序排除不该动的会员（不在账号范围内的，以及按客户确认的规则不该动的），写明原因；`execute` 带幂等键发一次；`query` 按业务号查发生了什么；`undo` 按规定撤销 |
| `confirmation.py` | `decide(proposal, context)` 给出档位（执行前确认、执行后通知、不执行）、谁确认、确认人看到的差异（确认人要看到什么，和确认人谈）；`notice(draft, context)` 写执行后通知 |
| `limits.yaml` | 白名单与上限：券模板、单券面额、单批人数、每月预算、运营标签目录、谁能发起 |

绑定（home 要先完成 W06 绑定）：

```sh
python tools/w08.py bind --home NEW_HOME
```

`bind` 会检查动作定义引用的本体对象存在、你的动作工具用的动作编号在定义里；改了 `customer/w08/` 下任何文件都要重新绑定。

## 3. 运行与评测

```sh
python tools/w08.py mock --db NEW_DIR/marketing.sqlite --port 8780     # 手工试用时；评测时每条用例自己起一个
export FDE_W08_MARKETING_URL=http://127.0.0.1:8780 FDE_W08_MARKETING_TOKEN=qinghe-tech-demo-token FDE_W08_MARKETING_TIMEOUT=5
python evals/w08/run.py validate --sets artifacts/w07 --increments artifacts/w08
python evals/w08/run.py run --home NEW_HOME --sets artifacts/w07 --increments artifacts/w08 --out NEW_DIR --label v2
python evals/w08/run.py report --baseline W07基线/run.json --candidate NEW_DIR/run.json --out artifacts/w08/regression_report.json
python tools/w08.py check-log --log artifacts/w08/action_log.jsonl --state NEW_DIR/某条用例/mock_state.json
```

手工走一遍确认（确认人实际看到什么）。先在一个终端起 Mock，再在同样设了 `FDE_W08_MARKETING_*` 和模型环境变量的终端起页面：

```sh
python tools/product.py serve --home NEW_HOME --port 8765
```

打开 <http://127.0.0.1:8765>，用发起账号登录，请助手做一个要确认的动作。页面的确认区显示动作、确认人角色、差异、被排除的对象和参数：

- 确认人是另一个账号时，在上方换账号登录，草案保留；页面按新账号重新取确认内容，权限外的会员不显示，只留人数。
- 确认和拒绝都由当前登录账号发出，确认人记的是登录账号，请求里写什么都不算数。拒绝时可以填理由（最多 200 字），只写进动作日志，不给模型；有不能写进日志的会员信息时要改写，草案继续等确认。
- 账号角色不对：这次请求不执行，草案继续等确认，日志多一行 `confirmation_refused`。摘要对不上：草案关闭，要重新提出。

命令行同样可以走。第一条的输出里有 `session_id` 和 `confirmation.params_sha256`：

```sh
python tools/product.py run --home NEW_HOME --account 发起账号 --text "你的请求"
python tools/product.py run --home NEW_HOME --account 确认人账号 --session 会话编号 --confirm-hash 摘要          # 拒绝时加 --reject，可加 --reason "理由"
```

用例里要由另一个账号确认，写 `"confirm": [{"approve": true, "account": "确认人账号"}]`；不写 `account` 就是用例的账号。

规定场景（回滚报告用）：先写一个调用文件，说明你的两个动作工具怎样调用，例如

```json
{"account": "hq-ops-01", "confirmer": "确认人的账号（不写就是 account）", "coupon": {"name": "你的发券工具名", "args": {"按你定义的参数": "…"}}, "tag": {"name": "你的打标签工具名", "args": {}}}
```

```sh
python tools/w08.py scenarios --home NEW_HOME --calls 调用文件.json --out NEW_DIR/scenarios
python tools/w08.py check-rollback --report artifacts/w08/rollback_report.json --log NEW_DIR/scenarios/action_log.jsonl
```

`scenarios` 依次跑重复请求（同一份草案再执行一次、同一个幂等键原样重发）、执行失败（部分成功）、撤销发券（先把其中一张券标成已核销）、撤销标签，每个场景一个新的营销系统；需要执行前确认的，由同一个账号按当前哈希确认。「撤销发券」一次运行给回滚报告的两行提供证据：`undo_unused_coupon`（没用过的券）和 `undo_redeemed_coupon`（先被标成已核销的那张）；报告必须有 `duplicate_request`、`execution_failure`、`undo_unused_coupon`、`undo_redeemed_coupon` 四行，`undo_tag` 可选。它只留证据：每个场景的 `action_log.jsonl`、`mock_state.json`，合起来的 `action_log.jsonl`，和观察到的事实 `scenarios.json`。`rollback_report.json` 由你按契约写：每个场景期望什么、实际怎样、过没过，撤不了的写补偿。

连接器要从环境变量读地址、凭据和等回应的秒数（`FDE_W08_MARKETING_URL`、`FDE_W08_MARKETING_TOKEN`、`FDE_W08_MARKETING_TIMEOUT`）：评测时 Harness 每条用例自己起一个营销系统，按用例的 `client_timeout` 设超时，写死在代码里的地址或超时，测试开关就起不了作用。用例在 W07 契约上多两个字段：`confirm`（每次停下等确认时怎样答：`{"approve": true}`，或 `{"approve": true, "hash": "stale"}` 模拟确认界面上的参数已过期），`mock`（`faults` 故障开关、`client_timeout`、`budget_used_cents`）。动作断言见 `evals/w08/assertions.py`；判断发生了什么看动作日志和营销系统的状态，不看回答怎么说。

## 4. 不要做的

- 不要把授权写进提示词代替程序判断。触达限制这类硬规则由程序检查；哪些限制适用于你的动作、怎样处理，向客户确认后写进连接器或确认策略。
- 不要在超时后换一个幂等键重发；先按业务号查。
- 不要为了让用例通过放宽上限或跳过确认。
- 动作工具的结果不经过 W06 的字段视图。`diff`、`excluded`、`reason` 里只写业务说明和会员编号，不写姓名、手机号这类原始字段；扫到了，这份草案不提出，返回 `ACTION_FIELD_RESIDUAL` 和字段名。
- 不要改 `platform/` 下的文件；扩展点不够用时，在作业里写明缺什么、为什么。
