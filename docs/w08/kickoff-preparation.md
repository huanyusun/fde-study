# W08 开课准备报告

> 生成日期：2026-12-13。工作区：`/Users/sunhuanyu/orca/workspaces/fde-study/w08`；分支：`huanyusun/w08`；HEAD：`28de93b`。本报告只记录本地准备结果，未 commit、未 push、未开/合 PR。

## 一、结论

W08 开课准备已完成到「可开工」状态：课程 13 篇文章（3 篇文字 + 10 节视频）全部抓到并校验完整，2 个附件包已下载解压，10 份字幕稿与 10 篇学习笔记已生成，工程包升级到 `w08-action-candidate-20261029.15`，环境安装完成，测试全绿，W05/W06/W08 三条绑定完成，数据条数与版本核对一致。本次未做访谈、未跑付费模型、未写作业正文，符合「只做开课准备」的范围。

## 二、工作区与继承基线

- 新工作区从 `huanyusun/w07` 起步，保留 W07 全部已提交成果与未提交的本地环境。
- 开工时 W07 PR #7 仍为 OPEN；抓课期间远端已完成合并，复核时 PR #7 状态为 `MERGED`，`origin/main` 从 `71027c2` 前进到 `28de93b`（`Merge pull request #7 from huanyusun/huanyusun/w07`）。
- W07 分支 `a56272d` 的树与合并后的 `main` 树完全相同（均为 `ae0cf4e`）。因此把 `huanyusun/w08` 快进到 `28de93b`，没有产生新提交，也没有改动任何文件内容。现在 `origin/main...HEAD` 为 `0 0`。
- 未合并 PR、未改 W07 工作区、未改 W07 分支。
- W07 工作区有两个未提交文件，只读核查后未复制：
  - `test.py`：一道 LeetCode 题的本地调试脚本，与 W08 无关。
  - `uv.lock`：环境依赖锁，W08 用 `requirements-w06.local.txt` 重建环境，不需要它。
  - 没有发现 W07 作业正文、访谈记录或其他重要交付物处于未提交状态。

## 三、课程抓取（Orca 内置浏览器）

- 标签核验：`orca tab list --worktree all` 找到 `browserPageId=9f0d2ff8-4edd-4c84-abb1-f7283111b04a`，URL `https://u.geekbang.com/lesson/909?article=1040865`，标题「W07 作业提交」，`loaded=true`。页面用 `exec --command read` 读取正常，没有白屏；页面显示已登录账号，W07 提交记录与批改状态可见。
- 协调者随后要求把原页留给 W07 批改检查、W08 另开独立标签。已在 W08 工作区创建新标签并固定 `browserPageId=83509006-f7e4-4c12-96a3-dc46b5e7fdfc`（同一默认 profile，保留登录态，未加 `--focus`）；新页读取正常，显示 W08 章节和已登录账号。后续 W08 操作只用这个 page ID，不再导航或点击原页。
- 抓取方式：在已登录课程页内用 `orca eval --page <id>` 执行同源 `fetch`，`credentials:'include'`，请求 `https://u.geekbang.com/serv/v1/`。
- 接口：
  - `POST /myclass/info` `{class_id:909}` → `downloads/w08/class-info-2026-12-13.json`。
  - 逐篇 `POST /myclass/article` `{class_id:909,article_id:N}` → `downloads/w08/article-<id>.json`。
- 文章数量：W08 共 **13 篇**，其中文字 3 篇、视频 **10 节**（不是预设的九节）。
  - 文字：1043207 本周学习提示、1043209 W08 课件下载、1043210 W08 作业提交。
  - 视频：1043212、1043213、1043214、1043216、1043217、1043218、1043220、1043222、1043223、1043224。
- 字幕完整性：10 节视频共 **221 段**、**48,076 字**，逐段 `content` 均非空、`seconds` 均存在；总时长 **14,215 秒（3 小时 56 分 55 秒）**，与学习提示「约 3 小时 57 分」一致。没有缺失文章或空字幕。
- 文字正文已转 Markdown：`downloads/w08/text-1043207.md`、`text-1043210.md`。原始 JSON 与 HTML 全部留在 `downloads/w08/`，未在聊天打印全文。
- 未出现登录要求；没有读取浏览器密码，没有绕过登录，没有切到外部 Chrome。

