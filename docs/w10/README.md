# W10 工程说明：效果归因与自查

本周在 W09 工程上加这些东西，都不调用模型：分析模块的骨架、区间函数、练习数据包、三段演示代码，归因产出物的契约与自查、对账。本周不改 Agent，也不调用模型。作业要求以材料包的《作业任务书》为准；分析口径以任务书写死的为准。

## 1. 数据

官方数据包 v3（`qinghe-w10-v3.0`）单独在材料包 `数据/` 里，照任务书路线第 1 步解到工程的 `data/` 下（`data/qinghe-w10-v3.0`），v2 的订单放 `data/v2`。它是课程方按青禾设定造的教学数据，模拟官方基线 Agent 上线以后的运行期，所有人同一份，不是你自己的系统跑出来的。和 v1、v2 一起用：v1、v2 的订单到 2026-08-31，v3 从 2026-09-01 接着写到快照 2027-01-25。字段与口径见包里的 `README_v3.md`。

## 2. 你写什么

| 位置 | 内容 |
| --- | --- |
| `customer/w10/analysis.py` | 分析模块的骨架：读数（`load()`）和按契约写两份文件（`write_outputs()`）已经写好；入组、结果、分层、估计、检查、公司级、结论各函数由你填，签名、输入输出见每个函数的说明 |
| `customer/w10/test_analysis.py` | 你的模块的测试 |
| `artifacts/w10/` | 两份产出物；对账、练习比对、自查三条命令的输出 `reconcile.json`、`practice_check.txt`、`self_check.txt` |

课程方写好、直接用的：

| 位置 | 内容 |
| --- | --- |
| `platform/fde_product/w10/interval.py` | `interval(rows, coef, point)`：按会员聚类的标准误差与 95% 区间。你给每一格的入组记录和它在增量里的系数，它合成区间，并核对系数和你的点估计是不是同一套 |
| `examples/w10_practice/` | 练习数据包：字段和官方数据包 v3 相同的几十个会员，附每一步的答案。先在它上面逐步对，再上官方数据 |
| `examples/w10_demos/` | 技术课上的三段演示代码和小数据，写测试时可以照着改 |

两份产出物的契约在 `contracts/w10/`：`attribution_result.schema.json`（比较人群、时间窗、原始差、只比上线前后、可归因增量与区间、公司级拆分、指标 ID 与 W05 语义版本引用、结论与边界）、`attribution_checks.schema.json`（每项检查的问题、方法、值、结论、证据）。

## 3. 命令

都在工程根目录运行，都不调用模型。

```sh
mkdir -p artifacts/w10
# 对账：这份 v3 数据自身一致吗（与数据包里的 reconcile.py 相同）
.venv/bin/python tools/w10.py reconcile --package data/qinghe-w10-v3.0 > artifacts/w10/reconcile.json
# 练习：在练习数据包上逐步比对（这里会报每一步差多少）
.venv/bin/python customer/w10/analysis.py --v3 examples/w10_practice/v3 --v2 examples/w10_practice/v2 --out artifacts/w10_practice
.venv/bin/python tools/w10.py check --practice --artifacts artifacts/w10_practice --catalog 你的W03指标库catalog.json > artifacts/w10/practice_check.txt
# 官方数据：第 4～6 步的函数都在练习数据包上对上以后再跑
.venv/bin/python customer/w10/analysis.py --v3 data/qinghe-w10-v3.0 --v2 data/v2 --out artifacts/w10
# 自查：只查契约和写法
.venv/bin/python tools/w10.py check --package data/qinghe-w10-v3.0 --artifacts artifacts/w10 --catalog 你的W03指标库catalog.json > artifacts/w10/self_check.txt
```

三条命令的输出分别存在 `artifacts/w10/reconcile.json`、`practice_check.txt`、`self_check.txt`，屏幕上不再打印；这三份随作业提交。`你的W03指标库catalog.json` 换成自己 W03 的定稿库 `artifacts/w03/library/catalog.json`，W03 用的是 checkpoint 的，换成 W04 材料包里的 `W03_checkpoint/w03-reference/library/catalog.json`。

**自查**输出第一行是「本次没有和标准值比较」。判的项：两份文件合不合契约（`SCHEMA`）；是不是这份发放包（D1）；指标 ID 在不在 W03 指标库、`outcome.metric_id` 写没写进引用（M1，没给 `--catalog` 时只查后一半并给警告）；W05 本体与规则版本（M2）；原始差和只比上线前后都算出来了、区间下沿不大于 0 时结论不写成 `supported`（K1）；九项检查齐全（K2）；假上线日检查写全（K4，选做）；按订单算、报了回传延迟 P95（L1）；回传完整度低于 0.98 的批次不标终值（L2）。可归因增量和原始差或只比上线前后相同时给一条 K1 警告，请检查是否扣了上线前的基线。

`not_judged` 里列的 P1～P4、K1 的距离、K3、L1 的 P95，要和标准结果比较，自查不判，批改时由课程方判。自查通过不等于复现对了。练习数据包上逐步对上，说明口径写对的可能大；官方数据上的数仍由批改判。各编号的含义见 `platform/fde_product/w10/checker.py` 文件开头。

## 4. 绑定

换了这个工程，home 照 W09 的顺序重新绑定（W05、W06、W08）。
