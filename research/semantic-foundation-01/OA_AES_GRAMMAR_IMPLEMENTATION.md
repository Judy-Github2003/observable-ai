# OA-AES、OA-Grammar 与离线教学实现

2026-12-01，Codex。适用范围为 SEMANTIC-FOUNDATION-01 隔离研究候选。

## 证据账本

OA-AES 用 `source_id + version` 锁定来源发布版，用原生记录 ID 和文件 SHA-256 定位证据。质量向量保留 12 个维度，每项独立描述，允许 `UNKNOWN`。来源按代码、原文、标注、模型和再分发权分别登记。授权表限制证据作者可以登记哪些类型，记录一经登记即保留其原始状态。后续操作追加上游哈希、操作员、理由、版本、作用项和支持证据，生成有效状态视图。

`SOURCE_GOLD` 只接受拥有已登记发布版导入权限的作者，且必须匹配树库或语料的发布版、原生文件哈希、语言和标注体系。作者修正建立独立项目声明，原始来源记录保持可查询。撤销保留旧记录及其历史。允许实际复核人声明支持时，账本验证相同声明 ID 和作用域、不同复核组、可用证据状态及相关性披露。多源支持还检查上游来源组。技术校验或同一教师的另一轮生成均不能提供这种独立背书。

快照回放校验整个事件哈希链和投影视图。可信策略哈希及可信账本头应由外部冻结清单提供，以识别伪造或回滚整个快照。项目当前使用文件回执作研究交换格式，发布者身份和策略授权依赖调用方可信配置。

公开账本登记 197 条证据，其中 82 条是由程序执行所得的开发控制观察、87 条是合成对照、28 条是已整理的规则或词汇合同。来源候选的本地账本登记 117 个去重的来源原生句级锚点和 200 条确定性推导。原生锚点的 `SOURCE_GOLD` 只涵盖发布方的依存标注。两份账本及全部配套 Grammar/ELU 记录均通过 Draft 2020-12 模式验证，哈希和计数见 `evidence/AES_GRAMMAR_SCHEMA_VALIDATION.json`。

## Grammar 资产的证据边界

| 资产 | 数量和状态 | 支持的判断 |
| --- | --- | --- |
| 真实 UD-GSDSimp 2.17 句法结构候选 | 200 个独立结构族。31 个单依存、72 个二级链、97 个同头二元子树 | 候选保留原生依存方向、UPOS、相对词序和训练实例锚点。每个结构至少出现在 83 个不同句子中。 |
| 显式学生 Grammar 合同 | 82 条规则，35 个规则族、27 个共享操作 | 教师整理。实例经 GE03 Chart 与 EM01 规则发布闭环进行开发验证。 |
| 待复核语义假设 | 5 条 | 涉及从句作用域、谓词语义角色、归还框架、结果构式、间接请求。各条都有正向示例和竞争分析，暂无激活权限。 |

历史抽取扫描 4,997 条已归一化记录，限 3,997 条原始训练划分入选。共观察到 9,894 个不同依存结构组合，其中 4,081 个至少出现在三个不同训练句。对每类结构按频率排序，再保持图形和依存标签组合的多样性。抽取记录以句内锚点引用来源元数据，未从该语料导出语义角色、作用域、真值或对话行为。200 个候选的原生见证和完整 JSON 均留在本地。公开交付包括其哈希、计数、位置参数和复算工具。2.19 Chinese Beginner 的 2,295 条样例全部属于官方测试划分，其 475 种原生构式标签在本轮保留于来源评估侧。 [UD-GSDSimp 2.17 官方发行版](https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/7b61ed473f963e911788efdf1f478154bc1053e4) · [UD 中文依存规则](https://universaldependencies.org/zh/dep/) · [CoNLL-U 原生字段规范](https://universaldependencies.org/format.html) · [UD Chinese Beginner](https://universaldependencies.org/treebanks/zh_beginner/)

82 条整理规则来自实际学生 DSL。目录逐条保存形式、槽位、操作语义、作用域、正例、反例和最小对照。不同框架保留不同命名空间。目录给出可与其他理论比较的参考资料，表层规则与配价类型约束依然由项目实验和具体轨迹负责。发布检查由 `InjectionRelease` 和固定的学生规则注册表执行。ELU 提案保持需要审查；任何来源直接提供的句法标签只在其原生作用域内读取。 [UD 中文量词说明](https://universaldependencies.org/zh/dep/clf.html) · [Chinese Proposition Bank 3.0 官方目录](https://catalog.ldc.upenn.edu/LDC2013T13) · [FrameNet](https://framenet.icsi.berkeley.edu/)

## 离线教学与开发验证

离线流水线锁定任务包提示和源码字节哈希，生成候选、教学单元及账本，校验来源和规则 ID，最后将真实学生运行绑定为单独证据。开发报告保留命中的生成 Python 构式 Class、作用域、轨迹哈希、节点跨度、实际语义值类、子节点绑定和允许效果。学生执行和模式验证无法把同源的教师示例升级为独立语言学标注。Codex 直接参与撰写，未调用另外的教师 API。此次稳定模型版本和原始模型响应不可见，回执记录了任务包提示与可复核知识产物的 SHA-256。

第一轮按 79 条规则检查，74 条正例的目标规则出现在完整推导，73 条进入选中路径，63 条输入得到 `RESOLVED`。几个失败源自试题给出的上文不支持它声称检验的语义，具体包括修复对照尝试用人物替换书籍主题，省略对照未建立可恢复的上文，重叠动作缺少施事。也有真实覆盖缺口。目的从句的共享主体形式需要一条经类型约束的新规则；常用结果补语受具体词汇的配价和结果合同约束。保留最初运行于本地 `private/grammar/curated-first-pass.json`。将测试上下文和构式合同分别修正后，重新执行 82 对、154 个去重输入。82 个正例的目标规则被选中并得到 `RESOLVED`，82 个对照达到预定差异，模型调用为 0。该回放的用途是核验实际 Class 是否参与计算，语言迁移能力由独立评测报告负责。

## 复算

在研究目录运行。参数指向已冻结的本地资产，命令只读历史源与原型。模式验证使用本轮已复用的 `jsonschema` 依赖。

```powershell
python -m sfo.catalogue --frozen-ir $FrozenFoundationNormalizedUD --private-dir $PrivateGrammar --manifest grammar_manifest.json
python -m sfo.teacher_audit --chart-root $FrozenGE03Student --em01-root $FrozenEM01Prototype --report evidence/TEACHER_DEV_CONTROL.json
python -m sfo.teacher --brief $ExtractedTaskpackCodexPrompt --runtime-audit evidence/TEACHER_DEV_CONTROL.json
python -m sfo.aes_verify --private-dir $PrivateGrammar --report evidence/AES_GRAMMAR_SCHEMA_VALIDATION.json
python -m unittest discover -s tests -p test_aes.py -v
```

若拥有已授权的外部教师 JSON 输出，`sfo.teacher` 的 `--model-proposal`、`--proposal-sources`、`--proposal-receipt` 参数支持离线登记。回执接受已有文件、源版本和哈希，保留待复核状态和原文件哈希，不执行输出内容。进行独立评议后才可通过授权人追加审核。
