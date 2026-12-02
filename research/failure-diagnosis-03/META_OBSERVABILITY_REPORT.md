# FDA 元可观测性故障注入

两套考试分别检验业务故障判定、轨迹保真。判定器只接收操作观察和固定合同，不接收故障标签。每个试验先执行，再按预登记边界评分。冻结 E3 的源码、参数和 SQLite 父资产均只读。合成观察器扰动、角色和梯度不进入学生。

## 故障判定

在三个不同的中文语义场景和独立 SQLite 内存库上，实际执行 **20 类 × 3** 个故障案例。每例独立重跑基线、干预、sham、恢复和负控五个臂，共 **300 次运行**。执行对象包括查询、配价前置、操作目录、约束、限宽候选、排序、终止采纳、验证、会话状态、Unicode 标注跨度、标量学习损失梯度以及输出构造。故障包括需求发生前的缺失与约束错误，也包括实际命中未用、候选已枚举后剪枝、观察器遗漏，以及答案表面正确但失去支持。

| 检查项 | 结果 |
| --- | ---: |
| 故障检测混淆矩阵 | TP 60，FN 0，FP 0，TN 240 |
| 同一预登记首个边界 | 60/60 |
| 故障归类完全正确 | 60/60 |
| 三组联合故障的成分召回 | 6/6 |
| 采集遗漏及观察副作用降级 | 6/6 |
| 已确认局部因果 / 降级 | 54 / 6 |
| 负控被误判为因果 | 0/60 |

局部因果只适用于指定的合成夹具。源映射、约束、预算和权重故障分别沿实际操作而发生。梯度冲突使用实际符号相反的贡献抵消，非有限值使用真实 NaN 污染控制。一次有限标量更新的结果不代表自然训练或独立泛化。Sham 更改无关试验元数据，负控写入无关的独立 SQLite 记录。全部恢复臂回到基线的功能和边界指纹。 [故障矩阵](evidence/META_FAULT_MATRIX.json)

## 真实捕获轨迹完整性

选三个自创请求在实际冻结 E3 运行，包含七轮独立语义与会话执行。旧 FDA-02 观察器四模式功能差异为 **0/3**。将 targeted 配额从 3 降至 1 实际复跑，三个请求的功能指纹保持一致，捕获的事件数都下降。降配额的三个轨迹均保留不完整状态。

在三个真实轨迹的独立副本上各做 11 种后导出变更，另使用三个可执行合成生成器实际产出对象并移除一个 yield，共 **36 次**。全部变更后重算普通封套 SHA，可信见证保持原样。FDA-03 将 **36/36** 降级并指出新异常。未修改的三份 E3 捕获均已知有配额丢弃，误报新的篡改标记 **0/3**。FDA-02 原结构检查在 33 个真实图变更中拒绝 **10/33**。两者输入不同，FDA-03 额外要求保护的导出前见证。

11 类真实图变更覆盖关键事件、来源边、同值对象合并、来源 ID、候选截断、配额指示、事件顺序、重复 ID、资产 SHA、终端父依赖和把调用上下文冒充因果。全组变更边与保留的原观察图相比有 147,148 条匹配、9 条误增和 45 条漏边。边保真精确率为 99.9939%，召回率为 99.9694%。两率衡量的是稀疏变更后的边保真，故障检出单列。

本试验只证明保护见证之后的完整性差异可检查。若捕获入口与见证同时错过事件，见证无法证明缺失。真实 E3 证据尚未捕获独立标记的 generator yield，因此该项采用独立的实际合成生成器。没有可信见证时，三个实测请求均保留 `TRACE_INCOMPLETE`，无法输出唯一高置信度因果。 [变更试验和配额复跑收据](evidence/META_TRACE_TAMPER.json)

## 复跑入口

```powershell
$b=$env:FDA_BUILD_ROOT
$p="$b/failure-diagnosis-03/private"
$d="$b/failure-diagnosis-02/worktree/research/failure-diagnosis-02"
python -B -X utf8 tools/meta_exam.py --private-out "$p/meta-exam-replay.jsonl.gz" --out "$p/meta-exam-replay.json"
python -B -X utf8 "$d/tools/semantic_replay.py" --build-root "$b" --inputs "$p/meta-e3-inputs.jsonl" --out "$p/meta-e3-replay" --paired --quota 3 --run fda03-meta-e3
python -B -X utf8 "$d/tools/semantic_replay.py" --build-root "$b" --inputs "$p/meta-e3-inputs.jsonl" --out "$p/meta-e3-quota1-replay" --mode targeted --quota 1 --run fda03-meta-quota
python -B -X utf8 tools/meta_tamper.py --baseline "$p/meta-e3-replay" --lower-quota "$p/meta-e3-quota1-replay" --fda02-source "$d" --private-out "$p/meta-tamper-replay.jsonl.gz" --out "$p/meta-tamper-replay.json"
python -B -X utf8 -m unittest discover -s tests -p test_meta.py -v
```
