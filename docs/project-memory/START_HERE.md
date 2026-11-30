# Observable AI 项目记忆入口

本批次以 2026-11-30 的本机来源为基线。ARLS 是历史工程代号，Observable AI 为后续项目名。

1. 读取 [项目状态](PROJECT_STATE.md) 和 [决策](DECISIONS.md)。
2. 用 [逐工作历史](WORK_HISTORY.md) 和 [状态矩阵](STATUS_MATRIX.csv) 定位任务、尝试、失败或审计。
3. 从 [工作账本](WORK_LEDGER.csv) 查 work_id，再走 [工作与原件](WORK_ARTIFACT_LINKS.csv)、[归档包索引](ARCHIVE_INDEX.csv) 和 [成员索引入口](ARCHIVE_MEMBER_INDEX.csv)。
4. 查 [恢复缺口](RECOVERY_GAPS.md) 和 [覆盖范围](ARCHIVE_COVERAGE_REPORT.md)。涉及停点或授权，先用原始证据确认。
5. 按 [AI 维护协议](AI_PROTOCOL.md) 追加证据、状态和下一步。

可在本目录用 python query_memory.py COMPOSITION-01 查询，或将任务号替换为 work_id、artifact_id、包 ID 或公开 SHA。