## 四、材料与附件

| 附件 | 来源 | 大小 | 落点 |
| --- | --- | --- | --- |
| W08 2026-12-09.zip（材料包） | article 1043210 / file_id 13645 | 570,173 字节 | `downloads/w08/W08-2026-12-09.zip` |
| FDE W08 2026-12-09.zip（课件） | article 1043209 / file_id 13644 | 316,538,172 字节 | `downloads/w08/FDE-W08-lectures-2026-12-09.zip` |

- 材料包解压 **31 个文件**：使用说明、任务书、输入与工程说明、访谈参考、2 份客户材料、3 份案例手册、2 份模板、工程 zip、W07 checkpoint。文件名按 UTF-8 修复，未出现乱码。
- 课件包解压 **10 个 PDF**，共 **231 页**；已删除 `__MACOSX` 与 `.DS_Store`。PDF 按既有规则不进 git。
- 任务书、使用说明、访谈参考、客户材料、模板、案例手册已复制到 `course-materials/w08/`；zip 与原始 JSON 留在 `downloads/w08/`（整个目录已在 `.gitignore`）。
- 工程包 SHA-256 实测 `0acbb398acf8bc3a511a87b386f544aad522ac72a3392eb112d441726e5f8dc8`，与《输入与工程说明》一致。

## 五、字幕稿与学习笔记

- 字幕稿：`notes/w08/transcripts/` 下 10 份，按「标题 + 来源引用块 + AI 课堂笔记 + 逐段文稿（`### [MM:SS]`）」格式生成；字幕稿目录已被 `.gitignore` 忽略。
- 学习笔记：`notes/w08/` 下 **10 篇**，对应 V01–V10，按 W07 风格写：一级标题不带周前缀、引用块元数据 + 一句定位、`## 核心方法与机制` 8–15 条、`## 与青禾沙盘的连接点`、`## 可用于作业的证据 / 判断`。
- AI 转写中的「清河」已按课程口径改为「青禾」；人名统一为赵总监、沈总、老周、小林、陈姐、王经理。
- 笔记总字数约 57KB（UTF-8 字节），没有把字幕原文整段复制成笔记。

## 六、工程升级

- 工程版本：`w08-action-candidate-20261029.15`；包内修订号：`store-name-20261207`；数据：`qinghe-w05-v2.0-candidate.2`；规则：`qinghe-w05-rules-20261008.1`。与任务书 v0.8、输入说明 v0.5 一致。
- 解压到 `downloads/w08/engine-staging/fde-student-w08-action-candidate-20261029.15/`，共 244 个文件。
- `rsync` 先 dry-run 再执行：**0 条删除**；排除根目录 `README.md`、`RELEASE.md`、`.gitignore`、`.gitattributes`，并排除 `customer/` 以免覆盖已有客户代码。根目录四个自维护文件未变。
- `customer/w05`、`customer/w06`、`customer/w07` 均未被覆盖（`git status customer/` 只有新增的 `customer/w08/`）。
- `customer/w08/` 只复制了工程包里的脚手架三件套：`connectors.py`、`confirmation.py`、`limits.yaml`。
- `contracts/w08/qinghe_actions.json` 的 `security_policy` 已从课程 checkpoint 的 `qinghe-member-data-boundary@0.2.2` 改为本项目 W06 的 `qinghe-w06-boundary@0.1`；W06 的 YAML 与 `policy.py` 两处一致。
- `.gitignore` 追加：`downloads/w08/`、`course-materials/w08/**/*.zip`、`lectures/w08/`、`work/w08-home/`。

## 七、环境

