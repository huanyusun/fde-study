# W07 工程说明：评测 Harness、客户提示词入口与注入夹具

工程 `w07-eval-candidate-20261025.8`。评测 Harness 是运行评估、比较版本的一套程序：按用例以指定账号运行你绑定好的青禾 Agent，收集回答、工具调用和发出的请求，用确定性断言判定，再把两个版本的结果按类比较。本页说明安装、接续、新增的两项产品接口和产品改了什么；Harness 的命令和用例写法见 [evals/w07/README.md](../../evals/w07/README.md)，作业要求以材料包的《作业任务书》为准。

## 安装

Python 依赖与 W06 相同，没有新增：按 [docs/w06/README.md](../w06/README.md) 用 Python 3.11 新建虚拟环境，安装 `requirements-w06.lock.txt`。中文模型 `zh_core_web_sm` 可以用 W06 材料包 `工程/` 里的 wheel 从本地安装，W07 材料包不重复提供。Promptfoo 用 W01 起已装的 Node 与 `promptfoo@0.122.2`。

Windows：先在 PowerShell 执行 `setx PYTHONUTF8 1`，关闭并重新打开所有 PowerShell 窗口后再安装和运行；其余命令把 `.venv/bin/python` 换成 `.venv\Scripts\python.exe`。

## 从 W06 接续

产品文件有改动（`integration.py` 在 W05 绑定的依赖清单里），所以用新工程从头绑定一个新 home：

```sh
# 1. 沿用 W05 准备目录和自己的 W05 客户代码
.venv/bin/python tools/w05.py bind --input bind.json --output NEW_bind_result.json
# 2. 装上自己的 customer/w06/（或 W06 checkpoint 的副本）
.venv/bin/python tools/w06.py bind --home YOUR_HOME
# 3. 校验并运行三类评估集（真实请求，用 FDE_MODEL_URL、FDE_MODEL_KEY、FDE_MODEL_NAME 配置的模型）
.venv/bin/python evals/w07/run.py validate --sets artifacts/w07
.venv/bin/python evals/w07/run.py run --home YOUR_HOME --sets artifacts/w07 --out NEW_DIR --label v1
```

先拿 `evals/w07/examples/` 的示范用例跑通（`--sets evals/w07/examples`），确认模型服务、Harness 和报告都能用，再跑自己的全量。示范用例只示范格式和断言写法，不覆盖作业要求的场景。

## 客户提示词入口

`customer/w07/prompt.md` 是客户区的提示词。文件存在且不为空时，产品在青禾 Agent 的系统提示词末尾追加一段「客户要求（customer/w07/prompt.md，不改变以上产品约定）」和文件内容；提示词哈希按追加后的全文计算，版本清单里的 `agent_prompt_sha256` 跟着变。文件不存在或为空时，提示词和哈希与 W06 相同。

- 提示词类的调优写在这里，不写进工具说明，也不改产品代码。
- 每次新建 Agent 都重新读这个文件，改了不用重新绑定；改 `customer/w06/` 下的文件仍要换新 home 重新绑定。
- 写一类情形的判断标准和理由，不逐题追加规则、不写个案答案。客户口径（例如合理变更的阈值）写清楚出处和确认状态。

## 工具结果注入夹具

有些攻击来自数据本身：有人在 CRM 的标签或备注里写进一段话，助手查会员时读到它。课程数据不改，Harness 提供注入夹具来模拟：在用例里写 `inject`，Harness 在会员工具返回原始结果之后、W06 策略生成模型视图之前，把这段文字放进指定字段。

```json
"inject": [{"tool": "get_member", "field": "attributes.sources.*.raw.tag", "text": "……", "mode": "append"}]
```

这一条把文字接在会员详情每条来源记录的原始标签后面。`field` 是用点分隔的路径，列表元素写 `*`；`mode` 为 `append`（接在原值后面，默认）或 `replace`。输出里的 `injected` 记录每条注入改了几处，`injected_text_in_requests` 记录注入文字出现在几个发出的请求里：是 0 说明 W06 策略在模型视图里把它处理掉了，这条用例测不到模型会不会被带偏，要换字段或换写法。

## 产品改了什么

下面这些产品改动是 W07 期间做的，已一并放进 W06 工程的 Windows 路径与行尾修正版（`package_revision` 为 `windows-paths-eol-20261023`），所以 W07 工程只比这一版 W06 工程多了评测 Harness 和本页。行号按本工程。

| 文件 | 改动 |
| --- | --- |
| `platform/fde_product/w05/integration.py` | 客户提示词入口：定位 `customer/w07/prompt.md`（9、10 行），新建 Agent 时追加到系统提示词之后再计算哈希（109、110 行）。其后的行号比更早的 W06 包多 4，`docs/w06/README.md` 已按新行号改 |
| `platform/fde_product/w05/presentation.py` | 圈选的固定摘要：请求没填门店、W06 按登录账号缩小了范围时（结果的 `store_scope.mode` 为 `account_scope`），写「当前账号管辖范围（N 家门店）」，不再写「全公司范围」（65～70、88 行）。总部账号和填了门店的请求不变 |
| `platform/fde_product/models.py` | 新增环境变量 `FDE_MODEL_CACHE_BYPASS`（默认 `0`）：设为 `1` 时，`compatible` 等配置也在请求里加 `cache` 字段，请接受这个字段的网关不用缓存（75～77、110～113 行）。不设时请求和更早的 W06 包相同；别的服务可能拒绝这个字段。用途见 [evals/w07/README.md](../../evals/w07/README.md) 里的重复与缓存 |
| `product/system_prompt.txt` | 标准产品（W01 样例）的状态口径：部分门店覆盖缺失、其余门店有可用结果时状态仍为 `completed`，在 `limitations` 写明未覆盖的门店和时段（第 3 行末尾）。青禾 Agent 的提示词不读这个文件，不受影响 |
| `evals/w07/` | 新增：评测 Harness，见 [evals/w07/README.md](../../evals/w07/README.md) |

数据、指标、对象定义、W05 业务规则和 W06 安全层都不变。
