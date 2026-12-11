<!-- Codex，2026-12-11。同步项目级架构，核对 OA-FUSION-02 封存源码并记录 OA-GCPS-01 拟议架构。 -->
# Observable AI 架构总览

[项目状态](PROJECT_STATUS.md) · [研究路线](RESEARCH_ROADMAP.md) · [研发历史](../README.history.md)

## 当前运行时 · OA-FUSION-02

源码封存于 `2074842a60b47b259ddc1dc0ce74bb74aee4d989`，报告与评测证据随 `e70ba202e42fc6e269402b2396301630ebd5004d` 交付。该架构对应 PR #28 的研究交付分支。 [交付 PR](https://github.com/Judy-Github2003/observable-ai/pull/28) · [起步与交付报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/START_REPORT.md)

```mermaid
flowchart LR
    In["语义 / 数学 / 逻辑 / 代码请求"] --> Cli["纯 Kotlin CLI"]
    In --> Spring["Spring Boot 非 Web 宿主"]
    Cli --> Runtime["共享命令入口与 UnifiedRuntime"]
    Spring --> Runtime
    Spring --> Wiring["DI、模块验证、事件消费者"]
    Runtime --> Goal["CapabilityGoal"]
    Goal --> Network["UnifiedCapabilityNetwork<br/>发现 → 契约绑定 → 执行"]
    Wiring -.-> Network
    Network --> Providers["MechanismProvider"]
    Providers --> Core["语言投影、形式计算、能力组合与诊断"]
    Core --> IR["Typed IR 与解释器"]
    Core --> Registry["SQLite 能力注册与版本固定"]
    Registry --> Event["提交后生命周期事件"]
    Event --> Wiring
    Network --> FDA["FDA 轨迹与证据引用"]
    Core --> FDA
    Network --> Result["结果、理由、证据"]
```

| 层 | 已交付职责 |
| --- | --- |
| 请求与契约 | `UnifiedRuntime` 把外部请求映射为 `CapabilityGoal`。统一契约携带领域、操作、参数、预期输出、作用域和资源预算。Provider 可从已构造的目标派发子目标，例如语言路径把数量转移投影为 `math_binary`，再由形式计算 Provider 执行。 |
| Typed IR 与学习内核 | `CapabilityIr` 以有类型的表达式、签名和可固定的调用表示程序。解释器执行受约束的表达式；校验过的组合可注册到 SQLite。调用与依赖可按能力 ID、版本、内容哈希固定。 |
| 统一能力网络 | `UnifiedCapabilityNetwork` 从 `MechanismProvider` 发现候选，检查类型与声明的语义角色、单位、作用域，绑定并执行兼容项，形成 `CapabilityInvocation` 与证据引用。Provider 是可插拔的实现组件。 |
| FDA | 跟踪候选的发现、拒绝、绑定、执行与产物消费，也为失败诊断提供结构化依据。严格消费需要匹配同次运行的生产者和产物引用。正确率收益或机制因果贡献需要独立对照。 |
| CLI 与 Spring | 纯 Kotlin 核心的 `contract`、`kernel`、`language`、`runtime` 层无 Spring 依赖。CLI 与 Spring 共用运行逻辑。Spring Boot 4.2.0 / Modulith 2.2.0 宿主以非 Web 模式运行，承担 DI、模块边界验证、生命周期事件分发和被动度量。交付验证覆盖 9 个 Provider Bean 与 7 个无环的包级逻辑模块。 |

