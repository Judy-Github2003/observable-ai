# GSC-01-PILOT / FDA-04A 小型独立研发试验总结报告

日期：2026-12-03。  
真实贡献者记录（如实归属）：
- R0 基线核验、Console 授权登记、预登记文档（`PREREGISTRATION.md`）与 `tools/registry_check.py`（提交 `f4b2af0`）：Antigravity（Claude Opus 5.5）。
- R1–R4 核心构造器 `gsc01`、独立验证器、独立观测模块 `fda04a`、开发集与 D/D2 参考、独立标注子 Agent（封存卷）、开发修复与冻结（提交 `9f897ee`）、封存考试执行、历史抽查与归档：Antigravity（Gemini 4 Neon，因前一模型达到配额后由研究者指示继续）。

## 1. 起点、冻结资产与权限核验（R0）

- 冻结 SSE-02 基线提交：`fe99036110945e150d67592b9d83836cbd6248ea`（PR #21 草稿未合并）。
- 基线原包：`SSE_02_LEX_GRAM_01_RESULT_2026-12-03.zip`，本机复核 SHA-256 = `dff0b467fb73520dd1b0260323022cc260d85f257032605660eceef3554b3da0`，111 项 ZIP 条目（`MANIFEST.json` 109 项 + `SHA256SUMS.txt` + `MANIFEST.json`）逐项散列 0 失配，CRC PASS。
- 任务包提交：`a2859ec402fd5488eb2c6ca72062a5b1c8b56978`，`GSC01_FDA04A_PILOT_TASK.md` SHA-256 = `fa6725d4ca82a7166f968bb4000d16366892bb529d3691d6400428381590058d`。
- Research Console 状态门禁：通过受控登记脚本录入负责人授权并运行 `console_cli.py preflight --task GSC-01-PILOT`，返回 `AUTHORIZED: GSC-01-PILOT`，`workstate.ok = true`。
- 独立工作树：自 `fe99036` 创建新分支 `research/gsc-01-pilot`。未复制 5GB 数据库，未重新生产词库，未修改任何旧源码、旧数据、旧评分器、模型权重或生产默认路由。

## 2. 核心假设检验结论

**假设**：给定正确词界与足够词性证据，不经逐词配价许可，也能构造正确完整的表层句法及基础主干候选；候选存在与最终合规可分离，独立结构能力可迁移至未登记动词。

**实测结论（小试级别，非全量 2030 毕业结论）**：在 **120 条新封存独立考试**（80 正例含 48 个未登记现代中文动词、30 结构负例、10 歧义/边界）上，所有预设小试目标均达到（**`PASS`**）：
- 学生主臂 **`A-GSC`** 在完全未见过题面的 48 个未登记动词正例上，首选结构与主干精确率从冻结 SSE-01 (`A-L0`) **0.00% (0/48)** 与冻结 SSE-02 (`A-L5`) **0.00% (0/48)** 提升至 **95.83% (46/48)**；纯无配价模式 `A-GSC-FREE` 在正例上得分完全一致（95.83%），直接证实候选构造不依赖配价表。
- 全卷正例 top-k（k=5）完整匹配召回 **90.00% (72/80)**（门槛 ≥80%），首选主干精确 **90.00% (72/80)**（门槛 ≥65%），修饰绑定 micro F1 **0.9605**（Precision 1.0000，Recall 0.9241）。
- 结构负例误判完整率 **3.33% (1/30)**（门槛 ≤5%）；已接受/完整声明的否定、意愿、情态与世界事实关键错误 **0**（门槛 = 0；对比旧 `A-L0` 3 例、`A-L5` 2 例）；GSC 授予最终 `ACCEPT` 数 **0**。
- 与 `A-L0` 相比，正例净改善 **+48 题、0 退化**，负例改善 **+2 题、0 退化**；与 `A-L5` 相比，正例净改善 **+46 题、0 退化**，负例改善 **+1 题、0 退化**。
- 同步独立升级的 `FDA-04A`：D 注入 **24/24** 零搜索通过（目标 ≥18/20），D2 篡改 **24/24** 零搜索拒绝（目标 20/20），44 例 trace 开关 **100% 功能等价**。

## 3. 最小公开探针结果（22 条，含全部 §6 必跑项与新增对照）

完整 JSON 见 `evidence/PUBLIC_PROBES_SUMMARY.json`（均取自冻结前 R3 最终版实跑输出）：

