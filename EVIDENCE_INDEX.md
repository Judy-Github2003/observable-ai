# EVIDENCE INDEX — 原始任务、结果包、代码与本机资产入口
整理时间：2026-12-03。以下文件名与哈希来自当前会话上传文件/已核验 GitHub Release；Gemini 必须在本机重新核验，不得将此表视为本轮独立复验。

# 1. 近期核心结果包（本机 build/ 或 /mnt/data 中应有副本）
| 时间/研究 | 结果 ZIP | SHA-256 | 关键结果/限制 |
|---|---|---|---|
| 12-02 SL02 | SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip | ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e | E3语义图与多轮问答严重失败；局部能力有改善但未证明自然语义学习泛化 |
| 12-02 FDA-02 | FDA_02_RESULT_2026-12-02.zip | 4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd | PARTIAL；执行链、知识消费、学习梯度及局部因果干预 |
| 12-02 FDA-03 | FDA_03_RESULT_2026-12-02.zip | af0b9ef3f434c6bbcfb896dce1e775b4c73ee52cf00172b768d9a5c94e7173cf | PARTIAL；计算机会、知识生命周期、学习血缘、元可观测故障考试 |
| 12-02 FDA-REPAIR-01 | FDA_REPAIR_01_RESULT_2026-12-02.zip | 9b05bd5d679f79d9f00d6d7df3610edc64876f081ff339b81e058d16a4895223 | PARTIAL；局部定向修复有开发收益，但原生监督域/留出没有净增；A教师对照未执行 |
| 12-02 STCN01 | STANDARD_CHINESE_01_RESULT_2026-12-02.zip | f684a538489e1b20fe5d74bac02e6b4452922d2818a9bec51772e1a8dae443a9 | 分词有限提升，340语义正例严格采纳仅7 |
| 12-03 STCN01R/SSE-01 | STANDARD_CHINESE_01R_SSE_01_RESULT_2026-12-03.zip | f12f045540e485ec168bed67a36a7a22f32f753fb1d13d689cb53d941d5e4eb8 | PARTIAL；B分词F1 94.18%，A语法/语义/词性成绩低；完整教学语法准入未完成 |
| 12-03 SSE-02/LEX-GRAM-01 | SSE_02_LEX_GRAM_01_RESULT_2026-12-03.zip | dff0b467fb73520dd1b0260323022cc260d85f257032605eceef3554b3da0 | PARTIAL；602,076词形词法侧车，POS接近90%，完整结构仅61/1176，配价仍严重阻塞 |
| 12-03 GSC-01/FDA-04A | GSC_01_PILOT_FDA_04A_RESULT_2026-12-03.zip | 063d6f84e1bd96f7e7da3d85c40f5b4762063ac8bfdd9ea8e6c0b1f655becc13 | 小试目标通过；120题有限独立评估；结构候选迁移显著，但0最终ACCEPT、配价后置仍参与负例完整性，非通用中文语义系统 |

注：SSE-02 SHA 正确值为 dff0b467fb73520dd1b0260323022cc260d85f257032605eceef3554b3da0；上表复制/计算时请用本机 SHA 工具重新确认完整字符串。不得只信文件名。

# 2. 当前 GitHub 状态（历史查询快照，现场复核）
仓库：https://github.com/Judy-Github2003/observable-ai
- main：9bfd85dd3a3831815946ad7da0234627d24dd2f3（查询快照）
- research/standard-chinese-01：197446832a72e1c8a9f5ff827650d92041936b02（STCN01）
- research/standard-chinese-01r：80e8f5f0cfcc11ca1218d356ce837c13a6bf9e9d（SSE-01）
- research/sse-02-lexical：fe99036110945e150d67592b9d83836cbd6248ea（SSE-02）
- research/gsc-01-pilot：f57bb6962acf372322a605d7e4f525424fedc82d（GSC-01/FDA-04A）
- PR #19 STCN01，PR #21 SSE-02，PR #22 GSC-01：曾查询均为 open/draft/unmerged；必须现场核验。
- 当前审计分支从 GSC commit 派生，只增加审计文档，不得合并。

