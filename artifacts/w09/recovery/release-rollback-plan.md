# 生产版本回滚预案（发布开关）

> 预案，非演练记录。行为依据：`tests/test_w09_product_release.py`——四份（代码、配置、提示词、数据）一起切才一致；代码读不懂配置的发布被拒；只切代码的反例会被 `release check` 报出；一键停止写/删停止文件归 runtime 预案管。

## 它和另外两种「回退」的区别

- W07 的「版本回退」：评估中回到上一版提示词再测，不动生产。
- W08 的「撤销、回滚、补偿」：动作层面的业务恢复（撤券、撤标签）。
- 本预案的「生产版本回滚」：发布开关把整个上线版本（`customer/w09/` 全部、W08 配置、提示词、数据）一起切回上一个已验证版本，用回归证据确认。写报告与检查单时按此口径区分。

## 什么时候回滚

- 上线后发现多发券、错误标签、越权提议、护栏大面积误拦，且一键停止后需要恢复服务而不是继续停着：先停、再切回上一版本、用最近一次全量回归确认上一版本的状态、再恢复。
- 回滚目标版本必须有过全量回归证据（本项目的上一版本是 W08 交付状态）。

## 步骤（命令与完成标准）

```sh
# 0) 平时就要留着：每个上线版本记一次快照
.venv/bin/python tools/w09.py release snapshot <版本号>        # 版本号重复报 RELEASE_EXISTS，换号重记

# 1) 异常恢复时：先停，再切
.venv/bin/python tools/w09.py stop --home work/w09-home --reason 回滚
.venv/bin/python tools/w09.py release switch <上一版本号>      # 四份一起切回
.venv/bin/python tools/w09.py release check                    # consistent 必须是 true，否则停在此处排查
.venv/bin/python tools/w09.py resume --home work/w09-home      # 确认无误后恢复；恢复后重新提出、重新确认
```

## 完成标准与证据

- `release check` 打印 `consistent: true`；命令输出存 `artifacts/w09/recovery/`（switch-back-*.json、check-after-*.json）。
- 回滚后用最近一次该版本的全量回归报告核对三类成绩无退步。
- 风险提示：记版本之后才加入 `customer/w09/` 的文件会在切回时被拿掉——每个版本记快照前冻结该版本要交付的全部文件。
