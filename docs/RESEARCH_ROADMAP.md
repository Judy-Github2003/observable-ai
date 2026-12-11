<!-- Codex，2026-12-11。同步近期研究路线、阶段证据和拟议评测边界。 -->
# Observable AI 研究路线图

更新于 2026-12-11。长期研究目标是让系统获取和更新知识、计算方法及学习策略，并能追踪来源、执行、干预和验证结果。语义、逻辑、数学和代码是主研究域。参见 [长期研究方向](RESEARCH-NORTH-STAR.md) 和 [项目状态](PROJECT_STATUS.md)。

## 现有证据如何约束下一阶段

| 已交付研究 | 支持的方向 | 需要追加的证据 |
|---|---|---|
| OA-ABLATION-01 | 以有界、匹配的配置对照分析现有机制，记录候选成本和下游消费 | 将配置总效应、串行依赖与局部协同分别检验。使用多档训练剂量估计学习效率。[先导报告](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/START_REPORT.md) |
| OA-META-LEARNING-01 | 同合同能力组合，新目的调用，反馈减少评估候选，诊断证据传给规划 | 合同外迁移、包含反馈训练的总成本，以及有实际修订和重新评估的诊断对照。[Meta-learning 报告](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/START_REPORT.md) |
| OA-FUSION-02 | CLI 与 Spring 共享能力调度，版本化能力可作为二级组合的父项 | 更广的目标和组合图，开放输入下的合同推导，以及可重复的独立评估。[Fusion 报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/START_REPORT.md) |

## OA-GCPS-01

**Goal-Conditioned Program Synthesis & Learning-to-Learn**

**PROPOSED / TASK PACKAGE PREPARED / NOT EXECUTED**

Gemini 研发任务包已经准备，依据是研究负责人的 2026-12-11 确认。可公开追溯的包路径与 SHA-256 为 `UNKNOWN`。本页记录拟议设计，执行由后续研究授权决定。

1. **目标理解。** 用 Class 表示对象、概念和关系，由语义及意图识别提供约束。Goal Compiler 将问题编译为多领域目标图，明确类型、角色、单位、作用域、依赖和完成条件。
2. **程序合成。** Function 提供基本运算和逻辑，Program Synthesizer 在给定预算内搜索由 Function 和已验证 Capability 构成的 Typed IR 程序。Independent Evaluator 比对独立预言机、反例和留出数据。通过验证的 Program 可持久化为带版本与来源的 Capability。
3. **学习与行动。** ObjectPolicy 学习选择计算能力。MetaLearningPolicy 学习选择学习方法、样本、搜索策略和停止条件。TeacherAdapter 在早期提供候选、样本或反馈，候选走同一验证流程。MiniCPM 长期承担学生系统的神经执行与行动功能，调用仍依据任务需要。

当前能力合同、Provider、Typed IR、FDA 与目标架构的对应关系见 [架构总览](ARCHITECTURE_OVERVIEW.md)。

## 近期、中期与长期

| 范围 | 目标与验证方式 |
|---|---|
| 近期，供审核 | 核定 GCPS 任务包和目标合同。若获得执行授权，先用数学、逻辑、代码的有界任务验证结构化目标、合成、执行、独立判分和能力回收。将开放问题的语义解析质量与给定正确目标时的合成质量分别计分。 |
| 中期 | 验证持久化组合能力的抽象与迁移。对同合同新目标、合同变化、同型异义干扰分别报告结果。固定功能库、观测和预算对比固定策略、反馈策略，以及有无诊断的修订流程，记录正确率、弃权、候选、训练与执行成本。 |
| 长期 | 研究学生如何选择工具、搜索方法和学习操作，逐步内化外部教师提供的方法。通过留出任务、源断开对照、旧能力回归和独立评估衡量内化程度。MiniCPM 继续承担神经执行与行动职责。 |

下一次研究决策应以科研负责人对任务包、实施边界和评测协议的审核为依据。历史协议、理论决策及未决问题见 [研究决策记录](RESEARCH_DECISIONS.md) 和 [早期研究提案](RESEARCH-PROPOSALS.md)。
