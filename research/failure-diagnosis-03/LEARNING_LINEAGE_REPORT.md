# FDA-03 学习链路

冻结 E3 权重 SHA-256 为 `cab5165ac936b441d2480ab2a1e4d6fc0eb2fd8b625381f7f59003e981569f5d`。所有更新写入独立临时 checkpoint。自然运行、教师给定前置及 Oracle 候选分别标记。局部损失使用冻结 SL01 角色森林实现，逐样本梯度和 实际采用的 SparseAdaGrad 状态保存在本机。

## 历史教师强制复现

实际重新运行了原 36 个缺域、10 个正常对照。46 个输入的角色域、目标、各臂损失和梯度、sham/restore 及输出指纹与 FDA-02 逐项相同。原 36 项的自然域均没有正确目标，联合角色梯度未形成。教师类型前置或注入正确局部候选分别使 31 项产生非零梯度。错注入 0 项。原有 22 项调优再生成的正确角色为 15→15，候选生成 2 项发生改变。冻结历史监督实验沿用原输入及有限角色定义。

## 原生监督路径与最早证据边界

对 985 个 AS-SRL 训练提示的冻结捕获重新计算角色森林目标。985/985 的目标状态计数一致。已计算的正域中有 1 项产生非零角色梯度。

| 原 947 个无已记录目标的提示 | 数量 |
| --- | ---: |
| 已观察到同谓词和锚点的布局，从未捕获匹配角色域 | 830 |
| 未观测到匹配布局或角色域 | 116 |
| 观测到角色域，既有目标评估入口未形成匹配 | 1 |

第一组中 549 项另满足同分句跨度；830 项至少有一个实际布局记录的类型域为空，同分句跨度下这一数字为 549。空类型域在冻结事件发射器中早于角色求解返回。有效证据只覆盖已观察布局。对于未捕获布局的提示，保留搜索受限、未枚举和捕获范围的区别。原生角色标签不充当整图或跨轮问答参考。

## 五例 `source` / `theme` 跨度冲突

五例都复核了原局部 Oracle 域，原 `source` 与正确 `theme` 的 13 对实际选项全部相交。真实 binder 探针先核验目标后过滤域 SHA，再固定前置域 SHA 与同指纹序号。第一版只按 frame/anchor 汇总，把其它正常布局混入对照，因果等级因此降级。这次对照使用同一捕获中的确切调用位置。

| 真实 binder 变体（同一目标调用） | 形成正确联合域 | 非零梯度 |
| --- | ---: | ---: |
| 保留原可选来源槽，保持教师前置 | 0/5 | 0/5 |
| 在隔离布局省略未标注可选来源槽，保持教师前置 | 5/5 | 5/5 |
| 无效同位来源 | 0/5 | 0/5 |
| 省略来源且移除教师前置 | 0/5 | 0/5 |

各臂的因果等级见 `LEARNING_BOUNDARIES.json`，局部结论只适用于该次调用、类型前置及声明域。题目没有来源标签，省略分支没有被加入自然学生。

## 逐样本梯度、聚合与优化

新抽取 48 个旧拟合提示，排除原 B6 46 项。45 项获取可求值的对齐角色域，11 项非零。55 对非零向量的负内积为 0，每对均共享参数。自然面板中移除冲突样本没有适用对象。

重新计算 B6 的隔离教师候选域形成独立 Oracle 对照。31 个非零样本构成 465 对，负内积 85 对。5 个键的贡献符号相反，完全抵消 0 个。逐键聚合前后 L1 抵消比例 26.03%。移除最高负向配对数样本的配对度为 27，等规模删样本对照的配对度为 2。

批量、逐样本重算并更新、移除冲突样本、等规模 sham 均调用冻结优化器。方案保持相同入口权重、稀疏调参键、聚合归一系数和校验面板。逐样本更新在每步用当时权重重新计算损失和梯度。私有记录保存每个样本的梯度键和范数、聚合、参数正则项、裁剪前后、平方累计器及每步 SHA。旧 E3 与每个研究副本均通过独立原文进程重加载。复验回滚与自然预测逐项相同。

## 再生成和泛化

评估依拟合诊断、调优 22、校准 24、独立于 FDA-03 更新的 FDA-02 原面板 60 分组。原 60 项有旧结果，独立性限定于本轮更新和抽取，标注置信度及等价争议沿用历史报告。独立 60 项中，所有研究臂均为正确整图 9/32、误采纳 4 项、问答和控制匹配 10/16。这些口径分别使用可比子集。批量臂有 1 项候选集合变化，逐样本臂为 0 项。154 个输入的回滚复跑均精确匹配冻结 E3。所有自然预测请求只携带原始对话，分开的评分进程读取参考。成功链保留更新后产生的对象、运行结果和参考评分两条输入边。

[历史与复验索引](evidence/LEARNING_LINEAGE.json) · [原生监督前沿](evidence/LEARNING_NATIVE_FANOUT.json) · [自然优化实测](evidence/LEARNING_GRADIENT_EXPERIMENT.json) · [Oracle 冲突优化](evidence/LEARNING_ORACLE_CONFLICT.json)

本机复跑从独立 FDA-03 工作树 `research/failure-diagnosis-03/` 启动。将 FDA_BUILD_ROOT 设为存放 FDA-02 和 FDA-03 的 build 目录。为每次运行选择空输出目录。

```powershell
$b=$env:FDA_BUILD_ROOT
$p="$b/failure-diagnosis-03/private/learning"
$prior="$b/failure-diagnosis-02/worktree/research/failure-diagnosis-02"
python -B -X utf8 "$prior/tools/learning_probe.py" --build $b --output "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_census.py --build $b --out "$p/native-loss-guards-new"
python -B -X utf8 tools/learning_boundaries.py --build $b --out "$p/role-boundaries-new" --reproduction "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_study.py --build $b --out "$p/gradient-study-new" --reproduction "$p/B6-reproduction-new"
python -B -X utf8 tools/learning_oracle_conflict.py --build $b --out "$p/oracle-conflict-new" --reproduction "$p/B6-reproduction-new" --natural-study "$p/gradient-study-new"
```
