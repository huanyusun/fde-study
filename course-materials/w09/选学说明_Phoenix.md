# 选学：用 Phoenix 在本机看 trace

> 选学说明 v0.1｜2026-11-08，待作者审阅。依据：
> - 课程方本机实测：macOS arm64，Phoenix 19.18.0；
> - 国内下载实测（2026-11-07，北京电信一处、一个时段）。
>
> 适用工程 `w09-release-candidate-20261107.13`（在 `.6` 上实测；`.7`、`.8` 只改了指标查询的 trace 与维度解析，`.9` 只在动作说明里加了一句，`.10` 只改一句登录提示，`.11` 只给指标问答的结果加行数上限，`.12` 只改 W06 矩阵的缺字段检查，`.13` 只改评测报告的统计、一条断言的读法和会员工具参数报错的明细，导出方式不变）。Windows 原生和 WSL2 上没有实测。

这是课程方图解用的方案。

这一项是选学。必做只看本机文件导出的 `trace.jsonl` 和 8 份产出物，评分不看任何界面。想在网页上看一轮请求的 span 树，可以照下面做。全程只在自己电脑上运行，Phoenix 本身不调用大模型；跑用例照常会调用你配好的模型服务，一条用例就够看。

Phoenix 用 Elastic License 2.0，自己电脑上用没有问题，但不能拿它给别人提供托管服务。它不是审计方案，审计字段和保留期照旧放在动作日志和检查器里。

## 要准备的

- **Python 3.12**：不要装进工程的 `.venv`（那是 3.11），另建一个环境。用 3.11 能装上，但启动报错。
- **磁盘**：约 1 GB。
- **下载量**：全量依赖约 120 MB，按 10 分钟估。国内实测从清华镜像下 91 个文件，用了 7 分多钟。
- **Windows**：用 WSL2，在 WSL2 的 Ubuntu 里按下面的步骤装，没有实测。
  - 第一次 `wsl --install` 要从 GitHub 下 WSL 本体、再从微软下 Ubuntu，国内都能下完，但很慢；预留 30 分钟以上，中断了重跑同一条命令。
- **Docker**：Phoenix 的 Docker 镜像在 Docker Hub 上，国内拉不到，所以只给 pip 方式。

## 步骤

```sh
python3.12 -m venv ~/fde-phoenix
~/fde-phoenix/bin/pip install --isolated -i https://pypi.tuna.tsinghua.edu.cn/simple arize-phoenix==19.18.0
~/fde-phoenix/bin/phoenix serve
```

清华镜像慢或不通时，把 `-i` 后面换成阿里镜像 `https://mirrors.aliyun.com/pypi/simple/`。启动后浏览器打开 `http://127.0.0.1:6006`。

另开一个终端，进入工程目录，让 Agent 把 trace 同时发给 Phoenix：

```sh
export FDE_OTLP_ENDPOINT=http://127.0.0.1:6006/v1/traces
export no_proxy=127.0.0.1,localhost
```

然后照常跑一条用例，例如：

```sh
.venv/bin/python evals/w09/run.py run --home work/w09-home --sets artifacts/w07 --increments artifacts/w08 --out work/run-phoenix --label phoenix --sso-data 数据目录 --ids G8-01
```

本机的 `trace.jsonl` 照样会写，Phoenix 里多一份。只想先看看 Phoenix 的界面，可以拿任意一条用例跑一次，不必跑全量。

## 看到的和看不到的

- **能看到**：每轮一棵树，根是 `agent.run`，下面有 `model.call`、`tool.call`、`action.*`、`marketing.request`、`guardrail.check`，属性都在。
- **看不到**：Phoenix 不认识课程工程自己的属性名，span 类型显示 UNKNOWN，模型名和 token 不会显示在它的专门栏位里，要点开属性看。这不影响作业。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `Can not perform a '--user' install` | pip 配置里有 `user=true`，命令里加 `--isolated`（上面已加） |
| 用 3.11 启动报 dataclass 相关的错 | 换 Python 3.12 |
| 下载很慢或中断 | 换阿里镜像重跑同一条命令，已下的不会重下 |
| Phoenix 里没有数据 | 先确认 `phoenix serve` 还在运行，再确认环境变量是在跑用例的那个终端里设的；本机开了代理时一定要设 `no_proxy=127.0.0.1,localhost` |
| 产出物里的 trace 和 Phoenix 显示的对不上 | 以 `trace.jsonl` 为准；Phoenix 只是另一种看法，检查器只读文件 |