| 编号 | 输入文本 | 预期 | 冻结 SSE-02 L5 | A-GSC（自主 POS） | B-GSC（自主分词冒烟） |
|---|---|---|---|---|---|
| DEV-001 | 小王购买了苹果 | 正常 SVO（已登记） | ACCEPT `transitive(小王,购买,[苹果])` | `COMPLETE_CLAUSE` / `LICENSED_MATCH` / `UNRESOLVED` | `COMPLETE_CLAUSE` |
| DEV-002 | 小王睡觉 | 正常 SV（已登记） | ACCEPT `intransitive(小王,睡觉)` | `COMPLETE_CLAUSE` / `LICENSED_MATCH` / `UNRESOLVED` | `COMPLETE_CLAUSE` |
| DEV-003 | 调查组曾实地查验堤坝 | 正常 SVO（未登记） | UNRESOLVED（无主干） | `COMPLETE_CLAUSE` `查验[TIME:曾,MANNER:实地]` / `UNLICENSED_PREDICATE` / `UNRESOLVED` | `COMPLETE_CLAUSE` |
| DEV-004 | 作者修订过讲义 | 正常 SVO（未登记） | UNRESOLVED（无主干） | `COMPLETE_CLAUSE` `修订(作者,讲义)` / `UNLICENSED_PREDICATE` / `UNRESOLVED` | `COMPLETE_CLAUSE` |
| DEV-005 | 我吃了小王的两个红色苹果 | 正常 SVO + 3修饰 | ACCEPT（3 修饰） | `COMPLETE_CLAUSE` `苹果[POSSESSOR:小王,QUANTITY:两个,ATTRIBUTE:红色]` | `COMPLETE_CLAUSE` |
| DEV-006 | 床前有明月的光 | 正常存在句 | ACCEPT `existential(床,有,[光])` | `COMPLETE_CLAUSE` `EXISTENTIAL(床,有,[光])` `光[POSSESSOR:明月]` | `COMPLETE_CLAUSE` |
| DEV-007 | 这台机器不牢靠 | 词内否定 | ACCEPT **但丢失否定（asserted）** | `COMPLETE_CLAUSE` `PROPERTY(机器,不牢靠)` **`scopes=[NEGATION]`** | `COMPLETE_CLAUSE` |
| DEV-008 | 我想购买桂花 | 意愿非已发生 | ACCEPT `scope=volition` | `COMPLETE_CLAUSE` `TRANSITIVE(我,购买,[桂花])` **`scopes=[VOLITION]`** | `COMPLETE_CLAUSE` |
| DEV-009 | 小王的苹果 | 负控（短语） | REJECT | `PHRASE_ONLY`（`claim=False`, `REJECT`） | `PHRASE_ONLY` |
| DEV-010 | 购买了苹果 | 负控（缺主语） | REJECT | `MISSING_SUBJECT`（`claim=False`, `REJECT`） | `MISSING_SUBJECT` |
| DEV-011 | 床前明月光 | 负控（退回规范化） | REJECT | `ILL_FORMED`（`claim=False`, `REJECT`） | `ILL_FORMED` |
| DEV-012 | 小王购买了 | 负控（教学缺宾） | REJECT `REQUIRED_ARGUMENT_MISSING` | 表层 SV 生成 → 只读许可 `MISSING_REQUIRED_SLOT:object` → `claim=False`, `REJECT` | `MISSING_REQUIRED_OBJECT` |
| DEV-013 | 仓库的控制器不够稳固 | 拆分否定 | ACCEPT **但丢失否定（asserted）** | `COMPLETE_CLAUSE` `PROPERTY(控制器,稳固)` `DEGREE:不够` **`scopes=[NEGATION]`** | `COMPLETE_CLAUSE` |
| DEV-014 | 不锈钢是材料 | 非否定“不”名词 | ACCEPT `copula` | `COMPLETE_CLAUSE` `COPULA(不锈钢,是,[材料])` **`scopes=[ASSERTED]`（不误否）** | `COMPLETE_CLAUSE` |
| DEV-015 | 我打电话 | 残余搭配探针 | ACCEPT `transitive(我,打,[电话])` | `COMPLETE_CLAUSE` `TRANSITIVE(我,打,[电话])`（标注 `residual_collocation=True`） | `COMPLETE_CLAUSE`（分词`打电话`） |
| DEV-016 | 小王昨天购买的两个红色苹果被小李放置在桌子上 | 长句边界 | ACCEPT（旧含关系从句规则） | `ILL_FORMED`（部分被动结构保留，`claim=False`，不要求通过） | `ILL_FORMED` |
| DEV-017 | 石头购买苹果 | 常识异常但合语法 | ACCEPT | `COMPLETE_CLAUSE` `TRANSITIVE(石头,购买,[苹果])` | `COMPLETE_CLAUSE` |
| DEV-018 | 技术员仔细校对了图纸 | 未登记动词对照 | UNRESOLVED（无主干） | `COMPLETE_CLAUSE` `校对[MANNER:仔细]` / `UNLICENSED_PREDICATE` | `COMPLETE_CLAUSE` |
| DEV-019 | 苹果小王购买了 | 错词序对照 | UNRESOLVED | `ILL_FORMED`（`claim=False`, `REJECT`） | `ILL_FORMED` |
| DEV-020 | 这批计划需要调整 | 词性歧义对照 | ACCEPT `需要(计划,调整)` | `COMPLETE_CLAUSE` `TRANSITIVE(计划,需要,[调整])`（5 候选） | `COMPLETE_CLAUSE` |
| DEV-021 | 小王修理了 | 缺宾最小对（负） | REJECT | `MISSING_REQUIRED_OBJECT`（`claim=False`, `REJECT`） | `MISSING_REQUIRED_OBJECT` |
| DEV-022 | 小王修理了机器 | 缺宾最小对（正） | ACCEPT | `COMPLETE_CLAUSE` `TRANSITIVE(小王,修理,[机器])` | `COMPLETE_CLAUSE` |

