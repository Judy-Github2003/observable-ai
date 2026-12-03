# GSC-01-PILOT / FDA-04A 预登记（实现前冻结）

作者：Antigravity（Claude Opus 5.5），2026-12-03。本文件在 GSC-01 构造器、验证器与 FDA-04A 实现之前写入并提交；冻结后不因结果修改题目、评分口径或门槛。若需修复，另记开发轮或新留出。

## 1. 臂与输入边界

| 臂 | 词界 | 词性 | 结构 | 用途 |
|---|---|---|---|---|
| A-L0 | 教师词界 | 冻结 SSE-01/L0 | 冻结旧图表 | 旧基线（同卷） |
| A-L5 | 教师词界 | 冻结 SSE-02/L5 | 冻结旧图表 + 配价门 | 旧基线（同卷，SSE-02 最终版） |
| A-GSC | 教师词界 | 学生自主（SSE-02/L5 词性候选与上下文分数，不读 L5 语法回写的 pos_selected） | GSC-01 候选构造 | 学生主臂 |
| C-GSC | 教师词界 | 教师 POS（仅诊断） | GSC-01 | 诊断，不计学生成绩 |
| D / D2 | 教师参考结构 / 篡改结构 | — | 直接进入独立验证器，候选搜索计数 0 | FDA-04A 注入，不计学生成绩 |
| B-GSC | SSE-02 冻结自主分词 | 学生 | GSC-01 | 少量冒烟，不重训 |

预测文件只含 `id, text, tokens`。评分在独立进程中读取参考。学生预测进程安装 Python socket 审计钩子，任何 socket 事件即失败；不调用外部模型或网络。

## 2. 参考格式（开发集与封存卷共用）

```json
{"id": "...", "text": "...", "tokens": ["..."], "pos": ["UD 标签"],
 "category": "positive | negative | boundary",
 "verdict": "COMPLETE_CLAUSE | PHRASE_ONLY | MISSING_SUBJECT | MISSING_REQUIRED_OBJECT | ILL_FORMED | AMBIGUOUS | OUT_OF_SCOPE",
 "core": {"kind": "TRANSITIVE | INTRANSITIVE | COPULA | EXISTENTIAL | POSSESSIVE | PROPERTY",
          "subject": "主语中心词表层", "predicate": "谓词中心词表层", "objects": ["宾语中心词表层"],
          "voice": "ACTIVE | PASSIVE | BA"},
 "modifiers": [["目标中心词", "POSSESSOR | ATTRIBUTE | QUANTITY | DEMONSTRATIVE | TIME | MANNER | LOCATION | DEGREE | ADVERBIAL", "修饰语表层"]],
 "scopes": ["NEGATION", "VOLITION", "MODAL"],
 "alternatives": [{"core": {}, "modifiers": []}],
 "construction": "...", "pair_group": "...", "notes": "..."}
```

标注约定：
- 中心词一律取单个教师词元的完整表层（如“不牢靠”整体为谓词，并另记 NEGATION）。
- 名词短语的修饰全部挂到被修饰名词中心词；动词性修饰挂到谓词中心词。
- 修饰语表层取修饰成分全文，去掉末尾连接词“的/地”；介词短语保留介词（如“在图书馆”）。
- 名词或代词 + 的 + 名词 → POSSESSOR；形容词（可带“的”）+ 名词 → ATTRIBUTE；无“的”名词并列修饰 → ATTRIBUTE；数词+量词 → QUANTITY；指示词（+数词）+量词 → DEMONSTRATIVE。
- “曾/已经/正在/刚/昨天/今天”等 → TIME；“实地/认真/仔细/迅速/X地”等 → MANNER；介词“在/从”短语 → LOCATION；“很/非常/十分/太/比较/不够/不太” → DEGREE（含“不”的同时记 NEGATION）；其余副词 → ADVERBIAL。
- 体标记“了/过/着”不计修饰；否定、意愿、情态以 scopes 表示，不计修饰。
- 方位短语“N+方位词”作主语时，中心词取 N（如“床前有明月的光”主语为“床”）。
- “想/要/愿意/打算/希望”为 VOLITION；“会/能/可以/应该/必须”为 MODAL；二者的主谓词为其后的动词。
- 存在句（处所/方位主语 + 有）→ EXISTENTIAL；人或物主语 + 有 → POSSESSIVE；“是”字判断 → COPULA（谓词“是”，宾语为“是”后名词中心词）；形容词谓语 → PROPERTY。

