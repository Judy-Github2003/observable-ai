# Observable AI 候选映射

| 输入 | 研究层产物 | 进入项目的后续条件 |
|---|---|---|
| COW/WordNet sense、synset；HowNet sense/sememe | Class 候选，含稳定来源身份、原生结构和许可 | 概念边界、语义类型、同形异义、去重和原生 Class 行为审定 |
| 闭合定义框架、谓语角色集和 VerbNet 类 | frame / predicate / relation Class 候选 | 参与者约束、谓语与语法实现对照、独立负控 |
| UD 依存弧 | Grammar 观察 | 对照语态、构式与独立角色标注，限定适用条件 |
| 可靠的已实现能力及映射证据 | Def reuse review 或 UNMAPPED | 现有签名、输入输出、前置条件、权限、证据和回归 |
| 审查过的候选集合 | ELU 教学草案 | 材料权利、依赖、例子、反例、版本、发布和撤销测试 |
| 有场景及实体、槽位、范围证据的解释 | GoalCandidate | 本机原生入口检查 active snapshot、typed binding、provider ambiguity、authority 和 scope |

本机基线确认 `elu.contracts.SemanticClass.validate` 是实际类型契约，`Unit` 需要具体 Classes、Abilities、forms、五类示例与可验证的自身来源。当前校验器只接收本项目作者生成的教导包，因此外部数据证据不能写为 `original_author_created`。ELU 草案走审查合同，再考虑后续的来源枚举和权利规则。

当前 Def 表达为 CMP01 `Ability`，需要 callable 的 `run` 与 `needs`，读权限、依赖、实现哈希和验证收据等字段。现有 EL01 的 `class.lend`、`def.lend` 提供可对照的本地行为。实际复用前须审核输入事件、角色和语义、有相关授权的知识事实，再轮到原生 Resolver。版本、文件 SHA 和 Git blob 见 `baseline.json`。

L2G01 根据现有 IOC/CMP 入口检查后形成 `Key(concept, entity, roles)`。历史 `Goal` 的 `others` 是另一份原生合同。候选映射保留命名角色，约束过程无需加载项目运行时。外部语料的陈述、预测、引用或条件保留为观测；没有请求语境的英语树指针不能提供中文操作的实体绑定。

`mapping_probe.py` 在真实记录中识别中文相关义项与英语 `lend.01` / `give-13.1`，回查目标 VerbNet 类中确实声明的角色。输出包括基于实际来源身份的候选、范围错误的负控、现有 Def 的待审引用和 ELU 草案。完整对照存放于本机，交付聚合回执。候选均没有执行能力。