- Python：3.11.14（`uv venv --python 3.11`）。
- 依赖：`requirements-w06.local.txt` 安装完成；中文模型 `zh_core_web_sm-3.8.0` 从 W06 wheel 本地安装（已复制到 `downloads/w08/`）。
- `pip check`：`No broken requirements found.`
- 未在本 shell 配置模型环境变量；本次不跑付费模型，符合范围。

## 八、检查结果

### 8.1 单元测试

```text
PYTHONPATH=platform .venv/bin/python -m pytest tests/ -q
293 passed, 75 subtests passed in 100.68s
```

- 实测 **293 过、0 失败**。
- W07 记忆里记录过 `tests/test_w02_workflow.py` 有 5 个旧失败；在 W08 当前包与当前分支上未复现。这里按实际输出记录，不伪造失败，也不声称旧问题已被修复；只能说明本次基线没有这些失败。

### 8.2 绑定

```text
tools/w05.py bind → home work/w08-home，4 个共享工具
tools/w06.py bind → policy qinghe-w06-boundary@0.1，19 个文件
tools/w08.py bind → ontology w05_member@9341448e90bb，actions {}，confirmation true，limits true，5 个文件
tools/w06.py accounts → 总部、大区、店长、管理层等账号
```

- `actions {}` 是脚手架的预期结果，说明还没有注册动作工具。
- home：`work/w08-home`；准备目录：`work/prepared-w08`（从 W07 的 `prepared-2` 复制，433MB，自包含，不改 W07）。
- 绑定结果：`work/bind_result-w08.json`。

### 8.3 用例校验

```text
evals/w08/run.py validate --sets artifacts/w07 --increments evals/w08/examples
cases: golden 10, edge 9, safety 12
errors: []
```

- W07 三类集与 W08 示范用例的格式全部通过，没有字段错误或编号冲突。

### 8.4 Mock 冒烟

- `tools/w08.py mock --db work/w08-smoke/marketing.sqlite --port 8781` 启动成功。
- 带技术账号凭据请求 `GET /v1/coupon-templates` 返回 200 和 4 个券模板；不带凭据返回 401。
- 冒烟后已停止进程并删除临时数据库，端口已释放。

## 九、数据核验

- 数据版本：`qinghe-w05-v2.0-candidate.2`；规则版本：`qinghe-w05-rules-20261008.1`；与任务书一致。
- `work/prepared-w08/cleaned/manifest.json` 与 `reconciliation.json`：

| 项 | 条数 |
| --- | --- |
| 来源账户（CRM 119,754 + POS 43,912） | 163,666 |
| 已核实统一会员 | 75,821 |
| 未决来源独立财务桶 | 12,001 |
| 财务实体 / 会员粒度 | 87,822 |
| 合并接受订单 | 195,336 |
| 门店 | 403 |
| 会员卡（接受） | 16,349 |

- 与 `docs/w05/business_model.md` 记录完全一致：119,754 + 43,912 = 163,666；75,821 + 12,001 = 87,822；CRM 168,253 − 隔离 252 − 去重 336 = 167,665，加 POS 27,671 = 195,336；门店 403；卡 16,649 − 员工卡 299 = 16,349。
- `work/prepared-w08/library/validation.json`：`{"passed": true, "failures": []}`。
- 投影文件记录 `schema_sha256=9341448e90bb...`、`data_version=qinghe-w05-v2.0-candidate.2`、`rules_version=qinghe-w05-rules-20261008.1`，与绑定结果一致。

## 十、权限边界与本周判断

这些是读课程原始材料得到的结论，只作准备记录，不是作业答案。

