<!-- 2026-12-11 · Codex · 同步研究交付、证据口径与 GitHub 状态 -->
# Observable AI 项目状态

盘点日期为 2026-12-11（北京时间）。最新已交付研发基线为 [PR #28](https://github.com/Judy-Github2003/observable-ai/pull/28) 的 `gemini/oa-fusion-02`。交付提交是 `e70ba202e42fc6e269402b2396301630ebd5004d`，封存源码提交是 `2074842a60b47b259ddc1dc0ce74bb74aee4d989`。GitHub `main` 的盘点基线是 `9bfd85dd3a3831815946ad7da0234627d24dd2f3`。研究交付、Research Console 审核和 GitHub 合并各有自己的状态。

| 阶段 | 截至盘点的状态 | 已交付范围 |
| --- | --- | --- |
| OA-ABLATION-01 | 先导完成，Research Console `ACCEPTED`，#26 开放且为 Draft | 62 项历史机制复核、24 个先导配置、因果关系矩阵和学习对照。12 月 4 日交付回执记录的是当时的 `REVIEW`，之后研究负责人验收先导并批准后续定向研发。 |
| OA-META-LEARNING-01 | 正式实验交付，Research Console `REVIEW`，#27 开放且为 Draft | X10 已验证有限合同下的自主组合，X09 已验证固定测例上的候选成本差异，X11 交付诊断合同和证据消费链。 |
| OA-FUSION-02 | 正式实验交付，Research Console `REVIEW`，#28 开放且为 Draft | 共享能力网络、Spring Modulith 宿主和两级递归组合。 |
| OA-GCPS-01 | **PROPOSED / TASK PACKAGE PREPARED / NOT EXECUTED** | 研究负责人确认 Gemini 任务包已准备。包的路径、版本与 SHA-256 为 `UNKNOWN`。尚无已交付的 GCPS 实现或实验结果。 |

[项目沿革](../README.history.md) · [架构概览](ARCHITECTURE_OVERVIEW.md) · [研究路线图](RESEARCH_ROADMAP.md) · [研究决策](RESEARCH_DECISIONS.md)

## OA-ABLATION-01（2026-12-04）

候选来自 OA-FUSION-01R 封存源码 `4728f7fe253330d443d3ae690f16d7d5cd218a1d`，按 #25 的观察工程交接运行。正式先导完成 24/24 个配置，其中普通批次 12 × 333 条，DMRV 专用 6 × 12 条，学习批次 6 × 114 条。P0 冻结核验的 7 次既有评估器进程单列。历史总账逐项复核 62 项机制，其中 22 项实见执行、21 项实见普通请求执行、9 项在普通请求中有产物被另一机制严格消费。普通与学习臂共核验 18,976 条运行内先产后用、操作 ID 匹配的边。运行、消费、配置总效应和局部协同分别需要对应证据。[先导报告](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/START_REPORT.md) · [62 项机制账本](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/MECHANISM_MATURITY_LEDGER.tsv)

| 面板 | 实测结果 | 可识别范围 |
| --- | --- | --- |
| X01，STCN-SEG × SSE-LEX | 00/10/01/11 的 13 个事前词库机会正确数为 13/13/0/11，全部 72 案正确数为 48/48/24/46。 | 已见配置交互。现有追踪提供路径和词项哈希，缺选中词界与词类的直接读回。 |
| X04，SL2-STATE × L2G-BRIDGE | 24 个双转移机会为 0/0/0/24，全部 72 案为 24/24/48/72。默认臂有 72 条桥接到形式执行的严格边。 | 双转移的 +100 个百分点是串行依赖路径的配置总效应。局部协同需引入同端点、可合法运行的替代桥后检验。 |
| IOC | 密度目标默认 24/24、关闭 0/24。48 条跨对象或零体积负例无误放行，默认臂见 48 条假设事实到 IOC 的严格输入边。 | 验证有界密度入口的提供者依赖与关闭后的安全处置。 |
| PG | 新正例默认和关闭均 0/48。默认均为 `RESOURCE_LIMIT`。历史冻结对照默认、关闭、恢复为 12/12、0/12、12/12。 | 新例每题 5 个观测，超过冻结候选上限 4 个，且部分生成常数超出 −2 至 3。支持域中新任务的机制贡献留待专门测量。 |
| DMRV 普通入口 | 默认 0/18、固定二元 6/18，每题候选 8 对 44。 | 路由和搜索空间同时变化，普通入口没有反馈参数。 |
| DMRV 专用对照 | 全局无反馈/有反馈 3/12、6/12，上下文无反馈/有反馈 3/12、8/12，固定二元 6/12、恢复 8/12。上下文与全局反馈分别搜索 332、528 个候选。 | 上下文与反馈配置交互 +16.7 个百分点，描述性簇区间 −16.7 至 +50.0。反馈来自事前独立真值表，证据限于专用入口。 |
| 学习对照 | 相同目的与样本下，V2 与历史有限谓词的合取均 48/48，析取为 0/48 与 48/48。每目的生成候选 50 对 90。 | 已测合取中 V2 候选更少，已测析取由历史路线覆盖。单一训练剂量无法估计样本效率曲线。 |

[因果关系矩阵](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/CAUSAL_RELATION_MATRIX.tsv) · [学习对照数据](https://github.com/Judy-Github2003/observable-ai/blob/0938172a043919320691eab477bdce828d80359f/oa-ablation-01/LEARNING_COMPARATIVE_EFFICIENCY.tsv) · [PG 冻结源码预算](https://github.com/Judy-Github2003/observable-ai/blob/4728f7fe253330d443d3ae690f16d7d5cd218a1d/oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/HistoricalProgramLearning.kt#L45-L58)

## OA-META-LEARNING-01（2026-12-04）

- **X10 自主组合。** 自主组与人工参考各 16/16，同签名和同类型合同下的新目标 `inspectionMetric` 各 8/8。空状态、仅 A、仅 B、从头学 C 四组各 0/16。自主组执行 16 个组合，日志记录 32 次实际父能力消费。C v1 依赖 A v1 与 B v1，撤销 A v1 后阻断，恢复内容相同的 A v2 后旧 C 仍阻断，显式登记 C v2 后用 A v2 与 B v1 恢复执行。新目标与原目标还共享任务语义。从头学 C 使用监督样本，A 与 B 由教师提供叶程序，现有比较尚不能估计样本效率。[X10 与 X09 正式评估](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/X10_X09_EVALUATION.md)
- **X09 策略学习。** 固定、随机、全局反馈、上下文反馈正确率依次为 8/16（50%）、6/16（37.5%）、8/16（50%）、8/16（50%），评估候选总数依次为 704、360、256、256。两反馈组相对固定组节约 448 个评估候选（63.6%），同时少对 4 条二元题、增对 4 条奇偶题。两组均全选 `ADD_PARITY3`，本批未观察到上下文增益。训练另外使用 800 个候选和 32 条反馈，随机对照只有一个种子，尚未验证跨题族或跨任务的学习策略迁移。[X10 与 X09 正式评估](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/X10_X09_EVALUATION.md)
- **X11 诊断辅助。** 两个真实开发失败分别走真实、遮蔽、等逻辑预算 sham，共 6 份回执，核对 18 条生产与消费连线。真实组 2/2 把与独立真因一致的粗粒度阶段贯穿 FDA、KVA-EBP 和 MRX 建议，遮蔽与 sham 各 0/2 并停止。回执中训练样本、修订和学习状态写入均为 0。当前证据终点为有预算的行动建议，自主根因识别、修复效果和诊断驱动学习收益仍待验证。[X11 合同、对照和证据](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/X11_DIAGNOSTIC.md)
- **PG 支持域复验。** 48 条支持域新请求全对，历史原样超预算 48 条全安全拒绝。证据覆盖有界程序族，开放式程序学习、跨签名能力组合和自主选择学习方法均待验证。[正式报告](https://github.com/Judy-Github2003/observable-ai/blob/a1c80d430807ab230d542b5c910547d49d31c8f3/oa-meta-learning-01/START_REPORT.md) · [冻结源码目录](https://github.com/Judy-Github2003/observable-ai/tree/96f6ce0d5e1d41b5e2ffffd9c63e260698f55f7c/oa-fusion)

## OA-FUSION-02（2026-12-04）

纯 Kotlin 的 `contract`、`kernel`、`language`、`runtime` 承担类型契约、规则执行、语言处理和共享能力调度。Spring 的 `observation`、`providers`、`spring` 承担依赖注入、模块边界、生命周期事件消费和宿主观测。非网络 Spring 宿主实测注册 9 个 `MechanismProvider` Bean（8 个核心、1 个条件启用扩展）。JDK 27 上的 Spring Modulith 校验通过 7 个无环逻辑模块。[Spring 实现与验证](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/SPRING_IMPLEMENTATION.md)

| 验证 | 冻结候选实测 |
| --- | --- |
| 内部测试 | **37/37**，内核 20、语言 12、运行时 3、Spring 2。 |
| A1–A4 | **通过**。A1 共享能力网络独立判分 18/18，A2 扩展开关有正负控，A3 两宿主的状态、值、原因 **18/18** 一致，A4 真实 Modulith 校验通过。 |
| A5–A7 | **通过**。A5 三次真实提交得到三次缓存失效与三次审计，失败撤销零误发，人工重放验证幂等，重开 SQLite 状态持久。A6 四域冻结核心示例一致，篡改负控安全拒绝。A7 各宿主轨迹输出开关两侧均为 18/18 输出一致。 |
| A8 | **通过**。热工链一级 `C = A + B` 6/6，二级 `E = C + D` 8/8，两级实际父消费证据 8/8。撤销 `A@1` 阻断 `C@1` 和 `E@1`，恢复 `A@2` 后旧组合仍阻断，显式重绑 `C@2`、`E@2` 后独立进程重开 8/8，固定版本为 `A@2/B@1/C@2/D@1`。另一条配额链二级组合 6/6，同合同竞争候选安全拒绝。 |

A1–A8 的通过结论出自冻结后的正式第二轮。首轮 P12 评估器预期字符串有笔误，A1 记录为 17/18。修正只发生在独立评估器，原始失败记录与冻结源码、双 JAR 均保留。独立评分器通过子进程执行候选，使用同一主机和文件系统。[总评估报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/EVALUATION_REPORT.md) · [两级组合报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/COMPOSITION_REPORT.md) · [JUnit 回执](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evidence/JUNIT_TEST_RECEIPT.json)

### 结果口径

1. **机制规模。** 48 是 A1 开启轨迹的 Spring 批次中不同的运行时 `mechanism` 键数，涵盖语法规则子键等。历史机制总账逐项对应 62 项，覆盖度须按账本对应关系另审。[正式评估器](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evaluators/run_oa_fusion_02_eval.py#L174-L195) · [历史总账](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/FUSION_LEDGER.tsv)
2. **事件与严格消费。** 91 是 P16/P17 中按五种机制标签筛出的事件行数。严格消费需逐条匹配生产顺序和实际输入引用。可核验的例子包括 P16 的 L2G `out/678` 被 ES-FORMAL 的序号 684 消费，以及 P17 的 `out/921` 被序号 927、934 引用。A1 未单列该批的严格消费总边数，记为 `UNKNOWN`。[正式评估器](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evaluators/run_oa_fusion_02_eval.py#L174-L195) · [Spring 原始轨迹](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evidence/eval-run/parity_spring_trace.tsv)
3. **递归深度。** 封存源码的 `maxRecursionLevel` 为 **4**，是候选的代码边界。A8 正式证据覆盖 **两级**二元组合。第三级、第四级以及有分支的通用程序图仍待验证。[封存源码](https://github.com/Judy-Github2003/observable-ai/blob/2074842a60b47b259ddc1dc0ce74bb74aee4d989/oa-fusion/kernel/src/main/kotlin/oa/fusion/kernel/MetaComposition.kt#L102-L111) · [A8 证据](https://github.com/Judy-Github2003/observable-ai/tree/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evidence/eval-run/a8_recursive)
4. **提交后事件。** A5 证明 SQLite 提交后在进程内发布 Spring 事件并幂等消费。SQLite 重开证明持久状态可读，人工重放证明消费者可去重。进程崩溃后的可靠事件补发仍待验证。[事件实现与边界](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/SPRING_IMPLEMENTATION.md)
5. **FDA 成本。** A7 验证有无 `--trace` 文件输出时业务结果相同，开启时双宿主各写 1,845 条事件。内部事件生成、引用和内容散列仍有成本，完整观测开销在该口径下为 `UNKNOWN`。报告记录的一次双宿主计算耗时为 CLI 237.652 ms、Spring 244.127 ms，端到端为 447.76 ms、1815.86 ms。[评估报告](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/EVALUATION_REPORT.md)

## GitHub 交付链

2026-12-11 核验时，以下 PR 均开放、均为 Draft、均未合并。表中的 base 对应上一行 head，首行承接 #21 head `fe99036110945e150d67592b9d83836cbd6248ea`。head 提交之间的 Git 祖先关系另用 `git merge-base --is-ancestor` 核验。这个链表示交付的 Git 依赖，OA-ABLATION-01 的实验候选仍取自 #24 封存源码。

| PR | 创建日 | Base | Head | 完整 head 提交 |
| --- | --- | --- | --- | --- |
| [#22](https://github.com/Judy-Github2003/observable-ai/pull/22) GSC-01-PILOT | 12-03 | `research/sse-02-lexical` | `research/gsc-01-pilot` | `f57bb6962acf372322a605d7e4f525424fedc82d` |
| [#23](https://github.com/Judy-Github2003/observable-ai/pull/23) OA-FUSION-01 | 12-04 | `research/gsc-01-pilot` | `research/oa-fusion-01` | `bba59840e26b42dd6624ba62cbb82f8ac2e31cec` |
| [#24](https://github.com/Judy-Github2003/observable-ai/pull/24) OA-FUSION-01R | 12-04 | `research/oa-fusion-01` | `research/oa-fusion-01r` | `4728f7fe253330d443d3ae690f16d7d5cd218a1d` |
| [#25](https://github.com/Judy-Github2003/observable-ai/pull/25) OA-OBSERVATION-01 | 12-04 | `research/oa-fusion-01r` | `research/oa-observation-01` | `da0f6153f62a12980aa488741bcbf27cdd47af20` |
| [#26](https://github.com/Judy-Github2003/observable-ai/pull/26) OA-ABLATION-01 | 12-04 | `research/oa-observation-01` | `codex/oa-ablation-01` | `0938172a043919320691eab477bdce828d80359f` |
| [#27](https://github.com/Judy-Github2003/observable-ai/pull/27) OA-META-LEARNING-01 | 12-04 | `codex/oa-ablation-01` | `codex/oa-meta-learning-01` | `a1c80d430807ab230d542b5c910547d49d31c8f3` |
| [#28](https://github.com/Judy-Github2003/observable-ai/pull/28) OA-FUSION-02 | 12-04 | `codex/oa-meta-learning-01` | `gemini/oa-fusion-02` | `e70ba202e42fc6e269402b2396301630ebd5004d` |

```mermaid
flowchart LR
  P21["#21 head · SSE-02 lexical"] --> P22["#22 · GSC-01 Pilot"] --> P23["#23 · Fusion-01"] --> P24["#24 · Fusion-01R"] --> P25["#25 · Observation-01"] --> P26["#26 · Ablation-01"] --> P27["#27 · Meta-Learning-01"] --> P28["#28 · Fusion-02"]
  P24 -. 冻结实验候选 .-> P26
```

#22 还含 `f4b2af030eade7ffc36f380f2fdfe5418f986471` 与 `9f897eef9ba6086bc0d35eb5541425430f49361f`。#27 的冻结候选源提交为 `96f6ce0d5e1d41b5e2ffffd9c63e260698f55f7c`，#28 的冻结候选源提交为 `2074842a60b47b259ddc1dc0ce74bb74aee4d989`。[#22 提交](https://github.com/Judy-Github2003/observable-ai/pull/22/commits) · [#27 提交](https://github.com/Judy-Github2003/observable-ai/pull/27/commits) · [#28 提交](https://github.com/Judy-Github2003/observable-ai/pull/28/commits)

## 工程资产与完整性

文档工作树建立前，本机登记 50 个本地分支、35 个 `origin` 远端跟踪分支（另有 `origin/HEAD` 符号引用）和 28 个 worktree。19 个 worktree 干净、3 个有未提交内容、6 个登记路径缺失。GitHub 直接查询返回 40 个远端 head。原主目录有 6 个已跟踪文件改动和 327 个未跟踪条目，未跟踪条目按 Git 默认目录聚合；已有改动未纳入文档交付。

据交接说明，历史构建临时产物曾清理。现场盘点确认 `build/` 和下表冻结资产仍存在。此前清理范围及其余历史临时 JAR、日志和测试产物的可用性为 `UNKNOWN`。下表 ZIP 的本机重算 SHA-256 与 GitHub Release 资产摘要一致。双 JAR 在本机可重算，SHA-256 与冻结回执一致。本轮只读核验，历史分数源自对应报告。

| 资产 | 字节数 | SHA-256 |
| --- | ---: | --- |
| [OA_ABLATION_01_RESULT_2026-12-04.zip](https://github.com/Judy-Github2003/observable-ai/releases/tag/oa-ablation-01-2026-12-04) | 60,667,106 | `adc5b2f1b0f9588be104daf977ef481907a699a08e8878ffb62f04dda3219cfd` |
| [OA_META_LEARNING_01_RESULT_2026-12-04.zip](https://github.com/Judy-Github2003/observable-ai/releases/tag/oa-meta-learning-01-2026-12-04) | 48,439,466 | `49895e9a66587a441d30bef79b123844abc209ab16c1c914bd01379ef5980a8d` |
| [OA_FUSION_02_RESULT_2026-12-04.zip](https://github.com/Judy-Github2003/observable-ai/releases/tag/oa-fusion-02-2026-12-04) | 48,526,821 | `5bb96ee650be125bdb08e661405d16c27b489e03db69b2c4f11f280aef0a4917` |
| Fusion-02 CLI `oa-fusion-runtime.jar` | 16,443,277 | `2bdb8f93b0ac1b19ff7497ddacb79dd32dd4d78917e71020ea40d5179d098319` |
| Fusion-02 Spring `oa-fusion-spring.jar` | 34,473,800 | `a733dea62fe8ebcf702f9b93c42b046bacbd7bc17d4bc7000da935350a1c635e` |

OA-FUSION-02 的包内 `SHA256SUMS.txt` 与 ZIP 验证回执提供文件级校验。SQLite 历史基线的前后一致性属于原实验核验记录。[Fusion-02 封存回执](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evidence/CANDIDATE_SEAL.json) · [ZIP 校验回执](https://github.com/Judy-Github2003/observable-ai/blob/e70ba202e42fc6e269402b2396301630ebd5004d/oa-fusion-02/evidence/OA_FUSION_02_RESULT_2026-12-04.verification.json)
