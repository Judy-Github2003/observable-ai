# SSE-01 接口与资产继承

## 能力与责任边界

学生接收输入端提供的规范中文 `text`，按显式词性、语法、准入和义项合同计算结构。研究入口为 `sse.runtime.predict`。主考试 A 接收 `id`、`text`、`tokens` 三个字段。`tokens` 是词形字符串数组，其原始字符边界由 `aligned` 核对。B 接收 `id` 和 `text`，从原 STCN 词格选择分词。C/D/D2/E 是授权诊断臂。学生 CLI 只开放 A/B。

原文和改写应由输入端分别保存在同一证据记录中，记下关系、改写者、来源、已明确的内容和未知项。学生的 `raw_text` 指此次实际收到的 `text`。可用同一个外部追踪引用连接原文请求与改写请求。预测输入仅保留本次考试允许的字段。

公开 C1 的原文「小王：小李呢？小张：在家里。」因严格教学准入退回。另由教师提供 C2「小王向小张询问小李在哪里。小张回答小王，小李在归属未知的家里。」时，学生可区分询问、疑问内容、回答、转述范围及家归属未知。C3 单独验证「小李在归属未知的家里」可以句法合格，`unknowns` 中归属值为 `null` 且 `explicit=true`。改写内容与未知标记来自教师给出的文本。学生只解析实际输入，并不会由 C1 自行推断出 C2。

## 实际继承与新增

| 层次 | 实际输入与负责人 |
| --- | --- |
| 冻结资产 | STCN01 PR #19 的 `197446832a72e1c8a9f5ff827650d92041936b02`。来源与散列见 [BASELINE.json](evidence/BASELINE.json)。ZIP、冻结运行时和历史结果只读。 |
| Lexeme、Sense、POS | `stcn.lexical.Lexicon` 调用冻结 E3 Lexeme 分类及来源合同，保留 E3、COW、HowNet、UD train 侧车和 STCN01 已审词性的实际候选。沿用词条 `sense_id`、`native_pos`、来源和证据字段。`sse:lexeme:<digest>` 是输出层的词形标识。它独立于已审或原生 Sense ID。`SSE01:POS:*` 是当前语法合同的局部已审词性候选，`SSE01:SENSE:*` 是已审动作归约候选。 |
| 词格 | `stcn.segment.segment` 用实际候选与显式权重产生有界的路径。教师词界在 A/C 锁定，即使词义不确定也保留这个词。B 的分数、路径和权重版本见预测回执。 |
| Grammar 与 chart | `stcn.grammar` 提供原有词类、词性别名、结构标记和数字类依据。`sse.grammar_rules` 声明 SSE 构式和严格配价，`sse.grammar` 执行有界竞争 chart。准入器逐子树核对规则、词位、词性、绑定、覆盖、谓词和必需成分。诊断 D 可直接调用该准入器跳过 chart。详见 [GRAMMAR_METHOD.md](GRAMMAR_METHOD.md)。 |
| 主干、附属、范围 | `sse.cores` 从已验证的语法对象读取真实绑定。表层主语与事件施事分别记录。把字构式单列，事件仍为主动表达。被动受事从语义 `theme` 获取，表层位置在 `subject`。嵌入定语空位与主句词组可指向同一词组 ID。否定、意愿、条件、引用和疑问有独立范围标识。 |
| 归约与 Def | `sse.reduction` 将审过的动作义项连接到可核对的原生 Frame 和 `base_concept_id`。例如 E3 的 `frame:hit-person` 与同样有「打」形的 `frame:hit-object`、电话意义分开。归约保留原词、方向、程度及证据，并提供可配置的下游回调接口。标准 CLI `def_invocations=0`。只有准入的 A/B 可以调用显式配置的下游回调。本轮从已审 Frame 借用义项限制和身份，未接入现役执行及事实写入。 |
| FDA 与显式学习 | `sse.observability` 使用 FDA03 `Boundary`、`Scope` 和 `Ledger`，记录实际候选、决策和未发生的计算。`tools/causal.py` 重用 FDA02 干预检查和 KVA。学习属于研发运行，改动显式权重或合同，并另存前后结果。详见 [FDA_SUMMARY.json](evidence/FDA_SUMMARY.json) 与 [LEARNING.json](evidence/LEARNING.json)。 |

