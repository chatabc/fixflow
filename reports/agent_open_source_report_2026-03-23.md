# 开源 Agent 项目调研报告：吸星与吸金双维度

调研日期：2026-03-23

调研方法：GitHub 仓库、项目官网、官方博客/新闻稿、投资方公告、TechCrunch、公开职位页

说明：下面的 GitHub Star 徽章为实时徽章，打开文档时会动态刷新；融资和招聘信号只采用公开可验证信息。

## 一页结论

- 截至 2026 年 3 月，最值得下注的不是“万能总控 Agent”，而是 4 类更容易形成商业闭环的项目：浏览器执行层、工具调用/鉴权层、企业 Agent 平台、agent engineering 平台。
- 真正的“双高项目”有一个共同点：它们都不只卖“智能”，而是卖执行能力、治理能力、协作能力和可观测性。
- 高星不自动等于高收入。像 OpenManus 这种“通用 Agent 替代品”很容易爆星，但商业化强度通常弱于 browser-use、CrewAI、Composio、LangChain 这种基础设施型项目。
- 开源 Agent 公司最稳定的增长公式已经很清楚：`开源获客 + SaaS/Enterprise 变现 + 招聘扩张`。

## 图示：这波最值得看的项目

![browser-use](https://opengraph.githubassets.com/1/browser-use/browser-use)

![CrewAI](https://opengraph.githubassets.com/1/crewAIInc/crewAI)

![LangGraph](https://opengraph.githubassets.com/1/langchain-ai/langgraph)

![OpenManus](https://opengraph.githubassets.com/1/FoundationAgents/OpenManus)

## 吸星 × 吸金象限

| 象限 | 项目 | 结论 |
|---|---|---|
| 右上：高星 + 高商业化 | browser-use、CrewAI、LangGraph/LangChain、Continue、Composio | 最值得深挖，已经证明“开源热度”可以转成融资、产品和招聘扩张 |
| 左上：高星 + 商业待验证 | OpenManus | 社区传播很强，但公开资本化信号明显弱一些 |
| 中上：高星 + 早期商业化 | OpenHands | 产品线完整，融资和招聘已经开始，但规模还在早期爬坡 |
| 右中：商业姿态完整 + 传播次一级 | Sim、Mastra | 新一批平台型项目，商业闭环清楚，值得持续跟踪 |

## 总表

| 项目 | 实时星标 | 赛道 | 高星项目在做什么 | 公开融资/招聘信号 | 结论 |
|---|---|---|---|---|---|
| browser-use | ![Stars](https://img.shields.io/github/stars/browser-use/browser-use?style=flat-square&label=GitHub%20Stars) | Browser Agent / 执行层 | 把网页变成更适合 Agent 执行的动作空间，并向上卖 Cloud、Stealth Browser、Skills API | 2025-03-23 被报道获 `$17M seed`；官方 careers 页面公开招聘 | 目前最像“Agent 执行基础设施”标准层 |
| CrewAI | ![Stars](https://img.shields.io/github/stars/crewAIInc/crewAI?style=flat-square&label=GitHub%20Stars) | 多 Agent 编排 / 企业平台 | 从开源多 Agent 框架走向企业平台，强调协作、治理、云部署和 Enterprise | 2024-10-23 公布总融资 `$18M`；LinkedIn 有公开职位 | “开源框架升级企业平台”的代表案例 |
| LangGraph / LangChain | ![Stars](https://img.shields.io/github/stars/langchain-ai/langgraph?style=flat-square&label=LangGraph%20Stars) | Agent runtime / agent engineering | 开源框架负责开发者入口，LangSmith 卖 observability、eval、deploy、builder | 2025-10-20 公布 `$125M Series B`；官网公开招聘 | 框架层吸金能力最强的样本 |
| Continue | ![Stars](https://img.shields.io/github/stars/continuedev/continue?style=flat-square&label=GitHub%20Stars) | Coding Agent / PR workflow | 从 IDE 助手转向 PR checks、Agent、review inbox 和团队治理 | 2023 年初始融资；2025-02-26 新增 `$3M seed`；官网在招 | 证明 coding agent 的钱不只在 IDE，还在 CI 和治理层 |
| Composio | ![Stars](https://img.shields.io/github/stars/ComposioHQ/composio?style=flat-square&label=GitHub%20Stars) | 工具调用 / 鉴权 / 连接层 | 提供 1000+ 应用连接、鉴权、上下文、沙箱和并行执行 | 2025-07-22 公布累计 `$29M`；官方 hiring 页面覆盖多职能 | 极具基础设施溢价，离企业付费很近 |
| Sim | ![Stars](https://img.shields.io/github/stars/simstudioai/sim?style=flat-square&label=GitHub%20Stars) | 可视化 Agent Workflow | 把 agent workflow 做成 Figma 式画布，叠加协作、自托管、企业安全和 MCP | 2025-11-12 公布 `$7M Series A`；官网有 careers 和 pricing | 低代码 Agent 平台中商业闭环很完整 |
| Mastra | ![Stars](https://img.shields.io/github/stars/mastra-ai/mastra?style=flat-square&label=GitHub%20Stars) | TypeScript Agent Framework + Cloud | 用 TS 框架切入，再往 Cloud、Workflows、Observability 扩张 | 2025-10-08 公布 `$13M seed`；官网有 pricing/careers | TS 生态里值得长期跟踪的新项目 |
| OpenHands | ![Stars](https://img.shields.io/github/stars/All-Hands-AI/OpenHands?style=flat-square&label=GitHub%20Stars) | 开源软件工程 Agent | 提供 CLI、Web GUI、SDK、在线版和 Enterprise 入口 | 2024-09-05 公布 `$5M seed`；公开职位存在 | 高星高质量，但融资规模仍早期 |
| OpenManus | ![Stars](https://img.shields.io/github/stars/FoundationAgents/OpenManus?style=flat-square&label=GitHub%20Stars) | 通用 Agent / Manus 替代 | 把 browser、MCP、在线服务和社区势能打包为通用 Agent 入口 | 有 Sponsors、Hosted Service、Affiliate；未见公开 VC 融资与系统化招聘 | 典型“超强吸星，但资本化路径未完全跑通” |
## 重点项目拆解

### 1. browser-use

![browser-use](https://opengraph.githubassets.com/1/browser-use/browser-use)

- 赛道：浏览器执行层
- 为什么能吸星：问题定义极硬，演示效果强，能直接跑网页任务；这类项目天然适合社交传播。
- 为什么能吸金：离“真实执行”最近，可以自然售卖 Cloud、Stealth Browser、Skills API、企业执行能力。
- 我对它的判断：如果只能选一个“最像 Agent Infra”的标杆项目，我会优先选 browser-use。

公开证据：
- 官方 careers 页面写明“80k+ GitHub stars in just four months”“We recently raised a $17M round”，并列出 Browser Infrastructure、Full-Stack、Founding Engineer 等岗位。
- TechCrunch 在 2025-03-23 报道其获得 `$17M seed`。

### 2. CrewAI

![CrewAI](https://opengraph.githubassets.com/1/crewAIInc/crewAI)

- 赛道：企业 Agent 平台
- 为什么能吸星：多角色协作模型容易理解，开发者上手门槛低，框架传播性好。
- 为什么能吸金：它卖的不是“智能体概念”，而是企业自动化升级版，包括治理、审计、流程控制和云部署。
- 我对它的判断：这是“开源框架如何向企业云转身”的教科书案例。

公开证据：
- Insight Partners 在 2024-10-23 公布 CrewAI 获 `$18M` 总融资并推出 Enterprise。
- TechCrunch 在 2024-10-22 报道其计划扩张团队。
- LinkedIn 可见官方职位，如 Senior Developer Advocate、Customer Success Engineer。

### 3. LangGraph / LangChain

![LangGraph](https://opengraph.githubassets.com/1/langchain-ai/langgraph)

- 赛道：agent engineering 平台
- 为什么能吸星：开发者入口早，生态广，框架心智占领强。
- 为什么能吸金：LangSmith 把最贵的生产环节打包成了产品，包括 tracing、eval、deploy、builder 和团队协作。
- 我对它的判断：如果把 agent 看成软件工程新层，LangChain 是目前最成功的平台化公司。

公开证据：
- 官方博客在 2025-10-20 宣布 `$125M Series B`，并直接写出 “platform for agent engineering”。
- 同一篇官方博客中也写了 “We're hiring”。

### 4. Continue

![Continue](https://opengraph.githubassets.com/1/continuedev/continue)

- 赛道：coding agent / PR workflow
- 为什么能吸星：从 IDE 助手切入非常自然，开发者愿意直接试。
- 为什么能吸金：最关键的转折不是“写得更多”，而是转向 PR review、规则检查、Agent inbox 和团队质量控制。
- 我对它的判断：它在 coding agent 里找到了比“个人补全助手”更稳的付费点。

公开证据：
- 官方博客在 2023-11 公布初始融资。
- TechCrunch 在 2025-02-26 报道新增 `$3M seed`。
- 官网 about-us 页面公开列出多个工程岗位。
### 5. Composio

![Composio](https://opengraph.githubassets.com/1/ComposioHQ/composio)

- 赛道：工具层 / 鉴权层 / 连接层
- 为什么能吸星：开发者天然需要“能接更多系统”的统一层，而且 MCP、多框架兼容非常利于传播。
- 为什么能吸金：鉴权、连接器、上下文会话和沙箱是企业最愿意买的基础设施能力之一。
- 我对它的判断：如果浏览器是执行面，Composio 就是权限面和系统面。

公开证据：
- Composio 官方博客与 PRNewswire 在 2025-07-22 公布累计 `$29M` 融资。
- 官网公开展示 1000+ apps、托管鉴权、sandbox 和 MCP 能力。
- 官方 hiring 页面公开招聘 Product Engineer、Research Engineer、Founding DevRel 等。

### 6. Sim

![Sim](https://opengraph.githubassets.com/1/simstudioai/sim)

- 赛道：可视化 Agent Workflow
- 为什么能吸星：界面展示感强，便于社交传播，开发和非开发用户都能快速理解。
- 为什么能吸金：Pricing、Enterprise、自托管、日志和协作能力都很明确。
- 我对它的判断：它很像“AI 时代的 n8n + Figma”，商业姿态非常完整。

公开证据：
- 官方博客于 2025-11-12 公布 `$7M Series A`，并明确写 “we’re hiring”。
- 官网公开有 pricing、enterprise 和 careers 页面。

### 7. Mastra

![Mastra](https://opengraph.githubassets.com/1/mastra-ai/mastra)

- 赛道：TypeScript Agent Framework + Cloud
- 为什么能吸星：TS 生态需求大，迁移成本低，适合快速滚动出社区。
- 为什么能吸金：Cloud、Observability 和 Workflow 是天然的商业承接层。
- 我对它的判断：它是“框架 + 社区 + 商业平台”三位一体的新秀。

公开证据：
- Mastra 官方博客于 2025-10-08 宣布 `$13M seed`。
- 官网已提供 pricing、cloud、careers。

### 8. OpenHands

![OpenHands](https://opengraph.githubassets.com/1/All-Hands-AI/OpenHands)

- 赛道：开源软件工程 Agent
- 为什么能吸星：软件工程 Agent 是最直观、最容易被传播的场景之一。
- 为什么能吸金：它已经有 CLI、GUI、SDK、在线版、Enterprise，产品线完整。
- 我对它的判断：它的问题不是产品不完整，而是融资量级和组织扩张还处在更早期。

公开证据：
- 官方 press release 于 2024-09-05 宣布 `$5M seed`。
- 公开职位页和 LinkedIn 职位页可见招聘动作。

### 9. OpenManus

![OpenManus](https://opengraph.githubassets.com/1/FoundationAgents/OpenManus)

- 赛道：通用 Agent / 社区势能
- 为什么能吸星：概念强、传播效率高，对 Manus 热度承接明显。
- 为什么能吸金：目前主要是赞助、托管服务、早期访问和联盟计划。
- 我对它的判断：更像流量入口和品牌资产，而不是已经验证的大规模商业机器。

公开证据：
- 官方 sponsors 页面列出多档赞助计划。
- `openmanus.org/about` 与 affiliates 页面展示 Hosted Service 和联盟计划。
- 未检索到公开 VC 融资公告和系统化招聘页面。
## “最新一批”项目观察

这部分项目不一定适合按 VC 创业公司逻辑比较，但非常能代表当下趋势。

| 项目 | 为什么值得看 | 当前更像什么 |
|---|---|---|
| OpenAI Agents SDK | 把 handoffs、guardrails、tracing、realtime 重新打包，说明轻量 agent runtime 正在标准化 | 大厂战略型开源 |
| Google ADK | 把 eval、deploy、MCP、A2A、HITL 合并进同一套开发体验，说明大厂也在收敛到“生产级 Agent SDK” | 大厂生态拉动型项目 |
| mcp-agent | MCP-native，强调 workflow pattern、durable execution、deep research | 协议与运行时机会 |
| Kilo Code | 近几个月在 VS Code coding agent 赛道增长很快 | 开发者工具新秀 |

## 我建议你重点学习的商业模式

| 模式 | 代表项目 | 赚钱方式 | 为什么值得抄 |
|---|---|---|---|
| 开源执行层基础设施 | browser-use、Composio | Cloud、Enterprise、托管执行、鉴权、沙箱、安全、SLA | 离业务动作最近，替换成本高，B 端付费明确 |
| 开源框架升级 agent engineering 平台 | LangChain/LangGraph、Mastra | Observability、eval、deploy、builder、团队协作 | 先吃开发者入口，再收平台税 |
| 开源 coding agent 转向流程治理 | Continue、OpenHands | PR review、代码质量规则、团队控制面板、在线版 | 比单纯“写代码助手”更容易锁住团队预算 |
| 高星社区项目的轻商业化 | OpenManus | 赞助、托管服务、联盟、早期访问 | 风险是容易停留在“流量很大，但公司还不够厚” |

## 最终建议

- 如果你想研究“最像能做成公司的开源 Agent 项目”，优先看：browser-use、CrewAI、Composio、LangGraph/LangChain。
- 如果你想研究“最近一批正在长成平台的新秀”，优先看：Sim、Mastra、Continue。
- 如果你想研究“超级吸星但商业化仍待证明”的样本，优先看：OpenManus；OpenHands 则处于更积极的中间地带。
- 如果你准备自己做，不建议从“万能 Agent”起步，更稳的路径是从执行层、工具层、代码治理层或团队协作层切入，因为这些地方更容易同时拿到社区传播和企业预算。

## 核心来源

- Browser Use Careers: https://browser-use.com/careers
- TechCrunch, 2025-03-23, Browser Use raises $17M: https://techcrunch.com/2025/03/23/browser-use-the-tool-making-it-easier-for-ai-agents-to-navigate-websites-raises-17m/
- OpenHands / All Hands AI $5M press release: https://openhands.dev/blog/press-release-all-hands-announces-5m-to-scale-ai-agent-for-software-development
- OpenHands jobs portal: https://jobs.ashbyhq.com/OpenHands
- All Hands AI Forward Deployed Engineer: https://www.linkedin.com/jobs/view/forward-deployed-engineer-at-all-hands-ai-4265495807
- TechCrunch, 2024-10-22, CrewAI: https://techcrunch.com/2024/10/22/crewai-uses-third-party-models-to-automate-business-tasks/
- Insight Partners, 2024-10-23, CrewAI funding: https://www.insightpartners.com/ideas/crewai-launches-multi-agentic-platform-to-deliver-on-the-promise-of-generative-ai-for-enterprise/
- CrewAI LinkedIn jobs: https://www.linkedin.com/jobs/view/senior-developer-advocate-at-crewai-4372151727
- Continue initial fundraise: https://blog.continue.dev/initial-fundraise/
- TechCrunch, 2025-02-26, Continue $3M seed: https://techcrunch.com/2025/02/26/continue-wants-to-help-developers-create-and-share-custom-ai-coding-assistants/
- Continue about-us / hiring: https://www.continue.dev/about-us
- Continue PR review docs: https://docs.continue.dev/guides/github-pr-review-bot
- Sim $7M Series A: https://www.sim.ai/studio/series-a
- Sim careers: https://www.sim.ai/careers
- Mastra $13M seed: https://mastra.ai/blog/seed-round
- Composio $29M / official blog: https://composio.dev/blog/series-a
- PRNewswire, Composio financing: https://www.prnewswire.com/news-releases/composio-raises-29m-to-solve-ais-learning-problem-building-skills-that-actually-improve-over-time-302510684.html
- Composio hiring: https://composio.dev/hiring/product-engineer
- LangChain $125M Series B: https://blog.langchain.com/series-b/
- LangChain careers: https://www.langchain.com/careers
- OpenManus sponsors: https://openmanus.org/sponsors
- OpenManus about: https://openmanus.org/about
- OpenManus affiliates: https://openmanus.org/affiliates/
