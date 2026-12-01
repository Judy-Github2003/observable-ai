# 学生显式语义注入回执

2026-12-01 · Codex · 研究分支 `research/semantic-foundation-01`。

本轮在隔离路径上运行中文输入。学生把字面词形扩展为带稳定身份和 Unicode 码点跨度的候选边，用 GE03 的冻结 chart 组合有类型的短语和分句，再调用确定性的 Def 生成谓语—角色、事件、修饰、逻辑作用域和会话解释。现行 R2 路由、GE03 shadow 和历史冻结结果保持原状态。

## 实际执行与证据

| 层 | 实现及可查证输出 |
|---|---|
| Class / Sense | `sfo/runtime_lexicon.py` 构造名词、动词、分类词、助词、否定词等多路候选。52 个 `FrameClass` 词面实例产生实际谓语签名。候选跨度、Lexeme ID、Sense ID、Predicate Class ID 保留在 `trace.lexical`。光杆「苹果」保留物体/机构两义，「小陈吃苹果」的谓语选择限制排除机构义。 |
| Grammar | `sfo/runtime_rules.py` 的 82 个规则身份覆盖 35 个构式族。冻结 GE03 的 `compile_rules` 为每条规则生成可执行 `GrammarConstruction` 子类。Chart 保留候选、装配、特征统一、拒绝和候选分数。 |
| Def | `sfo/runtime_semantics.py` 的 27 项显式组合行为接收子节点语义值。事件槽位服从谓语签名和类型要求。名词类统一、量词约束、主被动角色重排、连动/兼语、作用域、相对从句、结果补语均有实际执行证据。 |
| ELU | `sfo/inject.py` 编译已登记规则 ID，将版本和代码指纹送入冻结 EM01 的 `Manifest.of → Release.compile → Invocation.call`。调用授予研究路径 `READ_ONLY` 用途并记录每次的真实开始和结果。移除规则后重新编译构式集合，同义模板和外部推断不会自动替代被移除机制。 |
| Evidence | `trace.chart` 保留共享森林及入选祖先、构式 Class、证据引用和统一证明。自编 `OA:SF01:TEACHER:*` 是研究/教师证据。外部条目通过独立来源 ID、版本、证据 ID 返回，并保留 `SOURCE_CANDIDATE` 权限。 |
| Semantic IR / Goal | `Session.analyze` 输出显式事件、关系、话语关系、算子和问题。真正的请求可产生 `GoalCandidate`，状态为 `CANDIDATE`，`executable=false`，权限为 `UNAUTHORIZED`。基本中文表述由结构中的谓语、语义角色或算子生成。 |

冻结的 GE03 `chart.py` 对应提交 `0001b7043c6b76db3132cda24bc7bc127b682c85`，SHA-256 `247f71c0d62ed4448ce84d46065d0a32e9ebbead0b5222e6a866138eaa800939`。冻结的 EM01 `memory.py` SHA-256 为 `8a29f54ab3539ecc3c175cfad122f0e6316e16bbb01655e129001e00714d0c16`。载入时先检查完整源文件，再从已经核验的字节编译该版本，回执哈希按 LF 规范化。开发快照成功执行 82 个 ELU grant，共 246 条 EM01 过程事件。

研究会话将当前解释和暂存对话指称放在内存。正向事件/关系可以填充指称，疑问、否定、条件、引语、命令等没有事实提交路径。事实上可预设的态度也仅标记 `PRESUPPOSED`，不根据该标签写事实。用户纠正只重解释上一条事件。指称/省略输出记录代词出现跨度与前件的回合号和跨度，避免将旧文本偏移当成当前句依存弧。依存投影使用项目自己的 `OA-SF01-ROLE-PROJECTION-1.0` 标签，只覆盖具有当前句明确跨度的事件角色。它不能与 UD 的完整依存标注直接比较。

组合解释记录 `input`、`analyzed_span`、`speech_act`、`lexical`、`grammar_ids_considered`、`grammar_ids_used`、`chart`、`decisions`、`evidence_ids`、前后状态 SHA、答案计划和 release ID。歧义保留在图内，即使接口尚未能确定答案。账本证据及公开再分发许可由 OA-AES 和资源审计处理。

