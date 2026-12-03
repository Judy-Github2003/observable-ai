# FDA-04A 独立观测、D/D2 注入与配对干预报告

作者：Antigravity（Gemini 4 Neon），2026-12-03。模块版本：`fda04a.v1`。

## 1. 定位与边界

- `fda04a` 位于 `research/gsc-01-pilot/fda04a/`，独立版本化、可脱离主构造器单独调用，不重写 `failure-diagnosis-03`，也不构成 GSC-01 候选生成的前置权限。
- 账本严格记录实际执行事件，包含 7 个阶段：`gsc01_boundary_pos`（词界/POS）→ `gsc01_rule_applicability`（规则适用）→ `gsc01_composition`（组合生成）→ `gsc01_retention_pruning`（保留/剪枝）→ `gsc01_selection`（选择）→ `gsc01_structural_validation`（结构验证）→ `gsc01_legacy_valency_compat`（旧配价兼容）。
- 当 `observe=False` 或轨迹不完整时，诊断器返回 `RECORD_MISSING`（`certainty="NOT_OBSERVED"`），遵循“未观测到不等于不存在”，禁止由参考答案倒填执行轨迹。

## 2. 真实 D / D2 结构注入（零搜索验证）

数据：`data/d_references.jsonl`（24 个新审查完整参考树 + 24 个对应篡改 D2 结构，覆盖 12 类真实故障，每类 2 例）。原始回执见 `evidence/FDA04A_FINAL_SUMMARY.json` 与结果包 `evidence/FDA04A_FULL_RECEIPTS.json`、`evidence/FDA04A_TRIALS.jsonl.gz`。

| 指标 | 实测结果 | 目标 | 状态 |
|---|---|---|---|
| D 参考投影成功 | **24 / 24**（投影失败 0） | — | PASS |
| D 零搜索确认（`search_attempts == 0` 且 `bypassed_search == True`） | **24 / 24** | 全部零搜索 | PASS |
| D 独立结构验证通过 | **24 / 24** | ≥ 18 / 20 | **PASS** |
| D 后置只读配价分布（与结构验证分离） | `UNLICENSED_PREDICATE`: 15，`ADJECTIVAL_PROPERTY`: 2，`LICENSED_MATCH`: 7 | 独立报告 | PASS |
| D 授权最终 `ACCEPT` 数 | **0 / 24** | 0 | PASS |
| D2 零搜索确认 | **24 / 24** | 全部零搜索 | PASS |
| D2 篡改结构拒绝 | **24 / 24**（误通过 0） | 20 / 20 | **PASS** |

12 类 D2 篡改全部 2/2 拒绝：`WRONG_SPAN`、`WRONG_HEAD`、`MISSING_COVERAGE`、`CYCLE_CHILD`、`REUSED_CHILD`、`DUPLICATE_NODE_ID`、`OVERLAPPING_ROLE_BINDING`、`MISSING_REQUIRED_SLOT`、`SCOPE_DROPPED`（删去否定/情态作用域）、`FORGED_EDGE`、`ORPHAN_NODE`、`WORLD_FACT_WRITE`（篡改 `verified_fact=True`）。D/D2 不计入学生自主成绩。

## 3. 开发集配对干预（R3 冻结版）

从 84 条开发集按冻结 SSE-02 L5 真实结果划出 24 失败正例（池中 34 条）、12 成功正例（池中 22 条）、12 负控（池中 22 条），固定词界、POS 与预算（`budget=2048, width=8, top_k=5`）做配对干预：

| 干预维度 | 队列 / 样本数 | 实测结果 | 证据含义 |
|---|---|---|---|
| 旧 SSE-02 L5 vs GSC 无配价 vs GSC+只读许可（失败组） | 24 失败正例 | 旧 L5 正确 **0/24**；GSC 无配价 top-k 出现 **24/24**；GSC+只读许可首选恢复 **24/24**；最终准入未变（`gsc_grants_final_accept=False`）**24/24** | 明确区分候选出现、首选恢复与最终许可不变 |
| 旧 SSE-02 L5 vs GSC（成功组） | 12 成功正例 | 旧 L5 正确 **12/12**；GSC 无配价与 GSC+只读许可均 **12/12**；最终准入未变 **12/12** | 不破坏原有可解结构 |
| 旧 SSE-02 L5 vs GSC（负控组） | 12 负控 | 旧 L5 误接受 **0/12**；GSC 无配价表层完整 **2/12**（均为已登记及物缺宾）；GSC+只读许可误判完整 **0/12**；最终准入未变 **12/12** | 区分表层不及物候选与审定配价缺槽拦截 |
| 通用规则停用与恢复 | 35 例（覆盖实际用到的 `gsc-vp-obj`、`gsc-v-neg`、`gsc-v-vol`、`gsc-vp-cop`、`gsc-vp-exist`、`gsc-v-deg`、`gsc-clause-sv` 等） | 停用后目标失效 **35/35**；账本真实目击 `DISABLED_RULE` **35/35**；恢复后 `trace_id` 字节级精确复原 **35/35** | 证明规则贡献对应真实执行且可逆 |
| 旧配价阻塞诊断隔离 | 22 例未登记动词失败正例 | 旧 SSE-02 L5 原全败；仅注入单动词诊断配价 `V` 覆写后旧 SSE-02 救回 **21/22**（另 1 例尚有旧修饰/词性因素）；GSC 无配价全部恢复 **22/22** 且不授 `ACCEPT` | 证明旧配价门确实是主要阻塞因素，同时不把诊断标签夸大为全部根因 |
| 损坏 POS 敏感性探针（C 臂注入错误 POS） | 15 例（10 失败 + 5 成功） | 目标按预期退化 **15/15**；`trace_id` 与账本变化 **15/15** | 证明记录变化对应真实执行 |

