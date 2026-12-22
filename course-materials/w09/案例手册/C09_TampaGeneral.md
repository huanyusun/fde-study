# C09｜Tampa General：系统上线以后，谁在盯、谁拍板、谁接得住

> 案例卡 v1.0｜2026-11-10｜配合 W09-V08 阅读。

行业：医疗（医院运营与护理协调）。案例类型：客户项目（医院与厂商联合披露）。首次主讲：W09；本次使用：W09-V08；重点格：MVP、变更、沉淀。

坦帕综合医院（Tampa General Hospital）是美国佛罗里达州的一家教学医院，2021 年起与 Palantir 合作。本卡依据四类材料整理，分开标注：医院发布的新闻稿（含与 Palantir 联合发布的）；医院高管 2025 年 7 月接受行业媒体访谈时的说法与该文的叙述；Palantir 的客户页与新闻稿；媒体对败血症系统的转述。卡上的数字都是医院自报，计算方法和比较基线没有披露，没有找到独立评估。

## 六格概览

| 进场 | 需求 | MVP |
| --- | --- | --- |
| 2021 年起合作，先用 Palantir 的数据平台 Foundry；按 Palantir 客户页，整合护士排班、在院患者、手术排程等数据。2022 年飓风期间，在已有的数据框架上不到 24 小时做出一个调度应用，之后转为日常使用。立项、选型与采购过程未披露。 | 床位安排、患者流转等运营协调，以及败血症的早发现。2024 年 6 月，医院宣布计划在 Palantir 的人工智能平台 AIP 上建护理协调系统，把医院的专业经验、实时运行状态和大模型做成辅助决策的工具，帮一线排优先级。原文是计划，用的是辅助决策，不是自动决策。 | 公开的是运行中的版本，首版范围未披露。医院高管 2025 年 7 月说，护理协调中心（C3）由原有的协调体系改造而来，覆盖 7 家医院、150 多个地点，「还在部署的早期阶段」，已经在当作全院的运行中枢使用。 |

| 变更 | 验收 | 沉淀 |
| --- | --- | --- |
| 用例从 1 个扩展到 12 个以上（医院 2024 年 6 月披露）。更早时，医院此前使用的一套商业败血症监测工具（供应商未披露），上线后不久被美国食品药品监督管理局（FDA）认定为受监管的医疗器械，要满足新的合规要求，医院只好停用。访谈文章写道，后来由医院内部团队与医师科学家用 AIP 自己设计、部署了败血症应用 Sepsis Hub。按 Palantir 2026 年 10 月的新闻稿，医院开始用本地部署的大模型，按医院自己的风险与隐私标准给大模型流量分类、打标记，敏感数据与大模型处理留在本地，原文说是在已有防护之上再加一层、刚开始做（began work on）。 | 医院披露了运营和败血症的结果数字（见数字口径）。上线前怎样审核、谁批准、正式验收记录，都未披露。据媒体报道，系统发现疑似败血症时通知医院的快速响应团队，由医护人员判断和处置；医院方书面回应把结果归于「使用这些工具的医生、护士和护理团队」。 | 访谈文章写道，医院的分析团队与 Palantir 的前沿部署工程师（原文 forward-deployed engineers）一起改造原有体系。医院高管说：一线临床和运营人员参与设计，工具和流程一起改；系统现在由护理协调员、个案管理员、护士长、影像、排班、行政等角色使用，每个角色看到的界面按角色定制。运维由谁负责、交接怎样做，未披露。 |

