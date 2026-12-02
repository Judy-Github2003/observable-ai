# FDA 可复用诊断协议

FDA 1.0.0 使用 Python 3.10+ 标准库。从本目录即可运行 `python -B -m fda --version`。正常运行体只需要导入 `fda.core`。新功能按自身前置关系定义阶段图，并在实际执行点记录事件。离线适配器负责冻结参考、评估观测、解释效果和发布聚合。

## 运行体接入

在接收请求时建立 `RunContext`。输入及会话初始快照记 SHA-256，资产字段以稳定资产名对应 SHA-256。运行体、发布版本、路线和策略随请求一起固化。策略字段适合预算、开关和近似算法的版本。受控更改通过另行记录的干预因素进入回放。

```python
from fda.core import Recorder, RunContext, digest

context = RunContext(
    digest({"request": "demo"}), "solver-v1", {"rule_table": digest(["v1"])},
    {"budget": 64}, route="explicit", turn=0,
)
recorder = Recorder("run-1", "test-1", mode="full", cap=64, context=context)
anchor = recorder.emit("rules", "LOOKUP", "RULE_FOUND", object_id="rule-1")
recorder.emit("proof", "COMPOSE", "RULE_APPLIED", parent_ids=(anchor,))
recorder.finish_stage("rules")
recorder.finish_stage("proof")
receipt = recorder.receipt()
```

适配器的正常请求默认 `off`。此模式适合在调用点短路采集，避免构建事件参数。`counters` 汇总各阶段调用次数、批量对象计数与无明细记录数，适合监测有无执行。`full` 在全请求 cap 内返回事件 ID，供关联候选、父事件、追踪证据与私有明细。事件达到 cap 后 `dropped` 继续计数。另以 `mark_limit` 标记搜索受限，以 `finish_stage` 声明阶段结束。适配器应明确声明归一化坐标系和角色布局范围。阶段结束、搜索穷尽、采集明细完整和候选生成完整分别记录。

`presence` 可以在受限域内确认已捕获的正匹配。负匹配需要明确声明完整域。缺少记录以 `UNKNOWN` 表示。完整性仍依赖事件触发点和范围声明。调用方应固定可信的阶段名和证据标识。字段中的 ID、局部跨度、哈希和侧挂明细皆属于本机私有数据，公共报告仅使用审过的分组标签和聚合或合成示例。

## 评价、干预和消费

- 使用 `Stage`、`Pipeline`、`Observation` 定义依赖和观测。问句解析和前提更新可形成两个并列停点。比较器应记录指标、输入分割、作用范围和证据引用。单个下游失败不蕴含上游原因。
- `fda.diagnosis.evaluate` 汇总首个可观测失败前沿以及待核实假设。具有单因素恢复、支持引用、无冲突和可见前置条件时才允许输出唯一主因。联合恢复的支持原因保留在非互斥列表。已登记 F01–F19 和域扩展位于 `fda.taxonomy`。新域可向评估器传入自己的 `registered_reasons`。
- `Replay` 记录配置不变量、因素、目标判定、损失、功能结果哈希与真实运行回执。比较以前须固定请求、来源、权重、路线、非干预预算、初始状态和比较器。回放在独立只读诊断环境重置状态，再执行 baseline、treatment、restore，适用时加入 sham。哈希校验应针对语义输出，时间或 PID另行记录。
- `kva_export` 导出同一上下文中的完整实测组合，包括恢复检测和每格回执。配置至多八因素。较大设计由项目 KVA 按预登记抽样执行。`exact_shapley` 可用于小表交叉核验。对于 `loss`，组合价值以负损失表示，损失减少的边际贡献为正。
- `ebp_route` 返回待研究的局部目标。正路径缺失且已审查局部域完整时建议研究候选或合同。部分记录需要先定位搜索和参考覆盖。实际特征向量与固定 offset 相撞时优先检查表征。可微局部路径和独立局部参考均已核验时可送入后续 EBP。本组件只输出带证据路由，不执行更新。
- `census.summarize` 按 cohort、arm、metric、unit、split 聚合，case 与 turn 在对应组中唯一。新适配器应明确给出 `target_pass` 的 true、false 或 null。旧数据按原阶段归并。包含多题集的报告应标明可能重叠的集合。

## 版本和命令

`schemas/trace.schema.json` 描述 `fda.trace.v1` 运行体收据。旧 v1 没有 context、mode、items 或 omitted 时仍可检查。 `finding.schema.json` 描述私有 `fda.diagnosis.v1` 推断结果， `diagnosis.schema.json` 描述输入普查的扁平逐题记录， `census.schema.json` 描述 `fda.census.v1` 分组结果。 `config.schema.json` 供适配器引用。向后兼容新增字段采用选填方式，语义变更采用新版本。比较器及侧挂文件需保存自己的版本和哈希。

```powershell
python -B -m unittest discover -s tests -p "test_fda*.py" -v
python -B -m examples.cross_domain_demo
python -B -m fda trace-check <本机FDA收据.json>
python -B -m fda census <本机逐题诊断.jsonl.gz>
```

命令行支持 UTF-8 明文或 gzip。`trace-check` 检查事件哈希、上下文哈希、事件唯一性和计数一致性。完整 JSON Schema 可用外部校验器复核。通用核心保留任务包中的接口行为，补齐不可变上下文、三档采集、诊断归并和消费方导出。 `fda.semantic` 与 `fda.local` 保留历史适配所需的离线比较函数，两者无需导入实际语义引擎。跨域复验执行 Horn 规则的前向推导和库存转移的只读 dry-run。组合前提、库存不足、合法拒绝、恢复和 sham 均通过同一协议记录。
