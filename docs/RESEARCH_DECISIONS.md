<!-- Codex，2026-12-11。记录理论决策、证据边界及跨阶段调整。 -->
# Observable AI 研究决策

更新于 2026-12-11。早期 E3 讨论和提案保留在 [研究讨论记录](RESEARCH-DISCUSSIONS.md)、[研究提案](RESEARCH-PROPOSALS.md) 和 [长期研究方向](RESEARCH-NORTH-STAR.md)。

## 已确定的设计决策

| 决策 | 理由 |
|---|---|
| MiniCPM 长期作为学生系统的神经执行器和行动模块 | 显式计算与神经执行均可为学生系统提供能力。研究考察职责、来源和贡献，MiniCPM 的调用按任务需要保留。 |
| 初期允许外部模型提供候选、样本或反馈 | TeacherAdapter 提供候选，独立评估决定是否进入能力库。后续衡量学生内化学习方法的程度，保留外部辅助的来源记录和断开对照。 |
| 合成和执行以 Typed IR 为入口 | 类型、语义合同、权限、预算与实际执行可在同一表示上校验。任意生成的 Kotlin 代码排除在执行路径外。 |
| 数学、逻辑和代码作为核心计算基础 | 语义、意图识别和 Class 表示提供问题解释、对象和约束，Goal Compiler 为计算提供明确目标。 |
| 将能力更新当作可验证的状态变化 | Program 需要经独立验证和持久化才能晋升为 Capability。记录来源、版本和实际消费，保留显式重绑和撤销路径。 |

## 历史调整与已确认结论

| 阶段 | 调整及依据 |
|---|---|
| B0 与 E3 | 保留类型化能力、可撤销注册和观察边界。E3 将可见碰撞、固定空间内无一致程序、已验证新特征的效用和当前表征不足分开，防止把预算截断解释为表征层结论。[早期提案 P3](https://github.com/Judy-Github2003/observable-ai/blob/9bfd85dd3a3831815946ad7da0234627d24dd2f3/docs/RESEARCH-PROPOSALS.md#L32) |
| OA-ABLATION-01 | 先核对历史机制分母和实际触发，再解释 24 个配置。X01 支持配置交互，X04 支持串行路径总效应，IOC 有成对开关与负控。PG 保留边界和历史正对照，DMRV 区分专用和普通入口。判断局部协同需要端点可达、预算可比的替代路径。[因果关系矩阵](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/CAUSAL_RELATION_MATRIX.tsv) |
| OA-META-LEARNING-01 | 将组合、策略和诊断分开验证。X10 支持同合同组合，X09 评估候选减量需要连同训练成本解读，X11 把诊断证据接入受限规划。实证边界止于对应合同和观测终点。[候选及限制](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/CANDIDATE_AND_LIMITS.md) |
| OA-FUSION-02 | 让能力网络和 Typed IR 保持宿主无关，Spring 提供装配、模块边界与进程内生命周期事件。已经提交并验证的组合可作为二级父能力，父版本显式固定。实验深度为 2，源码上限为 4。事件计数、消费证据和崩溃后可靠补发有独立证据要求。[Spring 实现](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/SPRING_IMPLEMENTATION.md) · [封存源码](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/MetaComposition.kt#L110) |
| OA-GCPS-01 | 从给定合同的能力调用进一步研究按目标合成 Program，以及如何学习选择学习方法。状态为 **PROPOSED / TASK PACKAGE PREPARED / NOT EXECUTED**。[研究路线图](RESEARCH_ROADMAP.md) |

## 尚待验证的假说

| 问题 | 所需证据 |
|---|---|
| 自然语言问题能否稳定转成可执行目标图？ | 单独评估目标图语义与给定正确目标时的合成结果，覆盖歧义、缺参、冲突、跨领域目标和合理弃权。 |
| 函数组合能否形成可迁移的抽象能力？ | 同合同新目标、合同变化、未见组合和旧能力回归分别评分，记录版本化父能力的实际消费。 |
| 学习策略是否改善解题或学习效率？ | 固定能力库，匹配总成本和测试任务，比较固定、随机、反馈策略。报告训练候选、推理候选、反馈与教师成本，以及正确率变化。 |
| FDA 诊断能否带来可归因的学习收益？ | 真实、遮蔽和等预算伪证据对照均到达修订、验证与留出评估，记录被接受的改动和可能退化。 |
| 外部辅助的方法能否被学生内化？ | 固定学生、任务和已知能力条件，做外部来源断开与保留对照，区分激活、因果影响和正确率提升。 |

项目状态及证据入口见 [项目状态](PROJECT_STATUS.md) 和 [架构总览](ARCHITECTURE_OVERVIEW.md)。
