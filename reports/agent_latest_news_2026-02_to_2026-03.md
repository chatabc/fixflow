# 2026 年 2-3 月开源 Agent 最新资讯报告

更新日期：2026-03-23

时间范围：仅覆盖 `2026-02-01` 到 `2026-03-23` 的新发布、新开源项目、重要产品动作、融资与招聘信号。

方法：优先采用官方博客、官方产品页、官方招聘页；融资与重大公司动态在官方未完整披露时，用 TechCrunch 或投资方公告补充。

## 先看结论

- 这两个月最值得关注的，不是又出现了很多全新“万能 Agent”，而是老牌高热项目开始快速补齐生产能力：`workspace`、`sandbox`、`eval/experiments`、`RBAC`、`observability`、`tool approval`。
- 真正有“新东西”的代表项目包括：`Mastra`、`browser-use`、`OpenHands`、`Weaviate Agent Skills`、`Entire Checkpoints`。
- 如果从商业价值看，2026 年 2-3 月最强的信号不是 repo 星标，而是“谁开始把 Agent 变成企业可用系统”：可控执行、权限治理、长期记忆、评测、审计。
- 如果从资本和组织化能力看，这两个月最强的消息是 `Entire` 以开源 Checkpoints 切入，拿到 `$60M seed`；其次是已经明确在扩张的 `browser-use`、`Mastra`、`OpenHands`、`Weaviate`。

## 一览表