**本周判断（教学分析）**：第一，上线是一步步放出去的。用例从 1 个扩展到 12 个以上，2025 年高管还说 C3「在部署的早期阶段」；每扩一步，上线评审都要重新回答一遍。但上线前查了什么、结论怎样下、运行由谁监控、出了问题怎样叫停和回退，公开材料都没有披露。拿第三讲 W09-V03-L02「生产就绪六项：每一项拿什么证据」去对，能对上的公开证据很少，这本身就说明，看到「上线了、救了很多人」，还不等于看到上线评审的证据。第二，监管分类本身就是上线前的一项审查。早先那套工具已经上线、效果也不差，还是因为被认定为医疗器械而停用；医院高管说自建的工具不受「商业产品流程」的约束，这句话只说明换了做法，没有说不受监管，也没有讲医院内部怎样审核。两件事放在一起，能得出的结论是：属于哪一类、要满足哪些要求、出了问题谁负责，要在上线前判断清楚，不是自建就可以跳过审查，这印证了第三讲 W09-V03-L05「出了问题由谁负责：五类治理风险」。在强监管行业，公开材料让我们看到的是监管审查这一环，看不到医院是怎样通过审查的。第三，系统标记、人判断处置。公开的说法里，系统负责持续标记，判断和处置留在医护人员手里；医院按自己的风险与隐私标准给大模型流量分类、打标记，原文说是在已有防护之上再加一层，对得上第四讲 W09-V04-L02「两种护栏；内容护栏为什么只是一层」；敏感数据与大模型处理留在本地，对得上第三讲 W09-V03-L07「环境上：客户环境先验证，变了再验证」。分类以后怎样处理没有披露，属于厂商口径，而且刚开始做。至于警报具体发给谁，只有媒体转述，不作为检查点设置的依据。第四，客户团队接得住。医院团队在 Sepsis Hub 这一个应用上自己设计、部署，一线角色真在用，这印证了第七讲 W09-V07-L03「交棒条件：七项，每项交什么、怎样算交了」：交接看的是责任和能力是不是转过去了。这些是我们的分析，不是医院的说法。

**未披露**：上线前的审核流程与批准人；FDA 认定的具体程序与文件；Sepsis Hub 的上线时间与它和早先工具、AIP 的时间关系（医院口径是「自 2022 年以来」，高管访谈说是用 AIP 自建，两者怎样衔接，公开材料没有说清）；运行监控、告警由谁接、故障怎样处理；运维与交接的分工；各项数字的计算方法、基线和对照。

**迁移到青禾**：可以借鉴三件事：一步步放出去，每扩一步都重新过一遍上线评审；上线前先判断这个应用属于哪一类、要满足哪些要求；交出去以后看客户团队能不能自己改、自己用。青禾的 Agent 不涉及医疗器械监管，但同样要先弄清哪些动作、哪些数据受客户内部规定或外部规定约束。

**不能照搬**：医疗监管和临床责任是这个行业特有的；败血症的数字不能拿来证明「AI 能救命」或「满足了所有合规要求」，计算方法没有披露。医院自建只说到 Sepsis Hub 一个应用，不能说成所有新应用都由医院自建。Palantir 的整体打法、合作的几个阶段留到第十一周。

**不用的说法**

| 说法 | 出处 | 为什么不用 |
| --- | --- | --- |
| 警报不发给床旁护士、发给专职响应团队；系统每 15 分钟给每个患者打一次分；工程师在医院驻扎 18 个月；以前的工具 95% 的警报被忽略 | 一位个人博客作者 2026-06 的文章，作者自己标明是「best guess」 | 不是医院披露。95% 讲的是业界失败的败血症警报工具的共性，不是这家医院的数据；「每 15 分钟」在正文里是作者给别家医院的设计建议 |
| 「按 Palantir 披露的口径」886 条、68% | 专栏第 12 讲 | 直接出处是医院方的书面回应和医院新闻稿，Palantir 客户页没有这两个数 |
| 败血症死亡「减半」；「入院一小时内发现」 | 媒体标题与转述 | 媒体转述有走样，医院原文是「48 小时败血症死亡率下降近 68%」 |
| 被标记的患者一小时内用上抗生素；「自 2022 年 8 月」 | 媒体转述 | 医院自己的材料里没有读到 |
| 本地大模型提速 22 倍、性能提升 7% | Palantir 2026-10 新闻稿 | 没有写基线模型和评测集 |

**数字口径**（都是医院自报，不作论证；如果要提，说「按医院披露」并带截止时间）