## 4. 开发集演进与冻结（84 条，R1 → R3）

开发集（56 正例含 36 未登记 / 31 未登记动词 / 33 含修饰，22 负例，6 边界；与封存卷文本哈希重叠 **0**）演进（详见 `evidence/DEV_ROUNDS.json`）：
- 基线 `A-L5`：正例首选主干 **44.64% (25/56)**，未登记动词 **0.00% (0/31)**，负例误完整 **4.55% (1/22)**，关键错误 **3**。
- `R1 A-GSC`：正例 top-k/首选 **98.21% (55/56)**，未登记动词 **96.77% (30/31)**，负例误完整 **4.55% (1/22)**，关键错误 **0**。
- `R3 A-GSC`（2 轮 FDA-04A 证据驱动通用修复后冻结于提交 `9f897ee`）：正例 top-k/首选 **98.21% (55/56)**，未登记动词 **96.77% (30/31)**，负例误完整 **0.00% (0/22)**，关键错误 **0**，最终 `ACCEPT` **0**。诊断 `C-GSC` 达 **100.0% (56/56)**，证实唯一开发漏收 `DEV-047`（`舵机`=`X`）源于 `POS_DOMAIN_GAP`。

## 5. 新封存独立考试结果（120 条，有限独立评估）

- **数据与隔离声明**：120 条（80 正例：57 未登记谓词含 48 未登记动词、52 含修饰、10 组最小对比；30 负例：8 短语、8 缺主语、6 缺必选宾语、8 病句；10 边界：5 歧义、5 超范围）由独立标注子 Agent 在开发前/开发期间编写并冻结（`sealed.inputs.jsonl` SHA-256 = `7ff9f328e79fcbf09c3ebcc3d2451668f6065f445955ce301ed1c2859b31a7c8`，`sealed.reference.jsonl` SHA-256 = `6d2e207d309ac112c231c26f67efe05c761a139a581a7dabb8c741483f49b5c6`）。因同机同文件系统无法实现 OS 级隔离，诚实降级为**有限独立评估**；开发者在冻结提交 `9f897ee` 与评分完成前未读取任何封存句面与答案，且评分后未对 `gsc01/` 或评分器作任何修改。
- **离线证明**：所有预测在独立进程执行，只读 `sealed.inputs.jsonl`（除诊断臂 C），启动时安装 Python `sys.addaudithook` 禁止一切 `socket.*` 事件，所有回执 `network_attempts == 0`、`teacher_answers_read == false`（A/B 臂）。

### 5.1 同卷主比较（5 项必评维度）