# 3. 最近任务书和设计文档
按时间阅读并比较“要求—实际实现—验收差距”，不要只读最终结果摘要：
- GSC-01/FDA-04A：GitHub 分支 tasks/gsc01-fda04-pilot-2026-12-03，任务书 GSC01_FDA04A_PILOT_TASK.md；实现前预登记由 Claude Opus 5.5 编写，见结果包 research/gsc-01-pilot/PREREGISTRATION.md；实现、报告由 Gemini 4 Neon 完成。
- SSE-02：SSE02_TASK.md；PREREGISTRATION.md；ASSET_AUDIT.md；VALENCY_METHOD.md；POS_LEARNING.md；FDA_AND_REPAIRS.md；evidence/INDEPENDENT_ACCEPTANCE.md。
- STCN01R/SSE-01：GitHub任务提交 86d61b1... 的 START_HERE.md；结果包 research/standard-chinese-01r/PREREGISTRATION.md、GRAMMAR_METHOD.md、TASK_SOURCE.md、R5_INTERFACE_AND_ASSETS.md、evidence/INDEPENDENT_ACCEPTANCE.md。
- STCN01：任务分支 tasks/stcn01-2026-12-02 的任务文件及结果包 research/standard-chinese-01/；核对实际范围与“严格规范语法”要求的偏差。
- FR01：PRE_REGISTRATION.json、EVALUATION_REPORT.md、CAUSAL_REPAIR_REPORT.md、TRAINABILITY_REPORT.md、T1_REPAIR.md、T2_REPAIR.md、REGRESSION_REPORT.md。
- FDA03：EVALUATION_REPORT.md、COVERAGE_AND_GAPS.md、EXPRESSIBILITY_AND_REACHABILITY.md、KNOWLEDGE_LIFECYCLE_PROVENANCE.md、LEARNING_LINEAGE_REPORT.md、META_OBSERVABILITY_REPORT.md、CAUSAL_AND_SUCCESS_ATTRIBUTION.md、PERFORMANCE_AND_ISOLATION.md。
- FDA02、SL02：完整任务书、原始失败普查、因果干预、会话、训练和恢复报告。
- 更早：Observable_AI_Full_Summary_2026-11-25(1).md；B0 Foundation Spec；E3 phased task；M01-M20/A-Z；R03/M06；SCE/Classizer/SL01/SL02/ACT-01等任务书及结果。必须找到并读取原始文件，不要仅依赖本摘要。

# 4. 关键本机目录线索
- C:\自研逻辑模型：项目根目录历史位置；以本机实际为准。
- build\gsc01\：GSC-01结果包、工作树、冻结记录、私有词法索引引用、运行收据。
- build\sse02\：SSE-02工作树、词法SQLite、POS权重、valency JSON、private面板与预测。
- build\stcn01r\、build\stcn01\：标准中文研究工作树、封存、分词权重、语法实现。
- build\failure-diagnosis-03\、build\failure-diagnosis-02\、build\fda-repair-01\：FDA历史私有证据与原始输入。
- build\semantic-learning-02\：SL02权重、语义知识、冻结题面。
- docs\RESEARCH-NORTH-STAR.md、research-console\directions.json、AGENTS.md、WORKSTATE、Research Console 数据库/日志：目标、权限、任务登记和当前状态。
- src/、experiments/、research/、data/、build/：需遍历并绘制真实依赖，不能假定上述路径都存在。
受限词库/SQLite/原始语料可能不在ZIP中。不得复制、上传、修改或读取凭据；只读查询并记录真实路径、SHA、大小、表/行数、许可状态和缺口。

# 5. 必须重点核查的源码路径
- SSE-02：research/sse-02-lexical/sse02/grammar.py、lexical.py、pos.py、valency.py、runtime.py、trace.py、morphology.py、polarity.py；tools/build_lexical.py、build_valency.py、train_pos.py。
- GSC：research/gsc-01-pilot/gsc01/adapter.py、rules.py、constructor.py、validator.py、compatibility.py、polarity.py、runtime.py；fda04a/ledger.py、diagnose.py、injection.py、interventions.py；tools/predict.py、grade.py、run_fda04a.py。
- FDA03：fda3/execution.py、finite.py、knowledge.py、learning.py、meta.py、opportunities.py；schemas/、tests/、tools/。
- SL02：scvc02 composition/engine/inference/scope/source_frames/source_layouts；sl02 role forest、binding、training、losses、params、dialogue。
- STCN01R：sse/assets.py、cores.py、grammar.py、grammar_rules.py、observability.py、reduction.py、runtime.py。
请检查实际路径、版本、调用链，不要用文件名推断执行关系。

# 6. 原始本机材料及私有资产
本机 /mnt/data（ChatGPT交付环境副本）本次实际收到的结果包包括上述6个最新包、FDA02、STCN01及其任务包。用户的 Windows 项目工作区可能有更完整的私有数据库和历史档案。Gemini 应在其本地 Antigravity 工作区查找原始归档与完整源码；本表不意味着所有本机数据都已上传到GitHub。
