# 档案覆盖率

| 指标 | 已观察 | 分母 |
|---|---:|---:|
| 原始物理文件 SHA-256 | 389,216 | 389,216 条项目文件路径 |
| 物理字节去重 | 227,350 | 389,216 条已哈希路径 |
| 历史工作证据行 | 10,056 | 本批次可区分的工作条目 |
| 工作到原始物理证据 | 10,804 | 直接链接数，可一对多 |
| 工作关系 | 9,657 | 同任务证据组与版本候选链接 |
| Git 唯一提交 | 358 | 8 个本地 Git 仓库 |
| Git 工作树可读取 | 29 | 35 登记位置 |
| 物理归档路径 | 3,544 | 归档专项盘点 |

## 归档机读核验

- archive_member_records · 558,783。
- confirmed_extra_locations · 11。
- extra_physical_total · 11。
- independent_hash_matches · 3,533。
- physical_archive_locations · 3,544。
- primary_candidate_archive_paths_without_member_scan · 0。
- primary_or_supplement_joined · 3,533。

## 工作状态

- ACCEPTED · 13。
- AUTHORIZED · 103。
- BLOCKED · 2。
- FAILED · 106。
- NOT_RUN · 88。
- NO_BENEFIT · 3。
- PARTIAL · 35。
- PASS_LIMITED · 309。
- PAUSED · 37。
- PROPOSED · 2,179。
- RESULT_RETURNED · 832。
- RUNNING · 16。
- SUPERSEDED · 1。
- UNKNOWN · 6,332。

## 工作来源

- ARCHIVE_AUDIT · 51。
- ARCHIVE_FIX · 41。
- ARCHIVE_HANDOFF · 10。
- ARCHIVE_RESULT · 138。
- ARCHIVE_TASK · 99。
- GIT_COMMIT · 358。
- REVIEWED_RECONSTRUCTION · 47。
- USER_TURN · 2。
- console_event · 254。
- document_section · 482。
- early_individual_negative · 1。
- journal_step · 246。
- jsonl_run · 26。
- native_document · 3,483。
- source_checked_early_work · 46。
- source_checked_encoded_download · 25。
- structured_native · 4,210。
- structured_registry · 305。
- structured_transition · 232。

## 原件发布状态

- INDEXED_ONLY · 319,821。
- LOCAL_ONLY · 65,863。
- UPLOADED_GIT · 1,028。
- WITHHELD_SENSITIVE · 2,504。

## 分母说明

- 物理路径、唯一字节、包版本、成员、工作项与 Git 变化分别核算。各列数值不可相加。
- 逐工作账本同时包含独立执行、修复、审计、计划、包交付及版本变更。源码或包出现时记录资料级证据，测试结论需要双方所指的实际结果。
- 人工复核的来源由证据字段标识。录入一个工作条目不会把作者自报转换为独立验证。
- 公开索引按包和路径保留定位 ID。原件公开状态和原件 SHA 回读由上传清单及发布回执核对。
- 不能证明本机从未存在其他已删除或未发现文件。缺口保持为独立交付。
