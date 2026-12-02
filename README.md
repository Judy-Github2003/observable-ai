# STANDARD-CHINESE-01（STCN01）
## 标准中文语法、分词、语义聚合与可观测学习

**本轮定位：大型能力建设任务。** 先让学生理解已经分好词、语法完整、指代明确的现代书面中文，建立可执行的通用语法与递归语义聚合机制；同步建设基础自主分词。以规范中文作为未来数学、代码、逻辑和自主学习的教学语言。FDA 是本轮研发和学习反馈的公共基础设施，不是附加报告。

不要求任意自然语言、口语省略恢复、隐喻或人工新语法。暂不建设大规模自主补全；允许教师将原文改写为规范中文，并保留改写证据。**主线必须能在只有规范文本及词边界、没有金标词性/句法/角色/语义图的条件下自主理解。**

## 读取顺序
1. `EXECUTE.md`（总授权）；2. `BASELINE.md`；3. `TASK_SPEC.md`；4. `ARCHITECTURE.md`、`LEXICAL_AND_GRAMMAR.md`；5. `DATA_AND_EVALUATION.md`、`FDA_PROTOCOL.md`；6. `LEARNING_AND_ITERATION.md`；7. `ACCEPTANCE.md`、`RUNBOOK.md`、`DELIVERABLES.md`。

`contracts/` 为初始交换协议（允许向后兼容演进），`examples/` 是公开开发探针，不是独立考试；`tools/` 提供基线/包校验和输入契约检查，不冒充已实现的解析器。`baseline/` 内嵌 FR01 原结果包，其内含 FDA-03、FDA-02 和 SL02 冻结包。