| 指标 | A-L0（冻结 SSE-01） | A-L5（冻结 SSE-02） | **A-GSC（学生主臂）** | A-GSC-FREE（纯无配价） | C-GSC（诊断，非学生） | 小试目标 |
|---|---|---|---|---|---|---|
| (i) 正例 top-k (k=5) 完整召回 | N/A（无候选森林） | N/A（无候选森林） | **90.00% (72/80)** `[81.5%, 94.8%]` | 90.00% (72/80) | 92.50% (74/80) | ≥ 80% (**PASS**) |
| (i) 正例 top-k 主干召回 | N/A | N/A | **90.00% (72/80)** | 90.00% (72/80) | 93.75% (75/80) | — |
| (ii) 正例首选主干精确 | 30.00% (24/80) | 32.50% (26/80) | **90.00% (72/80)** `[81.5%, 94.8%]` | 90.00% (72/80) | 93.75% (75/80) | ≥ 65% (**PASS**) |
| (ii) 正例首选完整精确（含修饰） | 16.25% (13/80) | 17.50% (14/80) | **90.00% (72/80)** | 90.00% (72/80) | 92.50% (74/80) | — |
| (iii) 修饰绑定 micro P / R / F1 | 0.645 / 0.253 / **0.364** | 0.647 / 0.278 / **0.389** | **1.000 / 0.924 / 0.961** (73/73/79) | 1.000 / 0.924 / 0.961 | 0.986 / 0.911 / 0.947 | — |
| (iii) 含修饰正例逐题修饰精确 | 13.46% (7/52) | 15.38% (8/52) | **90.38% (47/52)** | 90.38% (47/52) | 90.38% (47/52) | — |
| (iv) 结构负例误判完整（完整声明） | 10.00% (3/30) | 6.67% (2/30) | **3.33% (1/30)** `[0.6%, 16.7%]` | 23.33% (7/30)* | 0.00% (0/30) | ≤ 5% (**PASS**) |
| (iv) 结构负例纯句法完整（不含只读许可） | 10.00% (3/30) | 6.67% (2/30) | 23.33% (7/30)* | 23.33% (7/30)* | 20.00% (6/30)* | 单列报告 |
| (v) 最终 `ACCEPT` 总数 | 31 | 31 | **0** | **0** | **0** | 0 (**PASS**) |
| (v) 非正例错误接受（`ACCEPT`） | 12.50% (5/40) | 10.00% (4/40) | **0.00% (0/40)** | 0.00% (0/40) | 0.00% (0/40) | 0 (**PASS**) |
| 关键作用域 / 事实错误 | **3** (`S039,S064,S075`) | **2** (`S039,S064`) | **0** | **0** | **0** | 0 (**PASS**) |
| 正例安全失败（未作完整声明） | 67.50% (54/80) | 66.25% (53/80) | **8.75% (7/80)** | 8.75% (7/80) | 5.00% (4/80) | 单列报告 |

*\*注：`A-GSC` 纯句法完整 7/30 中，6 例正是 `MISSING_REQUIRED_OBJECT`（表层 SV 候选在无配价模式下合法生成，由后置只读审定配价 6/6 精准拦截为 `MISSING_REQUIRED_SLOT:object`），另 1 例为 `ILL_FORMED` 病句（见 §5.3 事后分析）。*

### 5.2 分层表现（实际分母）

| 分层（正例首选主干精确） | 分母 | A-L0 | A-L5 | **A-GSC** | C-GSC（诊断） |
|---|---|---|---|---|---|
| 已登记谓词正例 | 23 | 73.91% (17/23) | 73.91% (17/23) | **73.91% (17/23)** | 86.96% (20/23) |
| 未登记谓词正例（全部，含形容词） | 57 | 12.28% (7/57) | 15.79% (9/57) | **96.49% (55/57)** | 96.49% (55/57) |
| **未登记动词正例（VERB-only）** | **48** | **0.00% (0/48)** | **0.00% (0/48)** | **95.83% (46/48)** | **95.83% (46/48)** |
| 含修饰正例 | 52 | 34.62% (18/52) | 38.46% (20/52) | **88.46% (46/52)** | 90.38% (47/52) |

`A-GSC` 配价状态分布（120 题）：`UNLICENSED_PREDICATE` 50，`NOT_APPLICABLE` 35，`LICENSED_MATCH` 19，`ADJECTIVAL_PROPERTY` 9，`MISSING_REQUIRED_SLOT` 6，`VALENCY_MISMATCH` 1；最终准入分布：`UNRESOLVED` 82，`REJECT` 38，`ACCEPT` **0**。  
`A-GSC` 延迟（含词法/POS/构造/验证/只读配价/FDA 账本）：`p50 = 34.10 ms`，`p95 = 105.79 ms`（120 题总计 26.71 s）。  
`B-GSC` 自主分词冒烟（前 20 题封存输入，不重训，仅复用冻结 SSE-02 分词）：13 `COMPLETE_CLAUSE`、2 `PHRASE_ONLY`、1 `MISSING_SUBJECT`、2 `MISSING_REQUIRED_OBJECT`、2 `ILL_FORMED`，耗时 21.39 s，0 网络调用。