| 指标 | 医院公开的数字 | 口径说明 |
| --- | --- | --- |
| 败血症「挽救的生命」 | 569 条（截至 2025-07）；700 条以上（截至 2025-11）；估计 886 条（2026-06 书面回应）；1,000 条以上（2026-10-22 新闻稿，「自 2022 年以来」） | 原文用「instrumental in」「helped」「estimated」，计算方法没有披露 |
| 败血症死亡率 | 早期死亡率下降 68%（2026-06）；48 小时败血症死亡率下降近 68%（2026-10-22） | 指标以 2026-10-22 新闻稿为准，是 48 小时死亡率；基线期、比较对象、统计方法未披露 |
| 败血症住院时长 | 下降 30% | 2024-06 新闻稿已有，属于此前阶段的结果 |
| 患者安置时间、麻醉恢复室滞留 | 减少 83%、下降 28% | 2024-06 新闻稿写在 Foundry 阶段；2025-12 新闻稿归到 Care Progression Navigator 应用，两处归属说法不同；都不能归给后来的 AIP 或大模型 |
| MRI 周转时间 | 改善 30% | 没写年份和基线 |

**出处**

- 医院与 Palantir 联合新闻稿，《Tampa General Hospital Selects Palantir’s AI Software to Power Connected Care Coordination, Extending Long-Term Partnership》，2024-06-05，https://www.tgh.org/news/tgh-press-releases/2024/june/tgh-selects-palantir-ai-software-connected-care-coordination ，2026-11-04 读；合作起点、用例从 1 个到 12 个以上、AIP 计划、参与角色。
- 医院与 Palantir 联合新闻稿，《Tampa General Hospital and Palantir Partner to Improve Patient Care Through Data and Analytics Platform》，2022-12-07，https://prnewswire.com/news-releases/tampa-general-hospital-and-palantir-partner-to-improve-patient-care-through-data-and-analytics-platform-301696415.html ，2026-11-04 读；飓风期间 24 小时内的调度应用。
- Healthcare IT News，《Tampa General's investment in AI-enabled care coordination software saves nearly 600 lives》，2025-07-15，访谈医院执行副总裁兼首席数字与创新官 Scott Arnold。原页打不开，2026-11-04 读的是 2026-09-17 的网页存档：https://web.archive.org/web/20260917012217/https://www.healthcareitnews.com/news/tampa-generals-investment-ai-enabled-care-coordination-software-saves-nearly-600-lives ；C3、FDA 认定后停用、Sepsis Hub 自建、与前沿部署工程师共建、一线参与设计、按角色使用、569 条。
- 医院新闻稿，《Newsweek and Statista Recognize Tampa General Hospital Among the World’s Best Smart Hospitals for 2026》，2025-12-01，https://www.tgh.org/news/tgh-press-releases/2025/december/newsweek-and-statista-recognize-tgh-among-worlds-best-smart-hospitals-2026 ，2026-11-04 读；700 条以上、83% 与 28% 的应用归属。
- 医院新闻稿，《Tampa General Hospital Recognized Among World’s Best Smart Hospitals for 2027 by Newsweek》，2026-10-22。医院官网原页未找到，2026-11-04 读的是转载页：https://lifestyle.middletownlifemagazine.com/story/778538/tampa-general-hospital-recognized-among-worlds-best-smart-hospitals-for-2027-by-newsweek/ ；C3 的现行描述、1,000 条以上、48 小时败血症死亡率。
- Palantir 客户页 Palantir Impact：Tampa General Hospital，https://www.palantir.com/impact/tampa-general-hospital/ ，页面无日期，2026-11-04 读；接入的数据来源；页面所列数字是运营类，没有 886 条或 68%。
- Palantir 新闻稿《Palantir Accelerates Delivery of Sovereign AI to New Wave of Customers》，2026-10-21，2026-11-04 读的是 Nasdaq 转载页：https://www.nasdaq.com/press-release/palantir-accelerates-delivery-sovereign-ai-new-wave-customers-2026-10-21 ；医院用本地大模型按自己的标准给大模型流量分类，7%、22 倍（后两项列为不用）。
- Daily Caller News Foundation，《AI Software Cuts Sepsis Deaths In Half At Florida Hospital》，2026-06-10，https://dailycallernewsfoundation.org/?p=411903 ，2026-11-04 读；医院医学信息学副总裁 Jaimie Weber 的书面回应（886 条、68%、结果归于医护团队）；快速响应团队一句是该文转述 The Times，The Times 原文未读。
