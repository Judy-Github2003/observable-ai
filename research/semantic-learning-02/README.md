# SEMANTIC-LEARNING-02

在 FDA-01 基线上建设复合实体、来源配价、局部角色与事件组合、可逆会话承诺。使用真实 SL01 A/B/joint、加权角色搜索、森林和独立验证器。FDA 观测继续使用 1.0.0 通用协议。正式生产使用原有路线，SL02 使用独立研究入口。

- [基线与资源核验](BASELINE_RECEIPT.json)
- [复合结构](STRUCTURE_REPORT.md) · [来源编译](NATIVE_SOURCE_REPORT.md) · [会话承诺](COMMITMENT_REPORT.md)
- [训练账本](TRAINING_LEDGER.json) · [FDA 失败普查](FDA_CENSUS.json) · [干预](INTERVENTIONS.json) · [KVA](KVA_REPORT.json)
- [独立考试与历史回归](EVALUATION_REPORT.md) · [性能](PERFORMANCE_REPORT.md) · [内核隔离](OFFLINE_RUNTIME.json)
- [复跑和回滚](RESUME.md)

本轮代码使用 Python 3.13.15 实测。发布权重是对固定 W1 的显式稀疏调整，来源覆盖层从本地许可资产单独构建和校验。研究报告分别记录控制实验、历史回归和一次冻结独立考试。