## 4. FDA 证据驱动的开发期修复（共 2 轮，R1 → R3）

所有开发修复严格发生在封存卷运行之前，依据 `evidence/FDA04A_R1_SUMMARY.json` 与 `evidence/DEV_R1_GSC_A_GRADE.json` 的真实轨迹：

1. **修复轮 1**：
   - **证据**：FDA-04A 在 R1 开发集暴露两处通用规则缺陷：(a) `DEV-067`（“桌子上的旧书”，`PHRASE_ONLY` 负例）因词典给 `书` 带有古汉语次要 `VERB` 标签、给 `旧` 带有次要 `NOUN` 标签，R1 构造器无条件将任何跨句 `CLAUSE` 排在跨句 `NP` 之前，导致 1/22 负控误判完整；(b) `DEV-019`（“苹果小王购买了”，错词序）因 `小王` 的次要 `NOUN` 候选丢失了 `PROPN`/`person` 标记，被 `gsc-np-noun-attr` 合并成名词短语。另发现 `：` 冒号未纳入超范围标点且部分短语仍运行了配价检查。
   - **修复**：在 `gsc01/rules.py` 保留专名/人名标记并惩罚语境 `NOUN` 的次要 `VERB` 投影与语境 `ADJ` 的次要 `NOUN` 投影；在 `gsc01/constructor.py` 与 `gsc01/runtime.py` 允许高分跨句 `NP` 排在低分次要词性伪分句之前；补充冒号超范围提示并仅对完整候选运行只读配价对照。
   - **结果**：开发集负控误判完整率从 **4.55% (1/22)** 降至 **0.00% (0/22)**，FDA 负控组 `gsc_free_false_complete` 从 4/12 降至 2/12、`gsc_compat_false_complete` 从 1/12 降至 **0/12**。
2. **修复轮 2**：
   - **证据**：修复轮 1 后复跑开发集发现 `DEV-049`（“飞鸟盘旋”）从首选退到第 2 名（`top1` 由 55/56 降为 54/56，但 `topk` 仍 55/56 —— 典型 FDA `RANKING_FAILURE`）：原因是轮 1 仅对语境 `NOUN` 的次要 `VERB` 降权（0.52），未对语境 `NOUN` 的次要 `ADJ` 对称降权（仍 1.02），导致 `盘旋` 的噪声 `ADJ` 读法胜过 `VERB`。
   - **修复**：在 `gsc01/rules.py` 对语境 `NOUN` 的次要 `VERB`（0.58）与次要 `ADJ`（0.54）做对称降权。
   - **结果**：开发集 `A-GSC` 恢复到 **55/56 (98.21%)** 首选与 top-k，**0/22 (0.00%)** 负控误判，**0** 关键错误；唯一未过正例 `DEV-047`（“船员已经检修了舵机”）经 FDA-04A 明确诊断为 `POS_DOMAIN_GAP`（`舵机` 在冻结词库中为 `X`），且诊断臂 `C-GSC` 达 **56/56 (100%)** 佐证。随后立即在提交 `9f897ee` 冻结代码，未再修改。

## 5. Trace 开关配对等价与耗时

在 44 条开发样本（≤50 条）上按题号哈希交替 `(off, on)` / `(on, off)` 顺序实测（见 `evidence/FDA04A_FINAL_SUMMARY.json`）：

- 功能输出等价（`trace_id_off == trace_id_on`）：**44 / 44 (100%)**
- 截断记录一致：`truncated_off = 1`，`truncated_on = 1`
- 真实耗时（本地 Windows Python 3.13，含词法/POS/构造/验证/只读配价）：
  - Trace OFF：`p50 = 6.5779 ms`，`p95 = 12.9414 ms`，`mean = 7.8403 ms`
  - Trace ON：`p50 = 6.8592 ms`，`p95 = 12.3932 ms`，`mean = 7.9093 ms`
- 开销极低（中位增加 ~0.28 ms），且成功与失败轨迹均完整保留。

## 6. 覆盖盲点与诚实限制

- **不宣称完整因果审计系统**：本轮 FDA-04A 仅覆盖 GSC-01 7 阶段局部结构机会账本与单因子/配对反事实探针，未实现跨模块联合 Shapley/KVA 归因，也未覆盖长难句深递归与多轮会话状态因果。
- **单机复现边界**：全部实验在单机本地复现（无外部网络或模型调用，安装 Python socket 审计钩子，`network_attempts == 0`），尚未经外部独立主机复验（交由 ChatGPT 复核 ZIP 与提交）。
- **POS 域盲点**：当冻结词法侧车返回 `X`（如开发集 `舵机` 或封存卷 5 例未登录主语名词）时，FDA-04A 只能准确归因至 `POS_DOMAIN_GAP`，不能区分“缺词条”与“形态构词规则未覆盖”。
