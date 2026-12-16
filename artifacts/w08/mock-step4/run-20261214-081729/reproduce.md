# 复现步骤（run-20261214-081729）

在工程根目录 `/Users/sunhuanyu/orca/workspaces/fde-study/w08` 运行。客户端禁代理：脚本用 `ProxyHandler({})`；curl 需加 `--noproxy '*'`。全程只连 `127.0.0.1`，不出外网。

## 1. 起 Mock（终端 1，每次用新数据库文件，不覆盖旧库）

```sh
.venv/bin/python tools/w08.py mock --db work/marketing-try-step4-20261214-081729.sqlite --port 8780
# 打印 {"url": "http://127.0.0.1:8780", "db": "..."} 即已就绪；试完 Ctrl-C 停掉
```

## 2. 跑十项（终端 2）

```sh
.venv/bin/python work/try_mock.py artifacts/w08/mock-step4/run-20261214-081729
```

脚本是 `work/try_mock.py`：十项调用与任务书路线第 4 步示例脚本一一对应，只加了记录（每次请求/响应摘要写入运行目录 `requests_summary.json`，`Authorization` 头只记凭据用途标签不记明文）。要重跑整轮，换新的 `--db` 文件和新运行目录，否则业务号已用过。

## 3. 本轮实际执行记录

- Mock 启动 PID：23392（本轮独占，试完已停止）
- 十项控制台输出：`console_output.txt`
- 请求/响应完整摘要：`requests_summary.json`
- Mock 启动输出：`mock_start.txt`（stderr：`mock_stderr.txt`，为空）

## 4. 凭据说明

- 技术账号 `qinghe-tech-demo-token`：第 1～6、8～10 步使用。
- 管理员 `qinghe-test-admin-token`：只用于第 7 步打开 `timeout_after_commit` 测试开关（以及本文的 health 检查不需要凭据）。两个凭据都是课程本地 Mock 演示凭据，只在本机 Mock 上有效，不进连接器。