- **确认档位只有三档**：`confirm_before`、`notify_after`、`deny`。本周沙盘最松一档是「执行后通知」，**不要求实现「自动执行」**；「自动执行」出现在方案讨论里，不是代码要实现的档位。
- **授权、上限、联系限制必须由程序判断**，写进提示词按未达标处理；`limits.yaml` 里任何上限为空，确认策略一律 `deny`。
- **技术账号只有五项权限**：`coupon:issue`、`coupon:read`、`coupon:revoke`、`tag:read`、`tag:write`；不开会员资料修改，「请勿再联系」「勿发短信」这类联系限制标签不对技术账号开放。
- **赵总监第 3 条「已使用的券也要退回来」在接口上做不到撤销**：已核销券撤销返回 409 `COUPON_REDEEMED`，只能补偿。这条应改写为可落地的补偿方案，并写清由谁、按什么规则补偿。
- **赵总监第 4 条「先跑两周，没出问题就全自动」不是可检验条件**：要改写成指标、阈值、时间窗、覆盖面、确认人五要素齐全的升级条件，另写退回条件。
- **上限数值必须访谈确认**，不能自行编造；没问到的在方案里写待确认，在 `limits.yaml` 留空。营销系统的 50,000 元月预算是公司账户配置，不是 Agent 可动用额度。
- **提交范围**：只打包 `customer/w08/`、`artifacts/w08/`、`docs/w08/acceptance_alignment.md`，以及本周为回归改过的 W07 文件；不交工程目录、仓库链接、密钥、`.venv`、数据库和课程原始数据。

## 十一、本地改动清单

已修改的跟踪文件（8 个）：

- `.gitignore`
- `MANIFEST.json`
- `platform/fde_product/extraction_workflow.py`
- `platform/fde_product/w05/integration.py`
- `platform/fde_product/w06/testing.py`
- `platform/fde_product/web.py`
- `tests/test_w06_security.py`
- `tools/product.py`

新增目录 / 文件：

- `contracts/w08/`
- `customer/w08/`（脚手架三件套）
- `docs/w08/`（`README.md`、`marketing_api.md`）
- `docs/w07/README.md`（工程包补发的文档）
- `evals/w08/`
- `platform/fde_product/w08/`
- `tools/w08.py`
- `course-materials/w08/`
- `notes/w08/`（10 篇笔记，字幕稿在忽略目录）
- `bind.json`、`work/bind_result-w08.json`（本地绑定记录，未入库）
- `downloads/w08/`、`work/prepared-w08/`、`work/w08-home/`、`lectures/w08/`（均按规则忽略）

未改动：`customer/w05/`、`customer/w06/`、`customer/w07/`、根目录 `README.md`、`RELEASE.md`、`.gitattributes`。

## 十二、阻塞与待确认

没有硬阻塞，可以开工。需要 owner 或后续步骤确认的事项：

1. **模型环境**：本次没有配置 `FDE_MODEL_*`，也没有跑真实模型。开工作业第 5 步前要确认模型服务、密钥、超时和输出上限；密钥只放 shell 或 `.env.local`，不进任何文件。
2. **访谈**：访谈系统入口和账号由课程通知提供；本次未登录、未约谈。赵总监、沈总、老周必访，小林建议访。
3. **上限与补偿规则**：发券单次人数、单张面额、月度预算，标签范围，触达会员档位，补偿规则，都要在访谈中确认；未确认前保持待确认、`limits.yaml` 留空。
4. **W07 旧测试**：W07 记忆中的 5 个 W02 失败在本次未复现，测试全绿；如果后续有人拿 W07 结果对比，按实际输出说明，不补造失败。
5. **PR #7 已合并**：这是抓课期间发生的外部变化；本次只做本地快进，没有推送，也没有改 W07。
6. **作业正文未开始**：`docs/w08/acceptance_alignment.md`、`artifacts/w08/` 三个增量用例、连接器、确认策略、`limits.yaml` 都还是空的或脚手架状态，属于下一阶段工作。

## 十三、绝对路径

- 工作区：`/Users/sunhuanyu/orca/workspaces/fde-study/w08`
- 分支：`huanyusun/w08`（HEAD `28de93b`）
- W08 课程标签：`browserPageId=83509006-f7e4-4c12-96a3-dc46b5e7fdfc`（原页 `9f0d2ff8...` 留给 W07 检查）
- 本报告：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/docs/w08/kickoff-preparation.md`
- 课程原始 JSON：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/downloads/w08/`
- 字幕稿：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/notes/w08/transcripts/`
- 学习笔记：`/Users/sunhuanyu/orca/workspaces/fde-study/w08/notes/w08/`
