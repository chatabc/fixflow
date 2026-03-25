# 开源 Agent 项目立项建议：做什么、需要哪些工作、我能承担什么

更新日期：2026-03-23

目标：回答一个实际问题——如果现在要做一个类似当前热门开源 Agent 的项目，最值得选什么题材，需要拆哪些工作包，以及哪些部分我可以直接承担。

## 先说结论

如果按“现在开始做、3 个月能做出可演示版本、6-12 个月有机会形成开源影响力和商业化雏形”来判断，我最推荐的方向不是通用 Agent，而是：

**面向研发团队的代码治理 / 安全修复 Agent 平台**

一句话定义：

> 一个能接 GitHub/GitLab、扫描问题、生成修复、跑验证、提交 PR、保留审计轨迹，并支持审批与回滚的开源 Agent。

我推荐这个方向，不是拍脑袋，而是因为最近两个月的公开信号非常集中：

- 2026-03-03，OpenHands 发布 `Vulnerability Fixer`，直接把安全修复做成了开源应用和 reference implementation。
- 2026-02-05，Mastra 发布 `Workspaces`，强调文件访问、命令执行、skills 和审批控制，说明“能安全做事”已经成为核心能力。
- 2026-02-25，browser-use 发布 `BU Agent API & SDK 3.0`，说明执行层正在平台化。
- 2026-02-18，Weaviate 发布 `Agent Skills`，说明“让 Agent 正确使用某个基础设施”本身就是产品机会。
- 2026-02-10，Entire 发布 `Checkpoints` 并拿到 `$60M seed`，说明资本很看重“Agent 时代的版本控制、审计和协作层”。

这几个信号放在一起，结论很清楚：

**今天最有机会跑出来的，不是更聪明的 Agent，而是更可控、更可审计、更贴近真实工作流的 Agent。**
## 为什么我推荐这个题材

### 1. 需求真实，而且 ROI 容易解释

相比“万能办公 Agent”这类泛场景产品，代码治理和安全修复的价值更容易讲清楚：

- 减少漏洞修复时间
- 降低重复 review 成本
- 自动生成 PR 和修复说明
- 让安全、平台、研发团队共享统一工作流

这类项目最容易让用户在第一次体验时就感受到价值。

### 2. 它天然适合开源起步

这类产品可以非常自然地做成开源项目：

- 用 GitHub App / CLI 作为入口
- 用 demo repo 和 benchmark 展示效果
- 用本地运行模式降低试用门槛
- 用云端托管、团队审计、RBAC、历史记录做商业化升级

也就是说，开源版和商业版的边界很容易划清。

### 3. 它符合 2026 年 Agent 的主流演进方向

最近的热门项目都在往这几个方向补：

- workspace / sandbox
- eval / experiments
- approval / RBAC
- audit / checkpoints
- skill injection / tool integrations

而代码治理 Agent 正好天然需要这几块，所以做这个方向，既顺势，又能复用行业最佳实践。

## 我建议的产品定义

### 产品名可以先按这个思路想

- `PatchPilot`
- `PR Guardian`
- `RepoMedic`
- `FixFlow`

### 核心用户

第一阶段：
- 中小研发团队
- 开源维护者
- 安全工程师 / 平台工程师

第二阶段：
- 有大量仓库的企业研发组织
- 需要统一治理与审计能力的平台团队

### MVP 功能

第一版只做这 6 个点就够：

1. 接入 GitHub 仓库
2. 导入 issue / CVE / 扫描结果
3. 调用 Agent 分析问题并生成修复计划
4. 在隔离环境里修改代码并运行测试
5. 自动生成 PR、修复说明和风险摘要
6. 提供人工审批、回滚和审计记录

### 第二阶段功能

- 多仓库批量修复
- PR 质量规则和策略引擎
- 代码库长期记忆
- 自定义 skills / MCP tools
- 评测集、自动回归和成功率看板
- Slack / 飞书通知
- 团队级权限控制
- SaaS 托管版本
## 这个项目需要哪些工作

我把它拆成 8 个工作包。这样最容易落地，也最适合我们一边做一边验证。

### 工作包 1：产品与选题验证

需要做的事：
- 明确第一批目标用户
- 定义 3-5 个最核心的修复场景
- 设计开源版和商业版的边界
- 确定演示路径和 benchmark repo

交付物：
- PRD 初稿
- 用户场景文档
- 竞品对比
- 路线图

### 工作包 2：Agent Runtime 与执行链路

需要做的事：
- 选框架或自建 runtime
- 设计 task planning、tool calling、approval、retry
- 接入 code edit、terminal、test、git、PR tools
- 设计失败恢复与状态记录

交付物：
- Agent loop
- Tool registry
- 状态机 / workflow 定义
- 运行日志

### 工作包 3：隔离执行环境

需要做的事：
- 为每次任务创建独立 workspace
- 执行代码修改、测试、lint
- 控制权限边界和资源限制
- 记录执行轨迹和产物

交付物：
- sandbox runner
- workspace manager
- 审计日志结构

### 工作包 4：GitHub / GitLab 集成

需要做的事：
- OAuth 或 GitHub App
- 拉取 issue / PR / commit 信息
- 自动创建分支和 PR
- 回写评论、状态和结果

