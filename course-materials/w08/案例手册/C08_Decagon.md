# C08｜Decagon：从回答问题到执行退款

> 案例卡 v1.0｜2026-11-03｜配合 W08-V08 阅读。

行业：客服软件（跨行业）。案例类型：厂商产品实践。首次主讲：W08；本次使用：W08-V08（补充）；重点格：需求、验收。

Decagon 是一家做 AI 客服 Agent 的公司。本卡依据 Anthropic 发布的客户案例（受访人是 Decagon 的 CTO）和 Decagon 自己的博客整理，全部是厂商自述，没有指向某个具名客户的退款项目。

## 六格概览

| 进场 | 需求 | MVP |
| --- | --- | --- |
| 这是客服 Agent 产品的跨客户实践，没有指向一个具名的退款项目。进场过程未披露。 | 不只回答问题，还要替客户把事办完。CTO 说，他们的 Agent 不是告诉用户怎样退款，而是检查资格，通过支付系统处理退款，把人工客服要做的步骤完整做完。 | 现有产品的两条说法：退款、核验身份这类敏感动作，关键的校验步骤在代码里执行；编写 Agent 的工作流程时，要写明怎样才算事情完成了，以及什么时候应该转给人。这是现在的产品，首版过程未披露。 |

| 变更 | 验收 | 沉淀 |
| --- | --- | --- |
| 单个客户项目的变更记录未披露。 | 额度上限、人工检查点、降级机制都未披露，退款的错误率和验收门槛也未披露。公开材料能说明，按厂商的说法，直接执行退款的 Agent 产品已经有了；不能证明一套完整的控制机制已经建好。 | 这是产品能力的叙述，不能推定每个客户都用同一套退款政策。 |

**本周判断（教学分析）**：Agent 从回答问题变成执行动作，至少要多关注四件事：由谁审批、额度多少；重复执行怎样避免；结果未知时怎样处理；出错以后怎样补救。退款打出去以后，一般不是点一下就能退回来的，要靠另一笔业务动作或者人工处置来弥补，这属于补偿，跟回滚并不等价。「关键校验放在代码里」与第七讲一致：授权由程序判断，硬规则不写进提示词。这四件事是我们的推演，不是 Decagon 的实现。

**未披露**：谁来确认、额度多少；同一笔退款重复发出时怎样处理；超时后怎样查清退没退成；退错以后怎样补偿；退款的错误率和验收门槛。

**迁移到青禾**：青禾的业务动作同样要在执行前把这四件事写清楚；硬规则的校验交给程序，不写进提示词。

**不能照搬**：退款是客服场景里的动作，和青禾的动作对象、规则不同；材料来自厂商的博客和客户案例页，不是独立审计。Decagon 博客里「超过阈值的退款要人工批准」是写给买方的选型提问，不能说成 Decagon 已经实现。

**出处**

- Anthropic 客户案例：Decagon，https://claude.com/customers/decagon ，页面未标日期（网页存档最早快照 2025-10-10），2026-10-29 读；CTO Ashwin Sreenivas 关于检查资格、通过支付系统处理退款的说法。
- Decagon 博客，Bihan Jiang（Director of Product），《Why Decagon built Agent Operating Procedures》，2025-04-08，https://decagon.ai/blog/why-we-built-aop ，2026-10-29 读；「executing key validation steps in code」一句。
- Decagon 博客，Ryan Smith（Director of Marketing），《Agent Operating Procedures: From Manual SOPs to Automated AI Logic》，2025-11-26，https://decagon.ai/blog/from-sops-to-agent-operating-procedures ，2026-10-29 读；「Specify what success looks like and when the AI should escalate to a human」一句。
