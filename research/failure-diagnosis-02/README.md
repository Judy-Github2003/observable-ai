# FDA-02 全链路溯源与因果归因

**交付状态为 PARTIAL。** FDA v2 已接入冻结 SL02 E3 的研究回放、来源编译、会话及局部学习，完成逐题索引、定向回放和分级诊断。原始历史知识生产、部分 SQL 命中到判决的记录级依赖、正式执行入口和历史另一路线仍存在溯源缺口。

| 证据 | 入口 |
| --- | --- |
| 架构、真实调用及覆盖限制 | [架构](reports/ARCHITECTURE_AND_CALL_GRAPH.md) · [调用清单](evidence/PATH_INVENTORY.csv) · [缺口](reports/COVERAGE_AND_GAPS.md) |
| 历史逐题索引及因果复验 | [失败普查](reports/FAILURE_CENSUS.md) · [干预](reports/CAUSAL_INTERVENTIONS.md) · [本机索引](evidence/PRIVATE_EVIDENCE_INDEX.json) |
| 难度、分级和学习瓶颈 | [L0–L7](reports/CAPABILITY_L0_L7.md) · [参考](reports/REFERENCE_AND_DIFFICULTY.md) · [局部学习](reports/LEARNABILITY_AND_TEACHER_FORCING.md) |
| 运行模式、性能和隔离 | [运行边界](reports/PERFORMANCE_AND_ISOLATION.md) · [模式一致性](evidence/MODE_EQUIVALENCE.json) |
| 验收及后续最小研究目标 | [验收状态](evidence/GATES.json) · [下一轮优先级](reports/NEXT_RESEARCH_PRIORITY.md) · [复跑](RESUME.md) |

冻结基线 PR #15 头为 `29045a17034cee7a6878996fe74e2bef7b2b650e`，运行源码为 `3bca1fd4369d5fe778ba4e9c1b3b785b57b49001`。FDA v1 保持原接口。归档附原 SL02 的公开 ZIP，题面、参考和逐题答卷按本机索引访问。
