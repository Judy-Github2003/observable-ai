# PropBank、VerbNet 和 Chinese Proposition Bank

Codex，2026-12-01。原始数据放在本地 `raw/predicate/`，冻结来源、下载 URL、成员路径和内容哈希见 `manifests/predicate.json`。安装研究代码后可按主目录说明执行 `fetch.py` 和 `convert.py`。工作包与 Git 只交付适配器、可复现清单、审计和原创测试夹具。

## 英语 PropBank 3.4.0 框架词典

官方标签 `v3.4.0` 的标签对象为 `643da768258b610dcedcf6bf9146bb4b2be1a9dc`，目标提交为 `4087fa9ab5c40907c34ff91a56acc2cab1670145`。GitHub 官方归档通过 CRC，并逐个校验 `frames/` 的 7,565 个 XML。PropBank XML 示例本身带 `src`、词元位置、目标、参数和可选 AMR 等字段。3.4 默认导入角色定义、别名、使用信息和跨资源链接，逐示例单独构建 NLP-IR 文档。每份文档保留独立的来源文件 SHA、XML 子树和角色原标签。[官方 3.4.0 标签](https://github.com/propbank/propbank-frames/tree/v3.4.0)、[3.4 资源论文](https://aclanthology.org/2022.starsem-1.24/)

- 11,206 条 roleset 来源记录和 23,439 条例句记录，共 34,645 条 IR。重名 `overhang.01` 出现在两个 XML 文件中，保留两条来源记录。
- 28,619 个编号角色定义，34,877 条具有明确 role 上下文的链接。`fork_out.02` 中还有 1 条位于 `roles` 容器、缺少具体 role 归属的链接，单独标为 unbound。
- 23,305 个源谓语目标和 56,969 个源参数中，分别有 22,911 和 56,763 个通过跨度验证。以原 XML 解码文本为准，按空白分词的零基、端点包含的索引转换为字符跨度，切片与源标签不符即保留原指针及诊断。389 个非连续谓语目标保留各自原词元索引与表面标注，连续字符跨度为空。134 条例句没有 PropBank 关系目标。711 条例句携带合计 734 项偏移或结构诊断。
- 数据采用资源自带的 CC BY-SA 4.0。再分发对词典及其适用派生内容保留署名、方式说明和相同许可。例句来自多种上游文本或人工例句，另有文本权利，任务只在本机保存原 XML 和衍生例句。[冻结许可文件](https://github.com/propbank/propbank-frames/blob/4087fa9ab5c40907c34ff91a56acc2cab1670145/LICENSE)

## 英语 PropBank 3.1 语料标注

语料发布仓库固定在 `4abade0b53ce4a181e1d98b3518101c1a44d395a`。官方文档把这些标注关联到 PropBank frames 3.1。完整官方 Git 树覆盖 10,409 个 `.prop`、10,408 个 `.gold_skel` 和 1 个 `.gold_conll`，全部 blob 共 654,048,595 字节，`.prop` 子集共 62,609,221 字节。完整压缩包的网络传输在本机重试后仍未完成，本轮转换一个完整 BOLT CTS 双格式文档和按文件大小选出的 Questionbank、MASC 与 LORELEI 三个官方 `.prop` 文件。完整树清单及所用五个数据文件均已固定内容哈希，五个文件的 Git blob ID 也与树一致。[发布仓库](https://github.com/propbank/propbank-release/tree/4abade0b53ce4a181e1d98b3518101c1a44d395a)、[官方提交树](https://api.github.com/repos/propbank/propbank-release/git/trees/4abade0b53ce4a181e1d98b3518101c1a44d395a?recursive=1)

- `.prop` 带树库文件、句号、谓语终端、标注员、源 lemma、roleset、屈折栏，以及保留标签和组合方式的起点/树高指针。保留复合指针、ARGM、续接、回指等原标签，源语段文本和字符偏移照实为空。
- `.gold_skel` 的前八列保持源索引与句法形状，后续谓语列按括号结构读出参数的词元区间。占位符和原始括号留在 source_native，原始文本为空，输出仍保留每个谓语的版本化 roleset 和参数关联。同一 BOLT 文档的 `.prop` 与 `.gold_skel` 是不同表示，覆盖的谓语不能相加当作独立标注。
- 五个官方数据文件共得到 17,508 条树指针记录和 1,002 条句级骨架记录。保留 1 条非整数定位的源记录为 `ERROR`，附原始字段，无推测偏移。
- 数据许可适用于官方标注。源文本需要匹配版本的 Treebank 和相应授权，本轮没有还原文本。标注在 3.1 版本下独立索引，不按相同名称自动与 3.4 roleset 建立身份等价。[冻结许可](https://github.com/propbank/propbank-release/blob/4abade0b53ce4a181e1d98b3518101c1a44d395a/LICENSE)、[格式说明](https://github.com/propbank/propbank-release/blob/4abade0b53ce4a181e1d98b3518101c1a44d395a/docs/conll-conversion-notes.md)

## VerbNet 3.4

直接从 University of Colorado CLEAR 的官方仓库取得完整 `verbnet3.4/` XML，固定提交 `ae8e9cfdc2c0d3414b748763612f1a0a34194cc1`。官方项目站旧下载项和 Unified Verb Index 的 3.3 表示另一版本。验证 329 个 XML，得到 329 个顶层类、280 个子类、6,740 个词汇成员记录、1,010 个主题角色声明、1,602 个句法框架和 6,744 个语义谓词。样本中包含直接挂在类下的主题角色、一个嵌套语义谓词和一个原生空子类标记。导入保留这些布局、语义极性、约束树、子事件和父子类索引。继承关系按原类层次提供，显式角色声明不会自动被重新复制到子类。[固定数据目录](https://github.com/cu-clear/verbnet/tree/ae8e9cfdc2c0d3414b748763612f1a0a34194cc1/verbnet3.4)、[项目研究论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC9048683/)

University of Colorado 官方许可文本单独获取，条文明确涵盖 VerbNet 3.X。使用、修改和分发需要保留版权声明和免责声明，并遵守 CU 名称的宣传条款。上游 Python API 未安装或运行，数据处理使用本项目离线适配器。[官方 3.X 许可](https://verbs.colorado.edu/~mpalmer/projects/verbnet/license.3.0.txt)

## Chinese Proposition Bank

| 发布 | 底层语料 | LDC 公布规模 | 实际获取 |
| --- | --- | --- | --- |
| 1.0 · LDC2005T23 | Chinese Treebank 5.0 更新 1 | 37,183 条动词命题，4,865 个动词，5,298 个 frameset | 完整包 `ACCESS_PENDING`，取得官方公开 XML 预览 |
| 2.0 · LDC2008T07 | Chinese Treebank 6.0 | 81,009 条动词、14,525 条名词命题，11,776 个动词、1,528 个名词 frameset | `ACCESS_PENDING` |
| 3.0 · LDC2013T13 | Chinese Treebank 7.0 | 173,206 条动词、14,525 条名词命题，26,467 个动词、1,528 个名词 frameset | `ACCESS_PENDING` |

LDC 官方数据交付需要登录有组织身份和对应权限的账户，核对费用与订阅/已许可状态，按项目选择适用协议并完成签署，再从 LDC 官方账户下载对应目录号。如需匹配文本和成分树，应核验对应 Chinese Treebank 许可。本机资料核查未找到可核验的已获准完整包，本次保留精确状态和公开预览，未提交申请或付费。完整批量衍生标注按协议留在有权研究组范围，公开 XML 预览的历史例句与衍生内容仍本机保管。[LDC 1.0](https://catalog.ldc.upenn.edu/LDC2005T23)、[LDC 2.0](https://catalog.ldc.upenn.edu/LDC2008T07)、[LDC 3.0](https://catalog.ldc.upenn.edu/LDC2013T13)、[官方组织账户说明](https://catalog.ldc.upenn.edu/signup)、[非会员协议](https://catalog.ldc.upenn.edu/license/ldc-non-members-agreement.pdf)

预览取自官方目录直接公开的 724 字节 XML。适配器在预览上得到 1 个 frameset、2 个源编号角色，并保存句法映射和示例树。为 CPB 1.0 所公开的 6 列固定头写了指针解析，已做人工样例的结构验证，1.0 持牌语料以及 2.0、3.0 方言仍需获得后实测。[LDC 官方 XML 预览](https://catalog.ldc.upenn.edu/desc/addenda/LDC2005T23.xml)

## 跨资源映射证据

PropBank 3.4.0 的真实 `lend.01` 元素按角色分别提供到 VerbNet 3.4 `give-13.1` 的 `agent`、`theme` 和 `recipient` 链接，另有仅适用于 FrameNet 1.7 `Lending` 的链条。本轮保留 source role URI、roleset、目标资源版本、类和链接。英文 SemLink 2 针对 VerbNet 3.3、Unified PropBank、FrameNet 1.7，版本上下文不同，其对照思路用于解释跨资源映射，本轮以 PropBank 3.4.0 源内角色链接与 VerbNet 3.4 实体交叉核验。上述候选都留在研究审查层，无法触发学生执行。[PropBank lend.xml](https://github.com/propbank/propbank-frames/blob/v3.4.0/frames/lend.xml)、[VerbNet give-13.1.xml](https://github.com/cu-clear/verbnet/blob/ae8e9cfdc2c0d3414b748763612f1a0a34194cc1/verbnet3.4/give-13.1.xml)、[SemLink 官方仓库](https://github.com/cu-clear/semlink/tree/2636bf5a4ae9c93b669a1184a8aaae9ca21552d3)
