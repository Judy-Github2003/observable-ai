# 词性资产与已启用词法视图

## 标准与来源

官方目录显示 GB/T 20532-2025 自 2026 年 3 月 1 日实施并现行，替代 GB/T 20532-2006。GB/T 13715-1992 现行。两个标准页面提供官方预览与下载入口，本研究核对目录及版次，使用来源原生标签和 UPOS 互操作视图，未完成逐条标准对照。 [词性标准](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=21B6A178F8C6CAD63D72C9EF8796A5D4) · [分词标准](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B48FFFB924DF90488FEBCB89B91C8869)

- UD Chinese GSDSimp r2.17 使用 CC BY-SA 4.0，保留来源 UPOS/XPOS、原文半开跨度和发布者切分。运行侧车仅用 train，逐行导出的语料与词频侧车留本地。 [原始树库](https://github.com/UniversalDependencies/UD_Chinese-GSDSimp)
- COW 1.1 来自 SCVC02 冻结编译库，复用原数据库的来源身份和受审语义类型。 [Chinese Open WordNet 版本及许可](https://bond-lab.github.io/cow/)
- HowNet 使用 SC02 中已经冻结的 OpenHowNet 词义视图。官方开放项目提供 MIT 许可声明。本轮延用既有保管策略，源码发布来源查询逻辑，词义内容和完整发布库留本地。 [OpenHowNet 项目许可](https://github.com/thunlp/OpenHowNet/blob/master/LICENSE) · [官方开放下载](https://hownet.thunlp.org/download)

## 分母与映射

| 资产 | 抽取分母 | 实测 |
| --- | --- | --- |
| E3 活动本地 Class | `sl02.live.extend` 之后 `engine.lexicon` | 1,576 词形、1,625 个本地 Class 候选，另有 454 框架词形及 273 个框架 |
| FR01 活动本地 Class | 同入口，复制应用文件已与冻结补丁 SHA 逐项核实 | 1,613 词形、1,665 个本地 Class 候选，454 框架词形及 273 个框架 |
| COW 冻结编译先验 | SQLite `lexical` 分组 | 104,895 记录，76,056 独立词形 |
| OpenHowNet 冻结先验 | SQLite `knowledge` 过滤来源和词义类型 | 152,544 记录，134,108 独立词形 |
| 双来源 | 同一字面词形交集，不合并义项 | 交集 24,592，合并 185,572 词形 |
| UD 训练来源 | 发布者 train，按表层形式索引 | 3,997 句，17,533 索引词形 |

`Lexicon(engine=...)` 从活动 Class 与 Frame 注册表获取实际候选，从已有 SCVC02 `SourceContracts.lexemes_many` 流批读取来源。每个原文 token 保留自己的 `id,start,end,text`。每个 sense 另保留原生标签、映射 POS、语义类型、来源和证据 ID。多个 POS 支持彼此竞争。量词的原生类别与 UPOS 名词分别存放，教师仅注入 POS 时不会给缺失词义凭空增加类型。语义 PERSON 或 LOCATION 不决定词性。

复跑发现 E3 的 NAME、ASPECT、UNIT、REGION 等原生类别不能走默认 X。根据代码合同分别映射；MARK、CONNECT 或 WH 按词形保留已审用法，无法映射者保留原生标签和 X。本地候选上限按 POS 优先保留分歧再保留同类变体，存在剪枝。两个活动登记表各保留 8 条 X 词性假设。多词形共用来源身份、同一 Class 跨 POS 候选与不同 token 使用位置分别计数。

## 抽审与不足

以 UD train 的 UPOS 和词频频段分层，比较 1,000 个词形、UPOS、XPOS 观察组合。61 个分层的来源对照有 343 项得到其他来源同 POS 支持、373 项存在其他 POS 但未得到同标签支持，284 项未见其他来源。对照排除了作为本次参考的 UD train 记录本身。差异可能来自兼类、用法范围、词义枚举或源标签粒度。本轮没有 1,000 项独立教师或人工重新裁决，因此该验收要求尚未达到。

原生独立发布者 test 的 12,010 个 token 中，修正后不提供参考词性的 A 词法查询选对 8,962，候选覆盖正确 POS 的有 11,135。7,281 个内容 token 中 6,699 个可查到来源候选。两次测试相隔一次源类别映射修复，后一次只记为固定历史 test 回归。端到端独立封存成绩另查主报告。 [资产与原生指标](evidence/LEX_ASSETS.json)