[统一契约](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/contract/CapabilityContract.kt) · [Typed IR](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/logic/capability/CapabilityIr.kt) · [请求入口](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedRuntime.kt#L109) · [调度器](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/UnifiedCapabilityNetwork.kt) · [Spring 实现报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/SPRING_IMPLEMENTATION.md)

- **组合与版本固定。** A8 验证了两级 `C=A+B → E=C+D`。撤销祖先版本会传递阻断旧子能力，恢复产生的新祖先版本需由后代显式重绑后复用。源码将 `maxRecursionLevel` 设为 **4**，受评估的深度为 **2**。第 3、4 层和通用多分支目标图的实验结果为 `UNKNOWN`。 [封存组合源码](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/MetaComposition.kt#L110) · [A8 组合报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/COMPOSITION_REPORT.md)
- **事件与观测。** SQLite 提交成功后，Spring 通过进程内事件通知发现缓存和 FDA 生命周期审计。A5 验证了提交后消费、重复处理去重和状态重开，崩溃后自动补发的可靠性为 `UNKNOWN`。A7 对比是否输出 `--trace` 文件时的结果，CLI 和 Spring 均为 18/18 一致。关闭文件输出后，调用路径仍构造内部轨迹、解析产物引用并计算相关散列。 [Spring 事件源码](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/spring-app/src/main/kotlin/oa/fusion/observation/ObservationModuleConfiguration.kt) · [内部轨迹源码](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/runtime/src/main/kotlin/oa/fusion/runtime/ExecutionTrace.kt#L17) · [A5/A7 评估报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/EVALUATION_REPORT.md)

## 目标架构 · OA-GCPS-01

**Goal-Conditioned Program Synthesis & Learning-to-Learn**

**状态为 `PROPOSED / TASK PACKAGE PREPARED / NOT EXECUTED`。** 下图记录拟议模块与数据流。OA-FUSION-02 已验证受控组合、目标契约、版本注册与追踪，这些接口为假说提供工程起点。

| 概念 | 关系与拟议职责 |
| --- | --- |
| Function | 有输入、输出和适用条件的基础计算函数。数学、逻辑与代码函数组成可搜索的计算原语。 |
| Class | 对象、概念及其语义表示。Class 为目标和参数提供实体、属性、角色、单位、作用域等解释与约束。这里的 Class 指研究中的表示概念。 |
| Program | 函数组合产生的可执行结构。以 Typed IR 表达求值与依赖，供类型、资源与合同检查及独立验证。 |
| Capability | 通过验证并持久化的程序能力，带版本、内容哈希和证据。已验证的能力可作为后续计算或组合候选。 |
| Goal | 从语义与意图提取的目标条件，包含需要的输出、对象关系、约束和验收条件。当前 `CapabilityGoal` 承载一次调用或子目标，拟议 Goal Compiler 负责构造多领域目标图。 |

```mermaid
flowchart LR
    Request["自然语言任务"] --> Compiler["Goal Compiler<br/>语义与意图识别"]
    ClassModel["Class<br/>对象、概念、约束"] --> Compiler
    Compiler --> Goals["Goal<br/>多领域目标图"]
    Goals --> Policy["ObjectPolicy<br/>选择计算能力"]
    Goals --> Synth["Program Synthesizer"]
    Policy --> Synth
    Lib["Function<br/>数学、逻辑、代码原语"] --> Synth
    Teacher["TeacherAdapter<br/>早期外部候选"] -.-> Synth
    Meta["MetaLearningPolicy<br/>方法、样本、搜索、停止条件"] -.-> Synth
    Synth --> Program["Program<br/>Typed IR 候选"]
    Program --> Verify["Independent Evaluator"]
    Verify --> Active["Capability<br/>验证并持久化"]
    Active --> Policy
    Verify -.-> Meta
    Verify -.-> Policy
    Active --> Execute["受控计算与行动"]
    Student["MiniCPM<br/>长期学生神经执行器 / 行动模块"] --> Execute
```

- Goal Compiler 负责目标理解与分解。Program Synthesizer 根据目标、Class 约束、Function 签名与已有 Capability 搜索可执行 Typed IR。研究方案以 Typed IR 承载候选，并由解释器和合同门禁执行。
- ObjectPolicy 学习为目标选择计算能力。MetaLearningPolicy 学习选择学习方法、样本、搜索策略和停止条件。Independent Evaluator 以独立验收与留出目标核查程序和学习结果。
- MiniCPM 是学生系统长期的神经执行器和行动模块，研究保留其调用。TeacherAdapter 可在早期引入外部模型候选；后续研究检验学生能否内化学习方法，并区分教师提供、学生组合和学生抽象的来源。

下一阶段的实验建议与证据门槛见[研究路线](RESEARCH_ROADMAP.md)。
