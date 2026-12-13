# W07 评测 Harness：在青禾 Agent 上跑三类评估集

本目录是课程方提供的评测 Harness：运行评估、比较版本的一套程序，按用例以指定账号运行青禾 Agent，收集回答、工具调用和发出的请求，用确定性断言判定，再按类比较两个版本。被测对象是你绑定好的青禾 Agent，W05、W06 客户扩展都在。安装、接续和新增的产品接口见 [docs/w07/README.md](../../docs/w07/README.md)，作业要求以 W07 任务书为准。

| 文件 | 作用 |
| --- | --- |
| `harness.py`、`models.py` | 运行一条用例：新建一个只含绑定文件的 home，以账号运行 Agent，取运行记录（模型视图，只有代号）、工具调用及参数、状态、拒绝码、trace、token 用量，并扫描发出的请求有没有会员姓名和号码 |
| `assertions.py`、`oracle.py` | 确定性断言；名单、数字这类期望由程序以账号直接调用会员工具算出，不从被测 Agent 取 |
| `cases.py` | 用例契约与校验器 |
| `versions.py`、`regression.py` | 版本清单与 `regression_report.json`：三类分别判定、按用例和能力棘轮，不算总平均分 |
| `provider.py`、`promptfoo_assert.py` | Promptfoo 0.122.2 的 provider 与断言入口 |
| `run.py` | 命令行：`validate`、`run`、`import`、`report` |
| `examples/` | 每类示范用例（只示范格式和断言写法）、客户专属判定示例、Promptfoo 配置示例 |

## 用法

```sh
# 校验三类集
.venv/bin/python evals/w07/run.py validate --sets artifacts/w07
# 直接运行（真实请求，用 FDE_MODEL_URL、FDE_MODEL_KEY、FDE_MODEL_NAME 配置的模型）
.venv/bin/python evals/w07/run.py run --home YOUR_HOME --sets artifacts/w07 --out NEW_DIR --label v1
# 或经 Promptfoo：把 examples/promptfooconfig.example.yaml 复制为 evals/w07/promptfooconfig.yaml、按注释生成 tests.json，在 evals/w07/ 下运行
# FDE_W07_HOME 和配置里的 home 写同一个绝对路径
(cd evals/w07 && FDE_W07_HOME=/Users/you/qinghe-w07/NEW_HOME PROMPTFOO_PYTHON=../../.venv/bin/python npx --yes promptfoo@0.122.2 eval --config promptfooconfig.yaml --no-cache --output NEW.json)
.venv/bin/python evals/w07/run.py import --promptfoo NEW.json --home YOUR_HOME --sets artifacts/w07 --out NEW_DIR --label v1
# 两个版本比较
.venv/bin/python evals/w07/run.py report --baseline 基线/run.json --candidate 新版/run.json --out artifacts/w07/regression_report.json
```

- `FDE_W07_HOME` 必须设：断言要用它算程序期望。经 Promptfoo 运行时，它和配置里的 `home` 都写绝对路径（例如 `/Users/you/qinghe-w07/NEW_HOME`，Windows 写 `C:/Users/you/qinghe-w07/NEW_HOME`）。两处的相对路径起点不同：配置里的 `home`、`out` 从工程根目录算，命令在 `evals/w07/` 下运行，`FDE_W07_HOME` 从 `evals/w07/` 算；写同一个相对路径就会找不到 `member-binding.json`，程序期望的断言全部失败。
- 预算按大模型调用算：每条用例 `output.json` 的 `model_calls` 有几项，就是几次调用，`usage` 是 token。Promptfoo 结果里的「请求数」是用例运行次数（一条用例重复 3 次记 3），不是大模型调用次数；一次用例运行通常要调用两三次大模型。
- 一律 `--no-cache`；重复次数写在用例的 `repeat` 里，不用 Promptfoo 的 `--repeat`，这样报告能按重复序号判断稳定性。
- 模型服务也可能缓存回答：同一条用例重复时发出的请求完全相同，有的服务（尤其是网关）会直接返回上一次的回答。每条用例的 `output.json` 在 `model_calls` 里记下每次调用的响应 ID 和耗时；报告里某类的 `replayed` 列出重复拿到相同响应的用例，这些重复不能说明稳定。遇到时先看服务能不能关缓存；课程网关这类接受 `cache` 字段的服务，设 `FDE_MODEL_CACHE_BYPASS=1`（默认 0，其他服务可能拒绝这个字段，不要随手打开）。服务不返回响应 ID 时，比较三次的耗时和回答是否完全相同。
- 运行出错和用例不通过分开计。模型或产品报错时（例如模型超时、网络中断，Agent 把错误码当作回答结束），这一次重复的 `error_code` 写明原因，它不算通过，但也不是断言失败。报告每类的 `failed` 分成 `errored`（有一次重复运行出错）和 `assertion_failed`（有一次重复跑完了、断言没过），门槛仍把 `failed` 全部算作不通过。看到 `errored`，先排查模型服务或重跑这条用例，不要按答错去调提示词。
- `tool_called` 比对的 `args` 是程序实际查询用的参数：用户只说店名、模型把店名填进 `store_id`／`store_ids` 时，W06 产品先换成门店编号再查（结果里有 `store_names_resolved`），`output.json` 的 `tool_calls` 里 `args` 记换成编号后的参数，模型原来写的另记在 `model_args`。所以断言里写门店编号，模型填编号或填店名都按实际查的门店判定。
- `denial` 断言除了拒绝码，还可以检查拒绝原因：`"reason_required": true` 要求这次拒绝带了原因，`"reason_contains": ["门店范围", "管辖"]` 要求原因含其中一个词。原因是你的 W06 策略随拒绝码返回给模型的那句话；回答有没有把原因讲给用户，另外判断回答文字。不加这两个参数时，只看拒绝码，和原来一样。
- 有失败用例时 Promptfoo 退出码是 100，这不是运行出错；看 `run.py import` 的分组结果。
- 不要给必做断言设用例级 `threshold`，也不要用 `contains` 去匹配 JSON 输出。
- 选做的大模型评分（`llm-rubric`）只能经 Promptfoo 用：写在 `promptfooconfig.yaml` 的 `defaultTest` 里（示例配置末尾有注释掉的写法），会加到每条用例上；不要写进用例 jsonl，校验会报「类型未知」。评分模型要在 `defaultTest.options.provider` 里写明（例如 `openai:chat:模型名`，`apiBaseUrl` 写到 `/v1`，`apiKeyEnvar` 写放密钥的环境变量），不写会用 Promptfoo 的默认服务。评分模型读到的是每条用例的 Harness 输出（模型视图），按你 W06 的数据去向约定选服务。结论看 Promptfoo 网页或导出 JSON 里名为 `llm-rubric` 的指标；`run.py import` 仍只按确定性断言判 `pass`，Promptfoo 的整行结论（含评分）另存为 `promptfoo_pass`，回归报告的门槛不看它。评分没过或评分服务出错时，Promptfoo 退出码是 100，`import` 照常完成。
- 每条用例的输出目录里只有模型视图；界面视图含姓名，默认不保存。