## 可复验的反事实

输入「小陈把教材递给小赵」只改变已发布的研究构式集合，词项、谓语签名、Def 和 GE03 Chart 一致。

| 条件 | 结果 | 证据 |
|---|---|---|
| 原编译 cohort | `RESOLVED` | `ba-transfer` 与 `clause-subject` 产生 giver=小陈、recipient=小赵、theme=教材 |
| 撤销 `OA:SF01:G:ba-transfer` | `REJECTED` | 没有完整构式派生，只保留局部候选 |
| 恢复同一 ID | `RESOLVED` | 原 release ID 恢复，原角色及证据路径重现 |

该运行的原/恢复 release ID 为 `OA:SF01:ELU:bcae9913707e98e9718aa4cb26c41b9ff3edf8c39a59a54f3f8b1fcb922760c3`，撤销后为 `OA:SF01:ELU:9dea56cac799c8ca93875134152d075d1a2e6443a549d7bea13916a48a938694`。该组证据只建立构式的因果贡献。若采用独立评测较小的准入集合，正式 release ID 在其单独回执中计算。

## 比较组的边界

- `SOURCE_IMPORTED` 独立读取定向词义资产。精确词形和 source ID 可查询，并保留不同来源和不同义项的歧义，无词义到任意谓语框架的自动推断。
- `TEACHER_INJECTED` 运行已经登记的显式词汇和已发布的 Grammar/Def。
- `COMBINED_EXPLICIT` 支持两条入口。句法运算沿显式教师 Grammar/Def，词义访问可加 `source_id` 明确范围。外部数据需要经过人工许可才能产生新的角色或构式约束。
- `Session` 的 `HAND_AUTHORED` 可用于同一实验代码中的紧缩规则消融，只运行 subject、active、location 构式族。完整冻结基线和历史手写语法由独立评测入口加载。
- `align_ili(from_id, to_id)` 只承认显式登记过的有向边，反向检索为 `QUARANTINED`，且不会自动传递、合并或将映射许可外推为世界事实。八条历史记录回放由独立评测提供实际身份；开发对照另外验证正向、反向和传递三种情况。

## 开发修复与已知范围

早期条件规则只接受显式后件连接词在句首。通过带主语后的连接词位置增加构式，语义组合仍用同一个有类型的 `with_subject` 绑定。目的从句最初只接受双全句，随后增加共享主语的受控组合及独立运动目标构式。开发检查又发现，代词和省略借用上回合实体后会把原实体跨度放进当前依存投影，处理后分别保存当前代词和前件来源，省略不造当前跨度。15 项开发测试独立于项目的封存集，涵盖这些控制、语言算子、歧义、否定例、问句、状态、权限、源标识及撤销恢复。

当前支持范围为现代普通话有限词汇和构式族。方言、古汉语、自由构词、开放实体、外部义项在任意概念上下文中的选取、完整依存语法、间接会话意图、桥接指称、长期信念修正、广覆盖问答与综合篇章理解仍缺充分机制或独立证据。一定范围内的歧义可进入澄清，超出预算返回可诊断的 UNKNOWN。学生不会主动生产或提升自己的规则。实际声称的能力以独立专项和限定集实验为准。

## 复现入口

从本目录运行 Python 3.11 或更新版本。若解包已将冻结模块放入 `native/ge03/` 和 `native/em01/`，可使用以下命令。开发测试也支持环境变量 `SF01_GE03_ROOT` 和 `SF01_EM01_ROOT` 指定已核验的本地冻结路径。

~~~text
python -m sfo.runtime --native-root native/ge03 --em01-root native/em01 "小陈把教材递给小赵" "请拿走教材"
python -m unittest discover -s tests -p test_runtime.py -v
~~~

CLI 保持同一会话并逐条输出 JSON。无文本参数时可逐行从标准输入读取。提供 `--source-lexicon` 读取本地 JSON 词义资产，`--lookup-source COW-1.1` 将词义查询限定于该来源。运行时仅加载经 SHA 校验的本地 Python 代码及调用者给出的本地映射，没有模型、向量检索或语义服务入口。实际断开网络的运行记录随独立评测发布。
