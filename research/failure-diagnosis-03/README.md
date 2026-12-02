# FDA-03 计算机会、知识溯源与元可观测性

FDA-03 是 Observable AI 的独立研究组件。它在冻结 SL02 E3 上区分实际执行、可观测的拒绝、剪枝、未枚举和观测不完整，并用独立干预审查知识与学习链路。完成状态为 **PARTIAL**。依据和分门槛验收见 [评估报告](EVALUATION_REPORT.md)。

| 目录 | 用途 |
|---|---|
| `fda3/` | 操作机会与有限域证明、来源及缓存观测、学习收据、故障归因与完整性核对 |
| `tools/` | 冻结引擎接线、实测脚本、基线核验、私有证据索引和结果打包 |
| `schemas/` | 观察、机会、因果、学习和覆盖合同 |
| `evidence/` | 脱敏计数、哈希、合成公开题面、实测收据 |
| `tests/` | 独立单元测试 |

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/meta_exam.py --help
python -B -X utf8 tools/run_opportunities.py --help
```

归档自带精确的 FDA-02 基线包，内嵌 SL02 冻结代码与其公开小样。完整历史集、原始数据库和逐样本证据从各自的本机冻结位置读取。命令和证据边界见 [复跑说明](RESUME.md)。

| 阅读顺序 | 文档 |
|---|---|
| 盘点与计算机会 | [覆盖矩阵说明](COVERAGE_AND_GAPS.md)、[机会账本](OPPORTUNITY_REPORT.md)、[有限表达与搜索](EXPRESSIBILITY_AND_REACHABILITY.md) |
| 知识及学习 | [来源知识生命周期](KNOWLEDGE_LIFECYCLE_PROVENANCE.md)、[学习链路](LEARNING_LINEAGE_REPORT.md) |
| 成功归因与参考风险 | [反事实实验](CAUSAL_AND_SUCCESS_ATTRIBUTION.md)、[参考与难度复核](REFERENCE_AND_DIFFICULTY_AUDIT.md) |
| 观测器质量 | [故障注入](META_OBSERVABILITY_REPORT.md)、[性能与隔离](PERFORMANCE_AND_ISOLATION.md) |