### 5.3 事后失败归因（只读分析，不修改冻结代码或重跑）

`A-GSC` 在 120 条封存卷上共 8 例正例未过与 1 例负例误判完整：
1. **5 例正例 `POS_DOMAIN_GAP`**（`GSC01-S020, S105, S106, S111, S112`）：首词元 `t0` 在冻结词库中为 `X`（OOV 专名/名词），`A-GSC` 安全未决（`safe_failure`），`C-GSC` 5/5 立即恢复。
2. **3 例正例结构/词类边界**（`S016` 处所实体主语“茶馆有屏风”被判 `EXISTENTIAL` 而参考标 `POSSESSIVE`；`S019` 处所名词“仓库”作无“的”定语被 `gsc-np-noun-attr` 处所守卫拦截；`S043` 量词“口”未在闭集量词表且“不粘锅”不在冻结词库名词中）。
3. **1 例负例误判完整**（`GSC01-S090`）：病句含悬空“在+了”，`A-GSC` 按 `在` 的动词读法生成表层 `TRANSITIVE`（只读许可报 `VALENCY_MISMATCH` 而非 `MISSING_REQUIRED_SLOT`）；`C-GSC` 标定 `在=ADP` 后负例误判降至 **0/30**。

## 6. 默认路线历史回归抽查与资产审计

执行脚本 `tools/smoke_history.py`，原始回执见 `evidence/HISTORICAL_SPOT_CHECK.json`（**声明：仅为有界抽查，不宣称 2030/770 全量回归**）：
- **24 条历史结构面板**（`published-24-A`，冻结 SSE-02 L5 默认路线）：**24/24** `trace_id` 精确一致，**24/24** `admission` 精确一致，0 差异。
- **39 条历史对话面板**（`legacy39`，97 轮，未改动 E3 默认路线）：**39/39** 逐轮输出精确一致，0 差异。
- **旧文件哈希与 `git diff`**：冻结 SSE-02 全部 8 个 `.py` 源码文件 SHA-256 与基线回执 8/8 精确一致；`git diff --name-only fe99036` 确认 **0 个文件修改在 `research/gsc-01-pilot/` 之外**。

## 7. 实际修改清单与合规确认

- **新增目录**：仅新增 `research/gsc-01-pilot/`（含 `gsc01/`、`fda04a/`、`data/`、`tools/`、`tests/`、`delivery/`、`evidence/` 及文档）。
- **是否修改旧源码/旧评分器/旧数据/冻结资产/生产路由**：**否**（0 修改）。
- **是否引入新限制或权限变更**：**否**（未修改安全/权限配置，未合并或改动 PR #21 及 `main`）。
- **本机成本与耗时**：单机 CPU（Windows Python 3.13），全流程含 R0 核验、R1/R3 开发运行、FDA-04A 干预（24.2 s）、6 组封存预测与评分（~130 s）、历史抽查（~22 s）、干净解压复跑（~15 s），无 GPU/云端费用，学生推理 0 网络调用、0 外部模型调用。

## 8. 已知限制与下一步建议

- **已知限制**：(1) 样本规模有意受限（120 题封存 + 84 题开发），仅证明初步可行，不能替代 2030 题全量评估；(2) 同机评估属有限独立评估；(3) 尚不支持长难句、深递归关系从句、条件/并列/引语复合句；(4) `X` 类未登录专名/复合名词仍受限于上游冻结词库；(5) 本轮仅做结构候选构造，未解决未登记动词的最终配价许可学习。
- **下一步建议（待 ChatGPT 复核后决定，本轮不自作扩展）**：
  1. 在不放宽严格准入前提下，规划 **VAL-01**（受约束的动词配价证据学习与审定），将 GSC-01 产出的结构候选与独立配价学习衔接。
  2. 扩展 `gsc01` 覆盖有限关系从句、并列/条件复句、更完整的量词/复合名词词法接口（解决 `POS_DOMAIN_GAP` 5 例 OOV 专名及 `在+了` 守卫）。
  3. 扩大至更大规模的真正 OS 隔离封存评估，并在独立主机复现结果包。