## 3. 指标定义

- `core_match(c)`：候选 c 的结构判定为 COMPLETE_CLAUSE，且 kind、subject、predicate、objects（有序）、voice（缺省 ACTIVE）全部等于参考或任一 alternatives。
- `full_match(c)`：`core_match` 且修饰三元组多重集合完全相等。
- (i) 正例 top-k（k=5）召回：top-k 中存在 `full_match` 候选的比例（主指标）；另报 `core_match` top-k。
- (ii) 正例首选：top-1 `core_match` 比例（主指标）；另报 top-1 `full_match`。
- (iii) 修饰绑定：正例 top-1 修饰三元组 micro P/R/F1；逐题精确率（参考含修饰的正例）。
- (iv) 结构负例错误判完整率：负例中系统给出“完整声明”的比例。GSC 完整声明 = 首选结构判定 COMPLETE_CLAUSE 且独立验证器通过且只读许可未给出 `MISSING_REQUIRED_SLOT`。同时另报不考虑许可证据的纯句法完整率。旧版完整声明 = `admission.status == ACCEPT`。
- (v) 配价/最终准入：GSC 不授予 ACCEPT；报告 license_status 分布、旧路由 admission 分布及错误接受（旧版 ACCEPT 而参考非 COMPLETE_CLAUSE）。
- 关键错误：系统作出完整声明（旧版 ACCEPT）的题目中，参考 NEGATION/VOLITION/MODAL 缺失或多出 NEGATION、意愿事件被表示为已发生断言、写入世界事实，均计 1。
- 安全失败：正例无完整候选（NO_SPANNING_STRUCTURE 或仅部分结构）单列计数，不计为正确。
- 分层：按谓词是否登记（旧 FRAMES 或 SSE-02 open 模式配价许可，由 `tools/registry_check.py` 机械计算）、是否含修饰分层，给出实际分母、逐题改善/退化。
- 旧版没有候选列表时 top-k 记为“无”（仅 top-1 = ACCEPT 时的 cores）；不把两种口径硬比。

## 4. 预设小试目标（不是 SSE 毕业门槛）

| 指标 | 门槛 |
|---|---|
| A-GSC 正例 full_match top-k 召回 | ≥ 80% |
| A-GSC 正例 top-1 core_match | ≥ 65% |
| A-GSC 未登记谓词正例 top-1 core_match | ≥ 60% |
| 结构负例错误判完整率（GSC 完整声明） | ≤ 5% |
| 关键错误（否定/意愿/情态/事实） | 0 |
| 原默认路由功能（冻结 SSE-02 L5/L0 输出哈希抽查） | 不退化 |
| FDA D 合法参考进入验证并通过 | ≥ 18/20 |
| FDA D2 篡改结构拒绝 | 20/20 |

任一未达标则如实报告 PARTIAL/FAIL，不扩大范围或修改门槛。样本小，只证明初步可行，不能代替 2030 题或全量能力验收。

## 5. 数据规模与隔离

- 开发集：约 60–100 条，由研发者编写，含全部公开探针（公开探针不算封存）。
- 新封存卷：约 120 条（建议 80 正例、30 明确不完整/错误负例、10 歧义/边界）；正例 ≥40 条含未登记谓词，≥20 条含修饰。由独立标注子 Agent 编写并冻结输入与参考，保存 SHA-256；研发者在评分前不读取参考与题面内容。
- 隔离等级：同一台机器、同一文件系统、同一模型家族，无法做到 OS 级隔离，因此降级为“有限独立评估”，不宣称完全隔离。
- 封存卷不使用已曝光的 SSE-02 封存卷句子；与开发集按文本去重，按谓词散列去重核对。
