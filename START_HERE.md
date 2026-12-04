# OA-FUSION-01 — 正式迁移、融合与超级消融
2026-12-04 | EXECUTION | 非神经机制大型研发任务
本轮由研究负责人授权正式开工。不是第二次 PRESTART，不再要求提交一份规划后停下。完成范围内全部可实施迁移、融合、真实 FDA、同步消融、独立评估和归档。遇到局部阻塞继续无依赖工作，最终准确报告 PARTIAL/FAIL，不虚报。
## 立即执行
1. 在本机找到 OA_FUSION_01_PRESTART_RESULT_2026-12-03.zip。SHA-256: 59dfae3e374068b3f49872287589ac02e6169658fcb57b81a4840177303eaca5（11,444,716 bytes；417成员；415项 SHA 清单全通过）。验 CRC、manifest、成员散列；读取其中 plan/ 下 IMPLEMENTATION_PLAN、ARCHITECTURE_PROPOSAL、PYTHON_MIGRATION_PLAN、PYTHON_MIGRATION_MATRIX、MECHANISM_INVENTORY、SOURCE_SCOPE、SOURCE_INVENTORY、HISTORY_MECHANISM_MAP、FDA_AND_SUPER_ABLATION_PLAN、PYTHON_EXCEPTIONS、TOOLCHAIN_COMPATIBILITY、CODING_STANDARD、REVIEW_DECISIONS、ASSET_PROOF、DOMAIN_MODEL、MODULE_DEPENDENCIES、TESTING、IDE_MCP_SETUP_AND_PROOF。复用本机官方技术资料库、P1回执、历史结果、原始数据库，不重新下载全部资料、不重新盘点已确认项。
2. 本包四份正式合同为 PRESTART 计划的批准及修订。阅读 EXECUTION.md、MIGRATION_AND_RUNTIME.md、FDA_ABLATION.md、ACCEPTANCE_AND_DELIVERY.md。冲突按本轮明确决策 > OA_CODING_STANDARD_v0.2 > PRESTART v1.0候选及原施工资料；旧源/旧成绩仍冻结。不得把本包里的目标、例子当实验结果。
3. 通过 Research Console 正式任务授权入口建立 OA-FUSION-01 施工状态；不得手改治理状态绕过权限。如仅授权登记受阻，完成不需要该权限的工作并报告；正式源码写入须合法。以 f57bb6962acf372322a605d7e4f525424fedc82d（GSC01/FDA04A，PR22 草稿）新建独立 worktree、research/oa-fusion-01 分支（若同名存在先检查，绝不覆盖）；在其中新增 oa-fusion/ 独立 Gradle 根。从历史 Git blob/本机校验源逐项提取。分发分支只含指令，绝不可当施工源或合并。原主工作区、main、历史研究分支、数据、旧封存结果全冻结。
4. F0合同与资源锁 → F1基础核心（FDA G0同启）→ F2词法/语法/表征与知识 → F3语义和四域共享 → F4非神经学习/策略 → F5工具收尾、全融合及独立超消融。并行无依赖切片，迁移同时完成局部G0/G1/G2，不留到最后才打日志。禁止仅搭空架构。最终给出真实统一 JVM 运行时、全机制去向、可复现差异、独立评估及超级消融证据。
## 研究边界
全量非神经范围；Transformer、ClassBridge、M06、4B、MiniCPM 运行时集成暂停，不删除历史；非神经统计、分词/POS、规则归纳、程序合成、策略、优化、FDA均在范围。当前不启动正式大规模四域课程；可执行真实有限学习及更新撤销以验证机制。四域各自独立输入，共享可计算对象/能力，不以中文成熟为数学/逻辑/代码的前置条件。
## 下载与交付
本包不携带11.44MB PRESTART历史归档、私有数据库或技术资料原件；从本机恢复。若丢失某项只阻断相关机制并标注。最终 ASCII 文件名 OA_FUSION_01_RESULT_2026-12-04.zip（实际交付日可更新），独立草稿PR、手机可下载附件与SHA256，不合并。详见验收合同。