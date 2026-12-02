# FDA-REPAIR-01

研究候选 **PARTIAL** · 教师实验 **UNPAIRED_GUIDED_REPAIR**

在隔离 SL02 E3 应用的副本中实现两项局部补丁。T1 修复可选来源与 Theme 的角色分割，T2 为标量短语及若干名词建立受约束的类型候选。均复用 E3 的解析、角色求解、图验证和会话运行入口。

- `patches/` 提供候选源码及统一差异，应用到冻结 E3 的复制目录。
- `tools/replay.py` 提供标签分离的自然推理复跑，`--arm E3/T1/T2/B/B-off` 控制启用及撤销。
- `evidence/` 记录实测汇总、冻结 SHA、离线收据和私有证据索引摘要。
- `tests/` 验证来源保留、类型约束和评分口径。
- 归档包含原样嵌套 FDA-03、FDA-02、SL02 的公开冻结包。私有语言材料和逐题证据留在本机。

[评估报告](EVALUATION_REPORT.md) · [复跑说明](RESUME.md)