| 日期 | 项目 | 最新动作 | 为什么重要 | 吸金/用人信号 |
|---|---|---|---|---|
| 2026-02-04 | Mastra | 发布 `@mastra/core@1.2.0`，主打 Observational Memory 与 skills 流程改进 | 说明长上下文与长期记忆正在成为 Agent 框架竞争点 | [Mastra 在招](https://mastra.ai/careers) |
| 2026-02-05 | Mastra Skills | 发布结构化 skills 能力 | coding agent 的“领域知识注入”开始产品化、标准化 | 同上 |
| 2026-02-05 | Mastra Workspaces | 发布可控文件系统、命令执行、search、skills 的 workspace 模型 | 这是 Agent 从“会聊”到“能做事”的关键跃迁 | 同上 |
| 2026-02-09 | Mastra | 正式发布 Observational Memory | 针对 context rot 和 token 浪费，直接面向长时运行 Agent | 同上 |
| 2026-02-10 | Entire / Checkpoints | Thomas Dohmke 新公司发布开源 Checkpoints，并同步披露融资 | “Agent 时代的版本控制/审计层”成为独立创业方向 | [TechCrunch 报道 $60M seed](https://techcrunch.com/2026/02/10/former-github-ceo-raises-record-60m-dev-tool-seed-round-at-300m-valuation/) |
| 2026-02-18 | Weaviate Agent Skills | 发布面向 Claude Code、Cursor、GitHub Copilot 的开源 skill 库 | 专用基础设施厂商开始直接为 coding agents 做适配层 | [Weaviate hiring](https://weaviate.io/company/careers) |
| 2026-02-24 | Mastra Code | 发布开源 TUI coding agent | 直接进入 Claude Code / Codex / Cline 一线战场 | [Mastra 在招](https://mastra.ai/careers) |
| 2026-02-25 | browser-use | 发布 `BU Agent API & SDK 3.0` | 浏览器 Agent 正从自动化工具升级成完整 Agent 平台 | [Browser Use Careers](https://browser-use.com/careers) |
| 2026-03-03 | OpenHands Vulnerability Fixer | 发布开源漏洞修复应用与 reference implementation | 这是非常接近企业付费场景的 Agent 应用 | [OpenHands Jobs](https://jobs.ashbyhq.com/OpenHands) |
| 2026-03-03 | Mastra Experiments | 在 Studio 中加入实验评测能力 | eval/experiments 正成为 Agent 平台标配 | [Mastra 在招](https://mastra.ai/careers) |
| 2026-03-04 | Mastra 1.9.0 | 加强 workspace/sandbox、Auth + RBAC、workflow introspection | 明确朝企业级 agent engineering 平台演进 | 同上 |
| 2026-03-11 | Mastra Remote Sandboxes | 发布远程隔离执行能力 | 进一步补齐生产安全和隔离执行能力 | 同上 |
## 图示

![Mastra](https://opengraph.githubassets.com/1/mastra-ai/mastra)

![browser-use](https://opengraph.githubassets.com/1/browser-use/browser-use)

![OpenHands](https://opengraph.githubassets.com/1/All-Hands-AI/OpenHands)

![Weaviate Agent Skills](https://opengraph.githubassets.com/1/weaviate/agent-skills)

## 重点解读

### 1. Mastra：2 月到 3 月最密集、最有产品方向感的更新者

如果只看 2026 年 2-3 月，`Mastra` 是更新最密集、路线最清晰的项目之一。它不是只发一个新 repo，而是在短时间内连续补齐了 Agent 真正上生产要用到的几块：`skills`、`workspaces`、`observational memory`、`experiments`、`RBAC`、`remote sandboxes`。

这很重要，因为它说明 2026 年的竞争焦点已经不是“谁能多调几个模型”，而是“谁能给 Agent 提供一个真正可控、可观测、可隔离的运行环境”。

我对 Mastra 的判断：
- 它在 2-3 月的动作不像普通框架维护，更像平台化推进。
- 它的路线不是只服务 demo，而是明显朝 `agent engineering platform` 方向走。
- 如果你想研究 2026 年上半年最值得跟的开源 Agent 新动态，Mastra 一定在第一梯队。

相关链接：
- [Announcing Mastra Skills](https://mastra.ai/blog/announcing-mastra-skills)
- [Announcing Mastra Workspaces](https://mastra.ai/blog/announcing-mastra-workspaces)
- [Announcing Mastra Code](https://mastra.ai/blog/announcing-mastra-code)
- [Announcing Observational Memory](https://mastra.ai/blog/introducing-observational-memory)
- [Mastra Experiments in Studio](https://mastra.ai/blog/mastra-experiments)
- [Mastra 1.9.0 changelog](https://mastra.ai/blog/changelog-2026-03-04)
- [Mastra seed round](https://mastra.ai/blog/seed-round)
- [Mastra careers](https://mastra.ai/careers)

### 2. browser-use：浏览器 Agent 正在从热门项目升级成平台

`browser-use` 在 2026-02-25 发布 `BU Agent API & SDK 3.0`，这是一个很值得留意的信号。它说明 browser-use 已经不满足于“让模型点网页”，而是在把浏览器执行能力封装成更标准的平台接口。

如果结合它已经公开的融资和招聘动作来看，这更像是在抢“浏览器 Agent 基础设施层”的位置。

我对 browser-use 的判断：
- 它的最新动作不是小修小补，而是平台化抽象。
- 只要 Browser Agent 还是高需求场景，它的商业价值就非常靠前。
- 2026 年 2-3 月，它仍然是最值得跟的基础设施项目之一。

相关链接：
- [browser-use changelog](https://browser-use.com/changelog)
- [Browser Use Careers](https://browser-use.com/careers)
- [TechCrunch: Browser Use raises $17M](https://techcrunch.com/2025/03/23/browser-use-the-tool-making-it-easier-for-ai-agents-to-navigate-websites-raises-17m/)

### 3. OpenHands：从“AI 工程师”继续走向企业真实场景

`OpenHands` 在 2026-03-03 发布了 `Vulnerability Fixer`。这类项目很值得重视，因为它已经不是泛化的“帮我写代码”，而是一个企业会真实采购的场景：自动发现并修复漏洞。

这说明开源软件工程 Agent 的竞争，也在从通用助手慢慢转向“可直接衡量 ROI 的垂直应用”。

我对 OpenHands 的判断：
- 它在 2026 年 3 月的动作更像“产品化深入”，不是单纯涨星。
- 如果它能继续沿着安全修复、代码治理、PR 自动化这些场景推进，商业转化会更清晰。

相关链接：
- [OpenHands Vulnerability Fixer](https://openhands.dev/blog/20260303-vulnerability-fixer)
- [OpenHands main repo](https://github.com/All-Hands-AI/OpenHands)
- [OpenHands jobs](https://jobs.ashbyhq.com/OpenHands)
- [OpenHands $5M press release](https://openhands.dev/blog/press-release-all-hands-announces-5m-to-scale-ai-agent-for-software-development)

### 4. Weaviate Agent Skills：基础设施公司开始为 coding agents 直接做“技能层”

`Weaviate Agent Skills` 在 2026-02-18 的动作很有代表性。它不是做一个通用 Agent，而是为 Claude Code、Cursor、GitHub Copilot 提供开源技能库，教这些 coding agents 如何正确调用 Weaviate。

这个方向代表了另一种很现实的机会：不是自己做 Agent，而是做“让 Agent 正确使用你的产品”的适配层。

我对它的判断：
- 这条线很适合基础设施公司复制。
- 它不会像通用 Agent 那样爆星，但很容易带来真实产品使用量。
- 从商业上看，这种“agent-ready integration”在 2026 年会越来越常见。

相关链接：
- [Weaviate Agent Skills blog](https://weaviate.io/blog/weaviate-agent-skills)
- [Weaviate careers](https://weaviate.io/company/careers)
- [Weaviate Agent Skills repo](https://github.com/weaviate/agent-skills)

### 5. Entire / Checkpoints：2026 年 2 月最强的资本信号

`Entire` 最值得看的地方有两个：
- 它不是做聊天 Agent，而是切进“agent 时代的开发平台和版本控制层”。
- 它在发布开源 `Checkpoints` 的同时，就拿到了非常夸张的融资规模。

这说明资本在 2026 年依然非常愿意投“Agent 软件基础设施”，尤其是那些卡住协作、审计、版本和工作流的新底层。

我对 Entire 的判断：
- 它更像下一代开发平台的押注，而不是普通 Agent demo 公司。
- 哪怕它短期没有最高星，它的融资信号也足够说明方向价值。

相关链接：
- [Felicis on Entire](https://www.felicis.com/insight/entire-the-worlds-next-developer-platform)
- [TechCrunch: record $60M seed round](https://techcrunch.com/2026/02/10/former-github-ceo-raises-record-60m-dev-tool-seed-round-at-300m-valuation/)
## 2026 年 2-3 月的共同趋势

### 趋势 1：Agent 不再只比“会不会推理”，而是在比“能不能安全执行”

2-3 月最密集的更新，几乎都和执行环境有关：
- workspaces
- sandboxes
- browser execution
- tool approval
- RBAC
- auditability

这说明市场已经默认“模型会做事”不是最大问题，真正的问题是“怎么让它稳定、可控、可追责地做事”。

### 趋势 2：coding agent 进入第二阶段

2-3 月的几个信号都说明 coding agent 正从“写代码助手”进化到：
- 长时记忆
- repo 级治理
- 漏洞修复
- skills 注入
- PR / review / 安全自动化

所以现在再看 coding agent，不能只看 IDE 体验，要看它有没有工作流、治理和审计层。

### 趋势 3：商业化开始往“专门的 Agent 适配层”扩散

Weaviate Agent Skills 这类项目说明，越来越多基础设施公司不会自己造一个总控 Agent，而是让主流 Agent 更好地使用它们的产品。这个方向不一定最吸星，但很适合吸金。

### 趋势 4：资本更愿意投“Agent 软件基础设施”而不是泛化 demo

Entire 的大额 seed，browser-use 的融资与扩张，Mastra 的平台化推进，都指向同一件事：资本更青睐那些能成为软件新基础设施的项目，而不是一次性热点 demo。

## 我建议你重点跟踪的对象

### 如果你最关心“最新、最值得跟”的开源项目动态

优先级建议：
1. Mastra
2. browser-use
3. OpenHands
4. Weaviate Agent Skills
5. Entire / Checkpoints

### 如果你最关心“哪些项目在 2026 年更容易吸金”

优先级建议：
1. Entire / Checkpoints
2. browser-use
3. Mastra
4. OpenHands
5. Weaviate Agent Skills

### 如果你最关心“哪些方向适合自己做”

我会优先考虑这 4 条：
- Browser / Computer Use 的执行层
- Coding agent 的治理层与安全层
- Agent-ready 的工具/技能/鉴权接入层
- 可观测、可评测、可隔离的 agent engineering 平台

## 核心来源

- Mastra Skills: https://mastra.ai/blog/announcing-mastra-skills
- Mastra Workspaces: https://mastra.ai/blog/announcing-mastra-workspaces
- Mastra Code: https://mastra.ai/blog/announcing-mastra-code
- Mastra Observational Memory: https://mastra.ai/blog/introducing-observational-memory
- Mastra Experiments: https://mastra.ai/blog/mastra-experiments
- Mastra 1.9.0 changelog: https://mastra.ai/blog/changelog-2026-03-04
- Mastra careers: https://mastra.ai/careers
- Mastra seed round: https://mastra.ai/blog/seed-round
- browser-use changelog: https://browser-use.com/changelog
- Browser Use Careers: https://browser-use.com/careers
- TechCrunch on Browser Use funding: https://techcrunch.com/2025/03/23/browser-use-the-tool-making-it-easier-for-ai-agents-to-navigate-websites-raises-17m/
- OpenHands Vulnerability Fixer: https://openhands.dev/blog/20260303-vulnerability-fixer
- OpenHands repo: https://github.com/All-Hands-AI/OpenHands
- OpenHands jobs: https://jobs.ashbyhq.com/OpenHands
- OpenHands $5M announcement: https://openhands.dev/blog/press-release-all-hands-announces-5m-to-scale-ai-agent-for-software-development
- Weaviate Agent Skills: https://weaviate.io/blog/weaviate-agent-skills
- Weaviate careers: https://weaviate.io/company/careers
- Weaviate Agent Skills repo: https://github.com/weaviate/agent-skills
- Felicis on Entire: https://www.felicis.com/insight/entire-the-worlds-next-developer-platform
- TechCrunch on Entire funding: https://techcrunch.com/2026/02/10/former-github-ceo-raises-record-60m-dev-tool-seed-round-at-300m-valuation/

## 备注

这份报告故意只覆盖 `2026-02-01` 到 `2026-03-23` 的最新动作，所以没有把 2025 年那些更成熟的融资和高星项目完整重写一遍。它适合作为你现有总报告的“最新资讯补充版”。
