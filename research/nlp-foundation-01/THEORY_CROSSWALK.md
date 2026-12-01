# 资源理论与工程交叉表

| 体系 | 表示单位 | 原生边或角色 | 对本研究用途 | 验证边界 |
|---|---|---|---|---|
| WordNet / COW | lemma、lexical sense、synset | 上下位、部分整体、派生、反义等，区分 sense edge 与 synset edge | 义项区分、概念 Class 候选、跨词网引用 | COW 所依赖的 OMW English 结构按版本独立导入，概念连边仍需判断推理语义 |
| HowNet | 双语词形、概念 ID、sememe 树 | DEF 表达式、语义边角色、节点上下文 | 原语、属性和关系 Class 候选 | 树的结构与义项单独保留，跨库同义需要另证 |
| Universal Dependencies | CoNLL-U 文档、token、句法弧 | UPOS、XPOS、FEATS、基础 HEAD/DEPREL 与增强 DEPS | 句法观察、构式对齐证据 | 主语可在不同语态承载不同参与者角色。语料源和分片影响覆盖；角色映射需要论元标注 |
| FrameNet / CFN | frame、触发词、句级 frame instance | Frame Element、核心性及角色跨度 | 场景、事件、关系和限定于 frame 的角色 Class 候选 | frame schema 与实例分层；资料目录的规模和竞赛实际公开范围单独记录 |
| PropBank / CPB | lemma、predicate roleset、proposition | roleset 限定的 ARG 标签、附加成分和树指针 | 谓语义项及按谓语区分的角色候选 | 英中各角色集独立；相同 ARG 标签的意义取决于 roleset；原文授权可与指针授权不同 |
| VerbNet | 层级 verb class、member、alternation | thematic role、选择限制、句法槽和事件谓词 | 事件状态、约束及变换证据 | 英语表层实现须独立验证能否迁移到汉语；role 与 subclass 的约束一起保留 |

在 PropBank 标注的语态交替例子中，同一参与者可以由主语或宾语表达。UD 对句法位置的观察可用于提出候选。PropBank 的 ARGn 由谓语角色集定义，VerbNet 的 thematic role 由动词类和约束定义，CFN 的角色由事件场景定义。三者分别保留原模式和原始 ID。 [UD v2](https://aclanthology.org/2020.lrec-1.497/) [PropBank](https://aclanthology.org/J05-1004/) [Berkeley FrameNet](https://aclanthology.org/P98-1013/)

HowNet 的树保留词义分解和结点关系；WordNet 的 synset 表示词义集合和语义网络。两套资源内的一个词形可产生多条检索结果，因此按来源、版本与原生 ID 保存；语言、词性和上下文不足时保留候选集合。 [OpenHowNet](https://arxiv.org/abs/1901.09957) [Princeton WordNet](https://wordnet.princeton.edu/)

跨库对齐用取定版本的来源证据、上下文和关系类型表达。映射可以是 contextual_candidate、overlaps、broader_than、narrower_than、related_to、equivalent 或 unmapped。SemLink 支持部分英语词汇资源间的对齐；本轮程序只提取且交叉核对同一 release 的真实 link，汉语学习仍需要 CFN/CPB 的语料和独立审定。 [SemLink 2.0](https://aclanthology.org/2021.iwcs-1.21/)
