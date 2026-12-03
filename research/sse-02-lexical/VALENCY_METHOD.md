# 开放配价、独立准入与作用域

本轮沿用 SSE-01 的递归图表递推、构式表、完整覆盖判定、参考树重放及主干提取。旧版源仍由基线提交提供。研究变体的主要变化位于词法叶、配价查询、构式许可和几条经实际失败定位的诊断条件。预测窗口只读独立统计出的配价。程序不从待判输入临时生成许可。

## 来源与证据

- UD Chinese-GSDSimp r2.17 的官方 train 包含 3,997 句、14,619 个 VERB 实例和 4,077 个动词词形。每条记录保留原始 POS、token、依存关系、语序、源句 ID 和分类。树库标注按 CC BY-SA 4.0 复用，原文和派生明细保留本地。根据实际依存和顺序抽取主谓、单宾、双宾和命题补语候选。体例一致性和句子独立性仍有限。[官方树库](https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/r2.17)
- AS-SRL 官方 train 为 7,500 条普通话口读转写及 12,613 个通过跨度校验的谓词实例，覆盖 3,361 个谓词写法。ARG0 在谓词左侧、ARG1 在右侧只作为独立的语序协同证据。它们保留原生语义角色含义。原派生 SQLite 中 6,482 条 AS-SRL 模式共享来源，仅核验来源谱系。原始授权和项目历史许可证说明以审计矩阵为准。[官方标注](https://github.com/fangfang123gh/SpeechSRL/tree/000c985a968580588176e383dd4767c2d7b2b2ab)
- 两类语料与历史原生模式联合覆盖 6,119 个观察词形。初步阈值提出 385 个词形的 402 种构式。在旧版同构式优先和虚词保护之后，新运行时增量为 315 个词形、353 个构式合同，其中 293 个来自 UD 重复观察，60 个有 UD 与 AS-SRL 的协同证据。词形对齐仍有义项不明和兼类冲突。完整许可证、学得的局部构式和文件哈希见 [VALENCY_ASSETS.json](evidence/VALENCY_ASSETS.json)。

## 许可与后续计算

VERB 词法用法用于生成探索叶。独立许可负责肯定准入。受支持构式的显式成分属于该次构造合同，语料中一次缺宾语或未出现某构式均无法推出不合规。缺少“购买”的明确必需宾语受继承审查合同约束，已观察“发送”的单宾形状允许“发送文件”。只有“发送了”暂作未决。语料派生合同明确记录未授予语义执行权限，常见事件角色映射仅属于构式假设。

图表独立重放复算词类、绑定、跨度、规则与角色许可。V 在受控实验中可注入独立审查配价。D Arm 直接编译人工提供的节点，不开图表搜索。D2 的伪造结构可被严格校验发现。开放候选但停用语料许可的 explore 臂提供候选生成与准入的干预控制。

否定词内合同目前集中在一组已审查的透明性质词干。整词“不稳定”对当前谓词保持否定，分词时“不/稳定”也保持否定。“不锈钢”作为材料名的句子保持其原有断言范围。

## 修复与迁移证据

- 冻结现场复现了“发送文件”虽具有 VERB 候选却因固定登记表被拒绝的问题，以及“发送了”被噪声 ADJ 错收。开放许可与竞争类别验证分别修复两个路径。
- 图表开发重放发现 36 条介宾句把「用」误作命题引入谓词。检查该词 4 条 ccomp 训练见证，发现实际涉及手段、目的或位置。一般规则保留同时具 V、PREP 标签的词在独立单宾中的真实用法，约束其语料派生命题许可，工具介宾分支继续依附原谓词。配对复验中 36 条全部重新得到正确主谓词。
- 受噪声影响的名词兼形容词需独立性质类别证据。公开探针中的「机要员今早电报」和「仪器室的精密温度计」退回。数字不通过量词叶。少量结构仍经替代推导错收，例如「装订本两画册」，持续记录。
- 可选 compose 臂检验词族迁移，默认运行 open。compose 使用继承的 V 加结果成分，当前批准生产性的完成成分「完」。融合词需独立 VERB 证据并缺少经核验的名词竞争，词干必须已有独立单宾许可。融合的「写完报告」展示了一次真实的迁移，其余多数探针仍缺融合词词法证据。睡完带宾语、校验未知动词和未写宾语未产生可准入句。见 [VALENCY_OBSERVATIONS_AND_INTERVENTIONS.json](evidence/VALENCY_OBSERVATIONS_AND_INTERVENTIONS.json)。

## 复跑

在项目根目录执行。将输出写入一个尚未使用的路径。

```powershell
$project = 'build/sse02/worktree/research/sse-02-lexical'
python -B -X utf8 "$project/tools/build_valency.py" --build build --output build/sse02/private/replay.valency.json --report build/sse02/private/replay.valency.report.json --observations build/sse02/private/replay.valency.observations.jsonl.gz
python -B -X utf8 "$project/tools/probe_valency.py" --build build --lex-index build/sse02/private/lexical.sqlite --valency build/sse02/private/replay.valency.json --out build/sse02/private/replay.valency.probes.json
python -B -X utf8 "$project/tests/test_valency.py" -v
```

词形低频或未见时，以未决为适当边界。词族迁移仅为有界机制证据。正式独立验收、FDA 全量阶段归因和最终学生冻结依照主报告。
