# FDA-01

Failure Diagnosis and Attribution 1.0.0。通用内核提供运行上下文、有限事件记录、依赖图诊断、配对恢复、普查和 KVA/EBP 接口。引擎适配器使用冻结 SL01 的实际候选、类型、图和会话函数。安装或调用 FDA 不会改变正式入口。

- [失败普查及根因证据](FAILURE_CENSUS.md)
- [可恢复收益和控制](INTERVENTION_REPORT.md)
- [对话失败及更正回归](DIALOGUE_FAILURE_REPORT.md)
- [原生来源转换](SOURCE_CONVERSION_GAPS.md)
- [下一轮研发优先级](RESEARCH_PRIORITY.md)
- [接口指南](CORE_GUIDE.md)
- [复跑与接续](RESUME.md)

```powershell
python -B -X utf8 -m examples.cross_domain_demo
python -B -X utf8 -m fda --help
```

使用 Python 3.13.15 和标准库完成本机研究。`fda/` 独立于语义解析器。公开资料包含协议、代码、合成示例、聚合和哈希。装有原资料的工作区按复跑说明运行完整诊断。
