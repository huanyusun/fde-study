# 选学：用 Langfuse 自托管在本机看 trace

> 选学说明 v0.1｜2026-11-08，待作者审阅。依据：
> - 课程方本机实测：macOS arm64，OrbStack，Langfuse 4.75.0 官方 docker-compose；
> - 国内下载实测（2026-11-07，北京电信一处、一个时段）。
>
> 适用工程 `w09-release-candidate-20261107.13`（在 `.6` 上实测；`.7`、`.8` 只改了指标查询的 trace 与维度解析，`.9` 只在动作说明里加了一句，`.10` 只改一句登录提示，`.11` 只给指标问答的结果加行数上限，`.12` 只改 W06 矩阵的缺字段检查，`.13` 只改评测报告的统计、一条断言的读法和会员工具参数报错的明细，导出方式不变）。没有实测的：Windows 和 WSL2 上起服务，国内按下面改法完整起一次服务。

课程方的图解和参考答案用的是 Phoenix。国内环境建议先用 Phoenix；Langfuse 按下文改镜像前缀以后能不能完整起来，课程方没有完整实测过，只拉通过 langfuse:3 和 postgres:17。愿意折腾的再试，卡住就换 Phoenix，不影响作业。

这一项是选学，比 Phoenix 重得多：要 Docker，要拉 7 个镜像，国内还要改镜像地址。只想在网页上看 span 树，先试 Phoenix。必做只看本机文件导出的 `trace.jsonl` 和 8 份产出物，评分不看任何界面。

Langfuse 自托管免费版不含审计日志、数据保留和服务端脱敏，**不能当审计方案**。审计字段和保留期照旧放在动作日志和检查器里。

## 要准备的

- **Docker 和 Docker Compose**：Windows 用 WSL2，按 Linux 步骤装，没有实测。第一次 `wsl --install` 很慢，预留 30 分钟以上，中断了重跑同一条命令。
- **磁盘**：约 4 GB 装镜像。官方 compose 要拉 7 个镜像：
  - 来自 `docker.langfuse.com`：langfuse、langfuse-worker、ai-gateway；
  - 来自 `docker.io`：ClickHouse、Redis、Postgres；
  - 来自 `cgr.dev`：MinIO。
  只算 langfuse、ClickHouse、Postgres、Redis 四个，压缩后就约 670 MB。
- **国内网络**：照官方 compose 直接起会失败。
  - Docker Hub 不通，`docker.langfuse.com` 实际跳转到 Docker Hub，也不通；
  - `cgr.dev` 能通；
  - 实测能用的是 DaoCloud 镜像站 `docker.m.daocloud.io`，langfuse 和 postgres 都拉得下来。
  - 镜像站是第三方服务，可用性会变；拉不下来就换 Phoenix，不要在这上面花太多时间。

## 步骤

```sh
mkdir ~/fde-langfuse && cd ~/fde-langfuse
curl -fsSLO https://raw.githubusercontent.com/langfuse/langfuse/main/docker-compose.yml
```

`raw.githubusercontent.com` 国内能通，但慢，这个文件小，等一会儿就好。下好以后打开 `docker-compose.yml`，改三处：

1. **镜像地址**（国内要改）：
   - `docker.langfuse.com/langfuse/` 开头的，换成 `docker.m.daocloud.io/langfuse/`；
   - 没有写主机名的（如 `clickhouse/clickhouse-server`、`redis`、`postgres`），前面加 `docker.m.daocloud.io/`；
   - `cgr.dev` 的 MinIO 不用改。
2. **密码**：标了 `# CHANGEME` 的几处改掉，只在本机用也建议改。
3. **端口**：本机 5432 端口已经有别的数据库时，把 Postgres 的端口映射改成 `127.0.0.1:55432:5432`。

```sh
docker compose up -d
```

浏览器打开 `http://localhost:3000`，注册一个本地账号，建一个项目，在项目设置里生成一对公钥、私钥。

另开一个终端，进入工程目录：

```sh
export FDE_OTLP_ENDPOINT=http://localhost:3000/api/public/otel/v1/traces
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic $(printf '%s' '公钥:私钥' | base64)"
export no_proxy=127.0.0.1,localhost
```

然后照常跑一条用例，写法和 Phoenix 说明里的一样，例如 `--ids G8-01`。本机的 `trace.jsonl` 照样会写。

用完关掉：`docker compose down`。连数据一起删：`docker compose down -v`。

## 看到的和看不到的

- **能看到**：每轮的 span 都在，属性存成 metadata。
- **看不到**：
  - Langfuse 不认识课程工程自己的属性名，模型名、用量栏是空的，要看 metadata；
  - v4 的旧查询接口 `/api/public/traces` 用不了；
  - 只收 HTTP，不收 gRPC。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `docker compose up` 卡在拉镜像，或报连接失败、超时 | 国内直连 Docker Hub 不通，按步骤第 1 处改镜像地址；还不行就换 Phoenix |
| `Bind for 0.0.0.0:5432 failed: port is already allocated` | 本机已有数据库占着 5432，把 Postgres 的端口映射改成 `127.0.0.1:55432:5432` 后重新 `docker compose up -d` |
| Langfuse 里没有数据 | 检查公钥、私钥和 Basic 头；确认地址是 `/api/public/otel/v1/traces`；本机开了代理时一定要设 `no_proxy=127.0.0.1,localhost` |
| 产出物里的 trace 和 Langfuse 显示的对不上 | 以 `trace.jsonl` 为准；Langfuse 只是另一种看法，检查器只读文件 |