## R5 结构

所有字符跨度采用 Python Unicode 码位的半开区间 `[start,end)`。序列化文本保留原始 Unicode 字符。

| 字段 | 读取方式 |
| --- | --- |
| `raw_text`, `tokens` | 原输入字符串与顺序词位。词位包含 `span`、`surface`、`lexeme_id`、`sense_candidates`、`pos_candidates`、`pos_selected`。词性和候选义项分列。 |
| `syntax` | `nodes`、`edges`、`rule_ids`、`root`、`coverage`。构式节点有 `head`、`children`、`bindings`、`span`、`features`，`head` 是零起点词位。预算内无法形成可验证结果时保留诊断。 |
| `admission` | `syntax_status` 为 `COMPLETE`、`INCOMPLETE` 或 `UNRESOLVED`；`status` 为 `ACCEPT`、`REJECT` 或 `UNRESOLVED`；`support` 为 `SUPPORTED`、`UNSUPPORTED` 或 `UNKNOWN`。另有 `reason_codes` 和 `missing_slots`。语法成立与现实可行性分别判断。 |
| `cores` | `subject`、`predicate` 和 `objects` 记录表层成分，带节点 ID、原始词形、中心词、跨度及词条来源。`role_mapping` 用同一节点 ID 表达事件角色，`role_mentions` 展开其跨度与类型证据。`source_spans` 指明主干来源。 |
| `modifiers`、`scopes`、`references` | 修饰项用 `target` 绑定节点，`target_head` 和 `target_span` 便于审核。`value` 是归一化成分值，`expression` 与 `expression_span` 保留原字串范围。`scope_ids` 可连接嵌套范围与主干。`verified_fact=false` 区分文本语义与外部事实验证。 |
| `abstractions`、`unknowns` | 归约带 `source_sense`、`base_concept`、有方向的 `relation`、`residual`、`evidence` 和候选理由。无已审映射时保留原词，`base_concept=null`。显式未知有所在角色和原文证据，未消解指代的 `antecedent` 为 `null`。 |
| `trace_id`、`readable_report`、`realization` | `trace_id` 由实际输出结构摘要生成。可读报告显示三轴准入及主干、范围、修饰。`realization` 记录 token 与分隔片段、结构指纹和精确文本重建校验。检测不一致时给出错误，`normalized_sentence` 为 `null`。 |

重建从词位叶节点和原有标点、空白组成，校验原字符遍历、覆盖、引用和 SHA-256 一致。复杂公开探针 D 的集成测试进一步使用重建的句子与词界重跑学生，比较独立产生的结构指纹。此实现的自然语言输出保留原文字词和已知信息，缺少事实的地方保持未知。

## 已验证边界

公开实验修复了「床前明月光」误收、条件前件误作独立陈述、主动击打丢失受事所致的归约漏映，以及领属值附带结构助词的问题。「我殴打了小张」「我击打了小张」「我暴打了小张」「我狠狠地打了小张」「小张被我打了」由 1/5 归约到 5/5。停用每条映射后保留原准入和主干，恢复时实测回到同一 `trace_id`。真实「小李打电话」语法可准入，其概念映射不触发人身击打。复杂探针 D 的两条主干共用苹果节点，关联购买时间、数量、颜色及放置地点。详见 [16 项公开探针回执](evidence/CORE_REDUCTION_PUBLIC.json)。

公开探针和调优证据均排除在独立考试之外。句法覆盖目前限于已审构式、词性及配价，部分真实长句、许可省略、非规范对话及歧义要拒绝或保持未决。正例覆盖、完整结构、分词、作用域和归约以 [独立验收报告](evidence/INDEPENDENT_ACCEPTANCE.md)、[A 评分](evidence/A_GRADE.json)、[B 评分](evidence/B_GRADE.json) 为准。候选及题面冻结见 [CANDIDATE_FREEZE.json](evidence/CANDIDATE_FREEZE.json)，复跑命令见 [RESUME.md](RESUME.md)。
