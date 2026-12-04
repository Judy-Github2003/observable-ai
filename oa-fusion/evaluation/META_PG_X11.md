# OA-META-LEARNING-01 · X11 诊断输入与 PG 复验

作者 Codex X11，2026-12-04。

## X11 诊断研究入口

    meta-diagnose INPUT.tsv NEW_OUTPUT.tsv [NEW_TRACE.tsv]

输入是实际普通入口失败回执的结构化投影。输入、主结果和可选轨迹都是 TSV。上游回执使用小写十六进制 SHA-256 标识。独立评委负责复核原始回执与受控干预。

| 字段 | 合同 |
| --- | --- |
| case_id | 1–64 个 ASCII 字母、数字、下划线、点或连字符，首字符为字母或数字 |
| arm | TRUE、MASKED 或 SHAM |
| evidence_sha256 | 实际普通请求失败回执的 SHA-256 |
| status | UNKNOWN、UNRESOLVED、REJECTED、RESOURCE_LIMIT 或 ERROR |
| stage | UNKNOWN、RETRIEVAL、BINDING、CONTRACT、SEARCH、FEEDBACK 或 EXECUTION |
| correct_path | YES、NO 或 UNKNOWN |
| complete | YES、NO 或 UNKNOWN |
| local_reference | YES、NO 或 UNKNOWN，表示是否有可查的局部参考 |
| candidates | 0–4096 或 UNKNOWN |

FDA-X11 限定和记录可见证据，沿用 KVA-EBP 的 FDA1 路由，再交给 MRX 历史规划器。轨迹记录输入摘要、可见定位、阶段路由和后续计划的真实生产与消费。每臂的输入逻辑计费为 1，搜索预算为 1，另记墙钟时间。输出的训练条数、修订数和学习状态变更数均为 0。KVA-EBP 与 MRX 产出行动建议，到此为止。

独立评委以普通请求的成功基线、故障输出和合法参考恢复配对。X10 用同一请求的具名父版本撤销和恢复。X09 固定公开任务摘要、合法动作集合及搜索预算，比较不同动作。评委保留原金标和干预身份，学生进程只读对应的诊断 TSV。独立评委在启动进程前把 MASKED 和 SHAM 中的定位字段移除。SHAM 提供无关的格式完整提示，保持单次输入预算。因果结论还需独立故障集合、可信的局部修订入口、等费用假修订和留出考核。当前验证范围是诊断收件、证据消费和规划。因果修复、学习收益和误修率待证。

## PG 配套修复

独立入口类为 oa.fusion.evaluation.MetaProgramPanel。prepare 模式先检查旧先导输入 SHA-256，原样抽取 48 个超预算请求。另用独立有限公式算术生成 24 个新的支持域题族，每个分别用于 MATH 和 CODE。每题含 1–4 个互异观察，不含外部探针，系数和常数均在冻结范围内，并在开考前由独立公式空间确认唯一性。运行时仅接收 student/PGR.tsv。score 模式核对封存摘要、逐题 ID、可能返回值和拒绝原因，分别出支持域分数和历史负控分数。

    java -cp "evaluation/build/install/evaluation/lib/*" oa.fusion.evaluation.MetaProgramPanel prepare <PR26-student-normal.tsv> <NEW_PG_ROOT>
    java -jar <runtime.jar> batch --input <NEW_PG_ROOT/student/PGR.tsv> --output <PREDICTIONS>
    java -cp "evaluation/build/install/evaluation/lib/*" oa.fusion.evaluation.MetaProgramPanel score <NEW_PG_ROOT> <PREDICTIONS> <NEW_SCORES>
