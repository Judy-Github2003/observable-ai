# START HERE — Observable AI 全项目独立研究调查
日期：2026-12-03。受托调查模型：Gemini 4 Neon。负责人要求：把项目目标、理论、历程、成果、失败、想法、任务书与本机实际文件结合，做一轮深入、独立、证据驱动的全项目调查。
## 本轮性质
这是**只读研究审计与架构调查**，不是代码实施任务。不得修改源代码、数据库、模型权重、词库、评分器、封存题、Research Console、Git 分支或生产路由；不得合并/强推/清理工作树；不得启动训练、微调、全量长耗时测试或外部付费服务。允许读取、索引、静态分析、运行安全的只读/快速诊断、核对 Git/哈希/已有日志。所有新报告只写入独立目录（建议 build/gemini4neon-audit-2026-12-03/），不得写入原项目。若必须运行有副作用的操作，停止并列为建议，不执行。
## 必读顺序
1. PROJECT_DOSSIER.md（项目目标、理论、演进、最新决策）
2. EVIDENCE_INDEX.md（结果包、SHA、PR、真实结果、证据边界）
3. AUDIT_TASK.md（调查问题、方法、交付要求）
4. 随后必须检查本机工作区，而不是只阅读 GitHub 文档。
## 本机工作区优先级
本机项目根目录历史为 C:\自研逻辑模型（以实际路径为准）。至少检查：AGENTS.md、README、docs/RESEARCH-NORTH-STAR.md、research-console/directions.json、WORKSTATE/Research Console 状态、当前 git branch/HEAD/status/worktrees、所有 research/ 与 experiments/ 目录、build/ 下的历史归档和结果。特别检查 build/gsc01、build/sse02、build/stcn01r、build/stcn01、build/fda-repair-01、build/failure-diagnosis-03、build/failure-diagnosis-02、build/semantic-learning-02（目录名称以本机实际为准）。检查本机历史总结文件 Observable_AI_Full_Summary_2026-11-25(1).md、旧 B0/E3/SL01/SL02/M06/R03/ACT 等任务书和结果包。不要假设路径必然存在；列出找到/未找到。
## 当前 GitHub 参考状态（需要现场复核）
仓库 https://github.com/Judy-Github2003/observable-ai
- main 历史查询 SHA：9bfd85dd3a3831815946ad7da0234627d24dd2f3
- research/standard-chinese-01r：80e8f5f0cfcc11ca1218d356ce837c13a6bf9e9d
- research/sse-02-lexical：fe99036110945e150d67592b9d83836cbd6248ea（PR #21 草稿）
- research/gsc-01-pilot：f57bb6962acf372322a605d7e4f525424fedc82d（PR #22 草稿）
- PR #19 STCN01、PR #21 SSE-02、PR #22 GSC-01 均曾查询为 open/draft/unmerged。以当前 GitHub 真实状态为准。
本调查分发分支：tasks/gemini4neon-independent-project-audit-2026-12-03。它只承载审计资料，绝不合并。
## 重要：不要把历史摘要当成真相
PROJECT_DOSSIER/EVIDENCE_INDEX 是为你提供入口，不替代本机源码、原始任务书、原始证据。凡有冲突，记录时间、来源和证据等级，优先使用更新且可复验的原始证据。把“用户决定”“实施者报告”“独立复核”“本轮推断”“未知”分开。不能将某个 assistant 以前的分析当作已验证事实。尤其请独立检查 GSC-01 的 FDA D/D2 参考注入独立性：结果报告称 D 24/24，但本次已发现 injection.py 引用了 GSC 自身的 leaf_options、_apply_rule、export_syntax、extract_structure；判断是否构成验证器独立性不足，是否影响结论，需由你检查源码与调用链后给出结论。
## 本轮必须交付
只读审计报告（Markdown）＋机器可读证据清单（JSON/CSV）＋架构图/依赖图（Mermaid 可选）＋推荐的下一阶段研究优先级及可证伪实验设计。报告必须指出：已验证能力、仅有原型、人工注入、模型学习、教师辅助、尚未实现分别是什么。不得编写代码补丁，不得创建新研发任务分支，不得擅自启动下一轮实现。先交报告供负责人和 ChatGPT 复核。
