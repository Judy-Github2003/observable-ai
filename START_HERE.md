# OA-OBSERVATION-01 / IDEA-MCP-01 — 超级消融调查与 IDE 工程能力研究
日期 2026-12-04 | OBSERVATION_ONLY | 非开发轮
负责人最新决定：暂停 OA-FUSION-01R2 实现。下一轮只观察、调查、研究、核对现有实验、运行必要的冻结候选探针、形成下一轮推荐消融方案；同时将 IDEA MCP 确立为后续全部运行、构建、测试、调试、工程配置和诊断的强制入口。禁止趁机修复算法、迁移机制、重写评估器或继续开发。此任务不自动授权后续施工。
## 基线与输入
PR #24 冻结候选 4728f7fe253330d443d3ae690f16d7d5cd218a1d，research/oa-fusion-01r，PARTIAL；本机原结果 OA_FUSION_01R_RESULT_2026-12-04.zip，公布 SHA256 54cd73eb8f67de94a0b09ee56b2dfee86f61c80b34a0841aac84fa94dbcec496。实际核验包、CRC、清单、SHA256，读取 reports/START_REPORT、REPLAY、RESEARCH_FINDINGS、EXCEPTIONS_BLOCKERS、MECHANISM_DISPOSITION、PYTHON_MIGRATION_MATRIX_UPDATED、TRACE_REPAIR_REPORT、evaluation 原始矩阵与逐题/轨迹。另复用 OA-FUSION-01/PRESTART、v0.2 及本机官方技术资料库，按需读取原始记录，不再下载/盘点全库。原基线分母62机制/56融合候选/41已或部分接入/15待实施/2046路径版本；1035已静态归类不等于迁移，150旧待实施路径仍余。上一轮6组可估计交互CI含零、6组不可识别；严格显式消费覆盖有限。
## 执行边界
在现有 oa-fusion/ 的冻结提交或独立观察 worktree 内工作（建议 research/oa-observation-01，若存在则确认，不覆盖）。本任务分发分支仅文档，不是施工源码，不合并。原源码/Gradle构建脚本/生产配置/学习库/旧评估/历史PR不改；研究输入、只读输出、临时运行配置、必要的可逆 IDEA 本机配置以及独立报告允许新增。不得新增候选算法、修改评分器、为探针写运行时代码、以调试器改变变量或行为；不运行未经授权的大规模训练。临时独立工作区配置先备份，不污染原工作区。只读观察中若发现缺陷，定位并提出修复建议，不立即修代码。
所有本机工程运行/构建/测试/调试/配置/诊断按 IDEA_MCP_POLICY.md 执行；覆盖旧规范允许直接CLI降级的条款。IDEA-MCP不可用时不得自行绕过，报告阻塞；仅初始连接所需用户授权/手工启用为明确的启动前置条件。允许只读查阅GitHub及现有材料。后续开发须负责人另行批准。
## 任务分工
A：IDEA MCP 能力、配置、构建运行调试实际探针及错误总结；B：超级消融现有证据全量审计与少量高价值复跑；C：依据真实机制调用、依赖、数据和成本，提出下一轮分级消融设计、先决条件及优先级。A/B/C可并行进行只读调查，执行类操作先通过A的MCP门禁。不要等待每个小项批准，未具权限的配置/修复停在明确阻塞。详读 IDEA_MCP_POLICY.md、IDEA_MCP_STUDY.md、ABLATION_STUDY.md、DELIVERY.md。
本轮提交的是研究证据与可实施建议，不是新运行时版本。