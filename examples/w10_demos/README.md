# W10 演示代码：三段小数据

W10 技术课（V05）上演示的三段代码和小数据。场景是一家烘焙连锁，字段和官方数据包 v3 不同，数也和官方数据无关。三段互不相连，各演示分析模块里的一步怎样写、怎样用手算得出的小数据验证。给自己的模块写测试时，可以照着改。

| 文件 | 演示什么 | 小数据 |
| --- | --- | --- |
| `demo1_entry_rule.py` | 按入组那一刻判断资格、60 天内不重复入组；两种错法的名单和数 | `demo1_members.csv`：7 个会员 |
| `demo2_strata_weights.py` | 分层与两种权重：合并直接算、按被覆盖的人次加权、按比较人群的人次加权 | `demo2_layers.csv`：两档会员 |
| `demo3_cluster_interval.py` | 一个回购率的区间：人次当成互不相干，和按会员聚类；聚类这一种和课程方的 `interval()` 一致 | `demo3_records.csv`：8 个会员、20 人次 |

都在工程根目录运行，不调用模型：

```sh
.venv/bin/python examples/w10_demos/demo1_entry_rule.py
.venv/bin/python examples/w10_demos/demo2_strata_weights.py
.venv/bin/python examples/w10_demos/demo3_cluster_interval.py
.venv/bin/python -m pytest examples/w10_demos -q
```

官方数据上的口径以《作业任务书》「分析口径」表为准；演示为了好算做了简化（只看三个判断日、每人最多买一次、没有消费档和排除条件）。作业里可归因增量的区间由 `platform/fde_product/w10/interval.py` 合成，演示三只演示其中一个回购率。