交付物：
- 平台接入层
- webhook handler
- PR automation

### 工作包 5：评测与质量体系

需要做的事：
- 建一组标准任务集
- 统计成功率、回归率、误修率
- 比较不同 prompt / tool / model 配置
- 建立回放和失败分析能力

交付物：
- eval dataset
- run report
- 实验看板

### 工作包 6：前端与控制台

需要做的事：
- 任务列表和详情页
- 修复计划和 diff 预览
- 审批与回滚界面
- 成功率与历史记录视图

交付物：
- Web 控制台
- 用户操作流
- Demo 页面

### 工作包 7：开源增长材料

需要做的事：
- README
- 快速开始文档
- 示例仓库
- 演示视频脚本
- benchmark 与项目路线图

交付物：
- 开源仓库首页
- docs
- launch materials

### 工作包 8：商业化准备

需要做的事：
- 定义付费点
- 设计云端版本边界
- 规划团队功能和权限
- 预留日志、计费和组织结构

交付物：
- pricing 假设
- SaaS 架构草图
- 企业版边界说明
## 哪些部分是我能直接做的

下面这些工作，我可以直接帮你完成，而且是从 0 到 1 真正落代码、落文档、落结构的那种。

### 我能直接负责的

- 选题收敛与产品定义
- 竞品调研与路线图整理
- 技术架构设计
- monorepo / repo 初始化
- 后端服务开发
- Agent runtime 与 workflow 实现
- 工具层接入（git、terminal、test、diff、PR）
- GitHub App / webhook / OAuth 基础接入
- 前端控制台开发
- prompt 设计与 tool schema 设计
- eval 数据集与评测脚本
- README、文档、launch 文案
- Docker 化、基础 CI、部署脚本
- 开源仓库结构和首发材料

### 我能辅助你完成的

- 商业化方案设计
- 开源版 / 商业版边界划分
- 用户访谈提纲
- 定价假设
- 官网文案和产品页结构
- 融资材料里的技术与产品部分

### 我不能替你独立完成的

这些需要你本人或你的团队实际推进：

- 真实客户访谈与销售
- 账户、域名、支付、云资源的最终开通和付款
- 法务、隐私、合规决策
- 对外招聘和团队管理
- 企业客户关系与商务谈判
- 需要你个人身份授权的第三方平台申请

## 如果现在就开做，推荐的 4 周版本

### 第 1 周：把最小闭环跑通

目标：
- 建仓库
- 定技术栈
- 做 GitHub App 接入
- 跑通“读 issue -> 生成修复计划 -> 修改本地代码 -> 运行测试”

### 第 2 周：把 PR 自动化做出来

目标：
- 自动创建分支
- 生成 diff
- 自动提交 PR
- 输出风险摘要和修复说明

### 第 3 周：把审批和审计补上

目标：
- 做任务详情页
- 做 approve / reject
- 保留日志、历史和回滚点

### 第 4 周：把 demo 和开源首发材料补齐

目标：
- 做 3 个可复现 demo repo
- 写 README 和 quickstart
- 做 benchmark 和结果图
- 准备首发文案

## 如果你不想做代码治理，还可以做的两个备选题材

### 备选 A：面向中国 SaaS 的 MCP / Skill Hub

一句话：
让主流 coding agents 和办公 agents 更容易接飞书、企业微信、钉钉、Jira、本地知识库、内部 API。

优点：
- 更适合做生态入口
- 变现路径清晰
- 很适合中国团队做差异化

缺点：
- 不如代码治理 Agent 那样容易做出惊艳 demo

### 备选 B：浏览器执行 + 审批的垂直业务 Agent

一句话：
专做一个垂直场景，例如电商运营、线索收集、竞品监控、后台录入。

优点：
- 演示强
- 业务价值容易看见
- 可以直接卖给具体团队

缺点：
- 更偏业务工具，不一定容易形成广义开发者生态

## 我的最终建议

如果你问我“只选一个现在最值得做的题材”，我会选：

**代码治理 / 安全修复 Agent 平台。**

理由很简单：
- 它最符合 2026 年 2-3 月 Agent 项目的最新演进方向。
- 它比通用 Agent 更容易做出稳定演示。
- 它更容易同时拿到开源传播、真实用户价值和商业化路径。
- 最关键的是，这个题材里有很大一部分工作，我现在就能和你一起直接做出来。

## 核心参考

- OpenHands Vulnerability Fixer: https://openhands.dev/blog/20260303-vulnerability-fixer
- Mastra Workspaces: https://mastra.ai/blog/announcing-mastra-workspaces
- Mastra Skills: https://mastra.ai/blog/announcing-mastra-skills
- browser-use changelog: https://browser-use.com/changelog
- Weaviate Agent Skills: https://weaviate.io/blog/weaviate-agent-skills
- Felicis on Entire: https://www.felicis.com/insight/entire-the-worlds-next-developer-platform
- TechCrunch on Entire funding, 2026-02-10: https://techcrunch.com/2026/02/10/former-github-ceo-raises-record-60m-dev-tool-seed-round-at-300m-valuation/
