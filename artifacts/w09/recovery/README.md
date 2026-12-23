# recovery/：恢复预案与演练待办

> **如实声明：本目录目前是恢复预案，不是演练记录。** 任务书要求「应急与回滚」的证据是演练记录；本周未演练，命令输出留档是上线评审前的待办（见下）。机制行为以产品测试为依据，每份预案开头列出对应测试。

## 预案清单

| 文件 | 覆盖机制 | 行为依据（产品测试） |
| --- | --- | --- |
| `release-rollback-plan.md` | 生产版本回滚（发布开关：代码、配置、提示词、数据四份一起切） | `tests/test_w09_product_release.py` |
| `emergency-stop-plan.md` | 一键停止与恢复 | `tests/test_w09_product_runtime.py`、`tests/test_w09_product_sso.py` |
| `data-version-plan.md` | 数据版本冻结、切换与回退 | `tests/test_w09_product_data.py` |
| `answer-and-action-recovery-semantics.md` | 回答层恢复语义与动作层结果未知处理 | `tests/test_w05_final_recovery.py`、W08 动作语义（撤销/回滚/补偿） |

## 演练待办（上线评审前完成，输出按原命令存本目录）

```sh
mkdir -p artifacts/w09/recovery
.venv/bin/python tools/w09.py release snapshot v1 > artifacts/w09/recovery/snapshot-v1.json
# 改一处配置（例如 customer/w08/limits.yaml 里一个上限），再记一个版本
.venv/bin/python tools/w09.py release snapshot v2 > artifacts/w09/recovery/snapshot-v2.json
.venv/bin/python tools/w09.py release switch v1 > artifacts/w09/recovery/switch-back-v1.json
.venv/bin/python tools/w09.py release check > artifacts/w09/recovery/check-after-switch.json   # consistent 须为 true
.venv/bin/python tools/w09.py stop --home work/w09-home --reason 演练 > artifacts/w09/recovery/stop.json
# 页面上试提出一个动作，应当被拒（EMERGENCY_STOP）；记下页面的话
.venv/bin/python tools/w09.py resume --home work/w09-home > artifacts/w09/recovery/resume.json
.venv/bin/python tools/w09.py data freeze --prepared work/w05-prepared --home work/w09-home --out work/data-expected.json > artifacts/w09/recovery/data-freeze.json
.venv/bin/python tools/w09.py data active > artifacts/w09/recovery/data-active.json
```

完成标准（任务书路线第 9 步）：切回 v1 后 `release check` 的 `consistent` 为 true；停止期间动作被拒；恢复后能再提出。演练时按 `docs/w09/launch_checklist.md` 第五节的接手演练步骤一起做，参加人：项目组、老周组内运维同事、拟任业务知识确认人小林。

## 演练顺序的约束（来自机制测试与任务书报错对照表）

1. 先 `release snapshot` 当前状态再切换：`release switch` 会把文件换回那个版本（`RELEASE_EXISTS` 换版本号重记）。
2. 代码和配置一起切：只切代码会被 `release check` 报不一致（test_w09_product_release.py 的反例用例）。
3. 「代码」一份包含整个 `customer/w09/`：记版本之后才加进去的文件，切回时会被拿掉——所以成本（cost_inputs.yaml）等文件先做完再记版本。
4. `data active` 之前必须先 `data freeze`，否则报 `NO_ACTIVE_DATA`。
5. 停止期间动作被拒、恢复后要重新提出重新确认，旧确认作废——恢复不走旧确认。
