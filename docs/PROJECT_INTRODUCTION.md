# Observable AI 项目介绍

更新日期：2026-12-11  
项目仓库：[Judy-Github2003/observable-ai](https://github.com/Judy-Github2003/observable-ai)  
用途：为新加入的研究者、Codex、Gemini 及其他执行代理提供统一的项目背景。本文件是项目介绍，不是开发授权，也不替代各阶段原始实验报告。

## 1. 一句话定位

**Observable AI 是一个研究可观测、显式、可组合学习能力的实验系统。**

项目试图回答：一个系统能否把知识、计算方法和学习策略表示为可检查的对象；能否根据目标组织这些对象，形成新的可执行能力；能否通过独立评价、反例和执行证据修正已有能力，并逐步学会更高效地获得新能力？

它不是单纯的聊天机器人、规则库、Agent 外壳或 Spring 服务，也不预设非神经路线必然优于神经网络。项目研究不同类型的知识、计算和学习机制如何协作，以及它们是否能带来可重复的能力增长。

## 2. 研究起点与长期目标

项目最初从对大型语言模型知识组织方式的疑问出发：

- 能否明确表示概念、实例、属性、关系、来源和适用范围？
- 能否追踪某个答案实际使用了哪些知识与计算？
- 发现错误后，能否只修正相关知识或程序，同时保留其他能力？
- 能否让系统通过有限的基础计算操作形成复杂程序，而不是为每种任务手工编写专用实现？
- 能否让系统学习何时调用什么能力，以及如何选择学习、拟合、搜索和验证方法？

长期目标是建立一个可以持续获得、验证、组合、抽象和修正能力的学习系统。这里的“自举”是待验证的研究目标，不是当前已经实现的性质。

## 3. 当前核心研究假说

### 3.1 可组合计算能力假说

有限但表达能力足够、具有适当正交性的基础计算单元，若配合类型与语义合同、目标约束、程序搜索、独立评价和经验更新，可能形成大量可复用的复合计算能力。

核心研究对象不只是函数数量，而是：

- 函数能表达哪些计算；
- 函数之间哪些连接在结构和语义上合法；
- 哪些组合在具体条件下有效；
- 哪些组合对当前目标有价值；
- 成功程序能否迁移、抽象并降低未来学习成本。

这是一项研究假说。有限函数库不自动保证高效搜索，更不自动保证通用智能。必须分别验证表达能力、搜索能力、泛化能力和学习增益。

### 3.2 学习如何学习

系统最终不只要学习选择哪个函数或能力，还要学习：

- 采用枚举、约束搜索、反例驱动合成还是参数拟合；
- 选择哪些训练样本或主动查询；
- 何时扩大搜索空间或改变表示；
- 何时请求外部教师；
- 如何分配计算预算；
- 何时停止、拒绝或保留多个候选。

早期可以让外部模型提供目标分解、候选程序、样本建议和失败解释；这些输出必须作为不可信候选，经学生自己的检查和独立评估。后续要检验学生能否从这些示范中学到自己的策略，并在教师建议关闭的留出任务上保持效果。

## 4. 核心概念：不要混淆这些对象

| 概念 | 含义 | 当前定位 |
|---|---|---|
| Class | 项目中的语义表示概念：对象、概念、属性、关系、实例、作用域和证据；不等同于 Kotlin 的 class 关键字 | 已有历史研究和部分实现 |
| Function | 具有输入、输出、语义合同、前置条件和成本的基础计算操作 | 已有 Kotlin 函数与 Provider；尚未形成完整、正交的统一原语库 |
| Program | 由函数、参数绑定、控制结构和调用关系组成的可执行计算结构 | 通过受限 Typed IR 表达 |
| Capability | 经验证、带来源、版本、内容哈希和依赖的持久化程序能力 | OA-FUSION-02 已有受控实现 |
| Goal | 当前要完成的目标，包括输入、预期输出、约束和预算 | 已有受限 CapabilityGoal |
| GoalGraph | 复杂目标的多领域子目标及依赖关系图 | 拟议扩展，通用 Goal Compiler 尚未实现 |
| Composition Relation | 函数、端口、程序或能力之间的兼容、依赖、转换、控制、证据等关系 | 目前主要有合同和父能力依赖；独立可学习关系对象尚未实现 |
| ObjectPolicy | 根据目标和上下文选择函数、能力或程序的策略 | 研究方向；现有 X09 有限反馈实验 |
| MetaLearningPolicy | 选择学习方法、样本、搜索策略、预算和停止条件的策略 | 研究方向；尚未证明可迁移的学习效率收益 |
| TeacherAdapter | 外部教师提供目标分解、程序候选或学习建议的接口 | OA-GCPS-01 任务方案拟议，尚未交付 |
| Independent Evaluator | 与学生搜索和教师建议分离的独立评价器，管理金标和留出任务 | 历史实验已有独立评估设施 |

### 4.1 重要区分

- 程序类型回答“数据结构能否传递、计算能否执行”；语义合同回答“数据代表什么、单位和作用域是什么”。
- 函数是计算单元；程序是函数组织起来的结构；Capability 是通过验证并持久化的程序。
- 发现一个合法组合不等于组合正确；执行成功不等于留出泛化；保存一个程序不等于学习效率提高。
- “关系被调用”“产物被下游真正消费”“干预后结果发生变化”“机制具有因果贡献”是不同证据层级。

## 5. 已交付的工程基线

### 5.1 OA-FUSION-02：当前最新研发基线

- GitHub：[Draft PR #28](https://github.com/Judy-Github2003/observable-ai/pull/28)
- 分支：gemini/oa-fusion-02
- 最终交付提交：e70ba202e42fc6e269402b2396301630ebd5004d
- 封存源码提交：2074842a60b47b259ddc1dc0ce74bb74aee4d989
- 结果包：[OA-FUSION-02 Release](https://github.com/Judy-Github2003/observable-ai/releases/tag/oa-fusion-02-2026-12-04)

主要交付证据：

- 统一能力网络、Provider 发现、合同绑定和调度。
- 9 个 Spring MechanismProvider Bean。
- 7 个通过 Modulith 无环验证的逻辑模块。
- 纯 Kotlin 核心模块保持无 Spring 依赖；CLI 与 Spring 宿主共享核心运行逻辑。
- 37/37 单元测试通过。
- A1–A8 独立评估全部 PASS。
- CLI / Spring 在18个对照请求上的状态、值和原因一致。
- 已验证两级组合：C=A+B，E=C+D。
- 已验证父能力版本固定、祖先撤销传播、恢复后旧版本不静默升级、显式重绑和跨进程复用。

这些是受控实验和特定任务族的证据，不代表开放式程序合成或任意深度组合已经实现。

### 5.2 OA-META-LEARNING-01

- [Draft PR #27](https://github.com/Judy-Github2003/observable-ai/pull/27)
- 只教学 A、B 后，系统在普通入口自主组合成功16/16；同合同新目标8/8。
- X09 固定、随机、全局反馈、上下文反馈分别8/16、6/16、8/16、8/16。反馈组候选数较少，但准确率没有超过最佳固定策略；训练成本也必须计入。
- X11 建立诊断证据到受限规划的链路，但尚未执行诊断驱动的训练、修订和留出收益评估。

### 5.3 OA-ABLATION-01

- [Draft PR #26](https://github.com/Judy-Github2003/observable-ai/pull/26)
- 复核62项历史机制，完成24个先导配置。
- 研究区分了配置总效应、串行依赖、实际消费和独立协同。
- X01 有配置交互证据；X04 支持特定串行依赖；IOC 有受控贡献证据；PG 新面板存在夹具预算失配；DMRV 和学习策略仍有识别边界。

### 5.4 更早研究

- [PR #22：GSC / FDA 相关研究](https://github.com/Judy-Github2003/observable-ai/pull/22)
- [PR #23：OA-FUSION-01](https://github.com/Judy-Github2003/observable-ai/pull/23)
- [PR #24：OA-FUSION-01R](https://github.com/Judy-Github2003/observable-ai/pull/24)
- [PR #25：OA-OBSERVATION-01](https://github.com/Judy-Github2003/observable-ai/pull/25)

完整阶段和固定证据入口见 [研发历史](../README.history.md) 与 [项目状态](PROJECT_STATUS.md)。

## 6. 当前架构：已实现与未实现必须分开

### 6.1 已实现的 OA-FUSION-02 路径

请求进入纯 Kotlin CLI 或 Spring Boot 非 Web 宿主，形成受限 CapabilityGoal；UnifiedCapabilityNetwork 发现 Provider，检查合同、绑定参数并调度；Typed IR 和解释器执行受约束程序；能力注册表记录版本、内容哈希和父依赖；FDA 记录发现、拒绝、执行及证据引用。

Spring 主要承担依赖注入、模块边界验证和进程内生命周期事件；纯 Kotlin 内核负责计算和能力语义。Spring 不替代自研的 IOC 推导机制，也不负责决定系统学什么。

关键源码入口：

- [CapabilityContract.kt](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/contract/CapabilityContract.kt)
- [CapabilityComposer.kt](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/logic/capability/CapabilityComposer.kt)
- [MetaComposition.kt](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/MetaComposition.kt)
- [UnifiedCapabilityNetwork.kt](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedCapabilityNetwork.kt)
- [UnifiedRuntime.kt](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedRuntime.kt)

### 6.2 目前尚未实现或尚未验证

- 通用自然语言到多领域 GoalGraph 的 Goal Compiler。
- 开放式、任意结构的程序合成。
- 任意深度、多分支 DAG 的自主组合。源码递归上限为4，A8 实验实际验证深度为2。
- 将 Composition Relation 作为独立、可学习、可版本化的一等知识对象。
- 普通图、超图或其他关系表示的最终选择。
- 通过反例和干预稳定学习关系适用条件。
- 从多个程序中自主抽象出可迁移的通用模板。
- 在未见任务上证明 ObjectPolicy 或 MetaLearningPolicy 优于固定策略。
- 诊断信息真正驱动学习修订并提高独立留出成绩。
- 外部教师方法已被学生内化的证据。

## 7. 当前理论前沿：组合关系学习

最近的理论讨论把研究对象从“函数如何组合”推进到“函数之间的关系如何被表示和学习”。

暂时区分以下五个层次：

1. **结构兼容**：端口、类型和数据结构是否允许连接。
2. **语义兼容**：数据意义、单位、角色和作用域是否相容。
3. **条件有效性**：在当前状态和前置条件下，组合是否正确。
4. **目标价值**：该组合是否有助于当前 Goal。
5. **策略偏好**：在多个合法候选中，当前优先尝试哪个。

这些层次不能压缩成一个权重。策略分数只能排序候选，不能代替正确性判定。

关系可能包括数据依赖、控制依赖、状态依赖、证据依赖、并行互补、转换、冲突和冗余。多个函数可能共同提供一个计算所需的输入，因此普通有向图是否足够、是否需要有向超图，仍是待研究问题。

一个可能的研究模型是：

- 潜在组合网络：记录结构和语义上可能成立的关系。
- 目标激活网络：根据当前 Goal、上下文、证据和预算，选择实际探索的关系。

关系本身也需要状态，例如 UNKNOWN、CONDITIONAL、VALID、INVALID、AMBIGUOUS、REVOKED。一次失败不能自动证明关系在所有条件下都无效。

**图数据库尚未决定，也不是当前前置条件。** 先研究关系模型和查询模式；现有 SQLite 持久化加内存图结构可能足以支持早期实验。只有测得多跳查询、关系规模、并发或图算法成为实际瓶颈后，再比较图数据库。

## 8. 下一阶段研究方向，而非已批准开发

OA-GCPS-01：Goal-Conditioned Program Synthesis & Learning-to-Learn 的任务包已准备，但状态为：

**PROPOSED / TASK PACKAGE PREPARED / NOT EXECUTED**

后续研究可能包括：

1. 盘点正交计算原语，定义 Function 与端口合同。
2. 研究 Goal / GoalGraph 的多领域表示和受控目标编译。
3. 复用 Typed IR，研究目标驱动程序合成、候选排序和反例驱动修订。
4. 研究 Composition Relation 的发现、条件验证、负知识和抽象。
5. 区分 ObjectPolicy 与 MetaLearningPolicy。
6. 早期允许外部教师提供候选，学生独立验证；随后在教师关闭的留出任务上测试策略内化。
7. 比较固定、随机、约束搜索、经验引导和学习策略的准确率、样本成本、候选成本及迁移能力。
8. 研究何为真正的新能力：功能增益、结构增益、效率增益和泛化增益。

当前应先继续理论推导和小规模可证伪研究，不因本文件存在就自动启动开发。

## 9. 长期架构原则

- **数学、逻辑、代码**是核心计算基础；**语义、Class 与意图识别**负责解释现实问题并形成目标。
- Function、Class、Program、Capability、Goal、Relation、Policy 是不同概念，不要混为一个“机制”。
- 搜索与学习分开：找到正确程序是搜索成功；跨任务复用并降低未来学习成本才是更强的学习证据。
- 保留显式知识、程序、关系和策略的来源、版本、证据与撤销能力。
- 先使用受限 Typed IR；禁止把任意生成的 Kotlin 源码直接放入学生执行链。
- 外部教师输出是不可信候选；教师与独立评估器必须分离。
- MiniCPM 长期作为学生系统的神经执行器和行动模块，不以消除其调用为目标。
- 纯 Kotlin 内核保持可独立运行；Spring 是宿主和工程设施，不应成为计算语义的硬依赖。
- 不把函数数量、机制数量、递归深度、日志行数或代码量直接当作智能进步。

## 10. 证据和研究纪律

每项结论都应区分：

1. 源码存在或接口已接入；
2. 普通入口真实调用；
3. 产物被后续计算严格消费；
4. 受控干预证明对结果有贡献；
5. 独立留出任务证明泛化；
6. 匹配总成本的对照证明学习效率改善。

同时保留负结果、未知结果、失败和不可识别情况。训练样本、开发样本和留出样本必须隔离；教师不得获得隐藏答案；策略更新不得读取留出标签。

“日志出现”不等于“计算消费”，“执行成功”不等于“泛化”，“候选减少”不等于“总成本下降”，“程序数量增加”不等于“新能力增加”。

## 11. 新接手者的 GitHub 阅读顺序

本仓库的最新研发代码和最新项目文档位于不同的开放 Draft PR，均未合并：

- **代码基线**：[PR #28](https://github.com/Judy-Github2003/observable-ai/pull/28)，分支 gemini/oa-fusion-02，提交 e70ba202e42fc6e269402b2396301630ebd5004d。
- **项目文档**：[PR #29](https://github.com/Judy-Github2003/observable-ai/pull/29)，分支 docs/project-record-sync-2026-12-11；该分支包含本项目介绍及项目状态、架构、路线和决策文档。
- **历史证据**：依次查看 PR #26、#27、#28 的固定报告和原始评估材料。

建议阅读顺序：

1. 本文件：项目目标、概念、现状和研究边界。
2. [项目状态](PROJECT_STATUS.md)：已完成成果、准确数字、PR 依赖和资产。
3. [架构总览](ARCHITECTURE_OVERVIEW.md)：实际源码调用链与拟议架构的区别。
4. [研究路线图](RESEARCH_ROADMAP.md)：近期、中期、长期研究。
5. [研究决策](RESEARCH_DECISIONS.md)：为何采用当前设计及尚待验证的假说。
6. [研发历史](../README.history.md)：阶段时间线。
7. PR #28 固定源码提交及其 START_REPORT、SPRING_IMPLEMENTATION、COMPOSITION_REPORT、EVALUATION_REPORT。
8. PR #27、#26 的原始研究报告和逐项证据。

不要把 PR #29 的文档分支当作最新代码分支，也不要把 PR #28 的代码分支当作已经包含 PR #29 的最新文档。

## 12. 新机器与新执行代理的注意事项

- 先检查仓库、分支、worktree 和未提交状态，不得覆盖现有工作。
- 用户近期清理过本机 build 目录中的临时构建与测试中间产物。不要假设旧 JAR、日志、Gradle 缓存或专用用户目录仍然存在；正式结果包和制品以 GitHub Release 为准。
- 不要删除历史 SQLite、冻结结果包、Research Console 状态或其他 worktree。
- Research Console 授权属于具体任务和具体环境。新任务必须重新 preflight；本文件和历史授权均不构成新任务执行许可。
- 用户当前要求先恢复上下文和继续理论讨论。没有明确新任务授权前，不要启动 OA-GCPS-01，不要部署图数据库，不要改造运行时或批量增加函数。
- Codex、Gemini 和 ChatGPT 的职责由科研负责人另行安排；执行代理不得自行扩大权限或合并 PR。

相关导航：[README](../README.md) · [项目状态](PROJECT_STATUS.md) · [架构总览](ARCHITECTURE_OVERVIEW.md) · [研究路线](RESEARCH_ROADMAP.md) · [研究决策](RESEARCH_DECISIONS.md)
