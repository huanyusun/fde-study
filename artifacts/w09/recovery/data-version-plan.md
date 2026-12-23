# 数据版本预案

> 预案，非演练记录。行为依据：`tests/test_w09_product_data.py`——数据只在检查通过后切入新 home；坏快照检查不过、不切入；回滚使前一对（快照与绑定）生效、不重新绑定；没有可回退目标时报错而非清空。

## 现状（如实）

- 现用数据版本：`qinghe-w05-v2.0-candidate.2`（W05 核验通过，W06–W09 沿用）；本周不新增 ETL 开发，只有一个数据版本。
- 目标版本：无。检查依据：W05 的 `data_check.json` 核验记录。
- `data freeze` / `data active` 演示未做：上线评审前按下方步骤演练并把输出存 `artifacts/w09/recovery/`。

## 步骤

```sh
# 记下现用版本（冻结后才能查看）
.venv/bin/python tools/w09.py data freeze --prepared work/w05-prepared --home work/w09-home --out work/data-expected.json > artifacts/w09/recovery/data-freeze.json
.venv/bin/python tools/w09.py data active > artifacts/w09/recovery/data-active.json
```

- 准备目录必须在 `bind.json` 的 `prepared`（`work/w05-prepared`），放别处报 `RELEASE_PART_MISSING`。
- 未冻结就运行 `data active` 报 `NO_ACTIVE_DATA`。

## 回退条件与恢复验证

- 回退条件：数据版本切换后评估无退步的结论不成立、或数据检查（`data_check`）发现问题——切回上一个已冻结版本。
- 恢复验证：切回后重跑 `data freeze` + `data active`，比对 `work/data-expected.json` 与当前活动版本一致；再跑一次全量回归确认无退步。
- 未来新增数据版本时的门槛（机制保证）：新版本快照必须先通过 `data` 的检查才会被切入；检查不过的快照不会被使用，无需人工拦截。
