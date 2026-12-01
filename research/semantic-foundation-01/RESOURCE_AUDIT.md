# 中文语义资源获取、转换和证据审计

Codex 于 2026-12-01 执行。`resource_registry.json` 中每个来源有独立记录。发布方统计和本机实测分别存入 `reported_counts` 和 `local_counts`。SHA-256、字节数、获取方式和许可分层随同记录。发布方没有提供的标注员独立性、一致率和仲裁过程保留 `UNKNOWN`。

## 本机实际导入

| 来源 | 释放版本及提交 | 原生划分 | 有效句子 | 词节点 | 实际载入的视图 |
|---|---|---|---:|---:|---|
| Chinese GSDSimp | r2.19 `9cec74a70258bd354327d40a8e9837d942d88f85` | train 3997 / dev 500 / test 500 | 4,997 | 123,289 | 切分、词形、词性、形态、依存 |
| Chinese-Beginner | r2.19 `1897cec0077a0a8cd20beec73a456c6ee92f4722` | test | 2,295 | 19,999 | 词汇与依存、原生构式说明和目标词段 |
| Chinese-HK | r2.19 `72dbb27668c13daa1fb456a14af823d445dc4c3a` | test | 1,004 | 9,874 | 繁体中文电影字幕和议事依存、原生平行 ID |
| Cantonese-HK | r2.19 `2704e22cadefe2d16968685b8c7d727e312ee14b` | test | 1,004 | 13,918 | 粤语电影转写和议事依存、原生平行 ID |
| Chinese-CFL | r2.19 `ad71b068e4581343dab897ef2d54abf102580897` | test | 451 | 7,256 | 二语学习者作文、词汇和依存 |
| CFN 1.0 文档示例 | `17c1a668e180c18a0be95ee331a292fd0ffd9899` | 未分配 | 1 | 10 | 原生词段、框架、框架元素和提及 |

UD 官方 r2.19 于 2026-11-15 发布。通过官方 GitHub tag API 解析五个提交，按不可变提交获取官方仓库 ZIP，逐个检查 CRC，校验原生源文件及精确 `LICENSE.txt`。从同一版本的对应仓库获取本任务需要的分片，UD 全球全语种压缩包以官方 handle `11234/1-6316` 索引。转换仅消费各仓库根目录列入 UD release 的 `*-ud-*.conllu`。CFL `.conllux` 和 Beginner 的 mSUD 草稿位于 `not-to-release`，未进入转换或考题。可独立复验全部 ZIP 及文件哈希。[UD 官方发布](https://universaldependencies.org/download.html) · [GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/) · [Beginner](https://universaldependencies.org/treebanks/zh_beginner/) · [Chinese-HK](https://universaldependencies.org/treebanks/zh_hk/) · [Cantonese-HK](https://universaldependencies.org/treebanks/yue_hk/) · [CFL](https://universaldependencies.org/treebanks/zh_cfl/)

Chinese-Beginner 是为学习者编写的语法例句，Chinese-CFL 是学习者实际产出。Beginner 原生 `structure`、`structure_verbose`、`level`、章节 URL、`Grammar_Target` 可独立追溯。构式视图保留原生说明和目标词段，语义角色和作用域仍为 `NOT_ANNOTATED`。原生 test 未用于规则学习。GSDSimp 是简化字转换后人工修正的百科语料，词元自动分配并部分校订。HK 两套来源互为平行语料，部分自动词元的校订范围由各自发布方说明。CFL 的原生错误结构与普通话规范使用分开。

总计 **9,751 条 UD 语料、174,336 个 UD 词节点**，另有 **1 条 CFN 官方说明样例**。共 9,752 条 OA-Treebank 数据通过 Draft 2020-12、Unicode 切片、依存端点和来源引用逐条核验。CFN 示例仅验证 frame/element 适配器和零基、首尾包含到半开区间的转换，未计入盲测。缺失视图显式标 `NOT_ANNOTATED`。多词词段、空节点、组合 Unicode、扩展区汉字、原生标签、哈希以及错格式隔离有独立测试。

本机重验 Foundation 原始 COW、OMW 英语 2.0、HowNet、CFN 说明和 CPB 1.0 框架预览及其规范化输出哈希。COW 的 46,189 synset、105,175 义项、82,660 词条与 HowNet 的 237,974 义项、2,540 义原来自冻结资产口径。它们属于词库，和上表句子计数独立。GSDSimp r2.17 三个旧 split 独立核验和投影，三个 r2.19 数据文件的 SHA 均变化。两版未合并进新树库。旧 CPB 1.0 预览只是 roleset 定义，和 CPB 3.0 句级标注独立。[COW 官方来源](https://bond-lab.github.io/cow/) · [OpenHowNet 官方仓库](https://github.com/thunlp/OpenHowNet) · [CFN 说明的冻结提交](https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing/tree/17c1a668e180c18a0be95ee331a292fd0ffd9899)

## 独立性、划分和文档身份

保留 release split。Beginner 按原生章节 URL 分组，CFL 按原生 ID 的作文前缀分组，HK 按官方 README 的影片或议事 ID 范围分组，粤语和繁体中文的 1,004 个平行 ID 成对保留。GSDSimp 提供语句和平行 ID，未提供原始文章边界，保留 `FILE_ONLY`，该资源的原始文章级跨划分重合未证实。CFN 预览标记 `DOCUMENTATION_EXAMPLE`。

精确文本得到 73 个重复组，NFKC 加大小写、标点和空白折叠得到 83 个重复组，原生平行键得到 1,004 个重复组，其语料均按源 release 使用。这些组均没有跨源 release TRAIN/DEV/TEST 的重合。规范化仅计算去重签名，原始文本字节和 offsets 保持原样。此口径识别标点和兼容字形变体，未覆盖改写和同义近重复，也无法替代 GSDSimp 缺失的文章 ID。没有构造跨来源池化的训练或测试集。

## 访问待定、限制及官方下一步

| 来源 | 结果及下一步 |
|---|---|
| CTB 9.0 | 已核验 LDC2016T13 目录及非成员协议。完整分词、POS、括号树须经 LDC 授权访问，完成后原生 Penn 视图独立转换。发布方称全部文件自动和人工检查。 [LDC](https://catalog.ldc.upenn.edu/LDC2016T13) |
| SPS V1.0 | LDC2025T06 记录 5,016 句、119,627 词和三层标注。完整数据须经官方授权，现代官话和古汉语分 profile。 [LDC](https://catalog.ldc.upenn.edu/LDC2025T06) |
| CPB 3.0 | LDC2013T13 使用 CTB 7.0，待官方授权后同时验证 CTB 版本及可定位的 roleset。 [LDC](https://catalog.ldc.upenn.edu/LDC2013T13) |
| CAMR 2.0 | LDC2021T13 目录列出约两万句及概念、关系词对齐。须经官方授权获取，并保留 CTB 8.0 依赖。 [LDC](https://catalog.ldc.upenn.edu/LDC2021T13) |
| CFSP 2024 | 找到官方论文和组织方登记说明。通过组织方及天池赛道申请当届语料、精确条款及归档 SHA，再启用构式及框架适配。 [论文](https://aclanthology.org/2024.ccl-3.4/) · [组织方说明](https://github.com/juncaili/The-2nd-Chinese-Frame-Semantic-Parsing) |
| CFSP 2025 | 论文确认 703 frame 和 101 类角色的嵌套标注。待通过当届组织方获取精确许可及归档，保持嵌套元素的原生关系。 [论文](https://aclanthology.org/2025.ccl-2.7/) · [CCL2025](https://cips-cl.org/static/CCL2025/en/cclEval/evalResults/index.html) |
| FIE 2025 | 论文称语言学专家标注，845 例人工构造、2,143 例选自语料。需天池或组织方明确数据来源权利和版本，分开识别构造与真实语料。 [论文](https://aclanthology.org/2025.ccl-2.20/) |
| CPG 2024 | 官方仓库冻结元数据提交 `61f9fb8dd8ea71abe368d5e1a9abe21d31b91fd1`，README 的划分数仍为暂定，未找到数据许可。待组织方正式澄清。 [组织仓库](https://github.com/gertrude95/Chinese-Parataxis-Graph-Parsing) |
| CAMRP 2026 | 组织仓库提交 `0097f94db30aedd436a26eb19c076d51b38ecb2d` 说明语篇共指和关系任务，具体释放仍待发布。 [组织仓库](https://github.com/GoThereGit/Chinese-AMR) |
| CHILDES 中文 | 官方 FAQ 指引注册，媒体可能需批准。FAQ 写 CC BY-NC-SA 4.0，Ground Rules 写 3.0，按具体子语料明确适用条款。此次无转写或媒体入库。 [中文目录](https://talkbank.org/childes/access/Chinese/) · [FAQ](https://talkbank.org/0share/faq.html) · [Ground Rules](https://talkbank.org/0share/rules.html) |
| NaturalConv | 腾讯独立条款 PDF 明确限定个人非商业科研使用与不可转授权，材料及衍生物未获公开分发权限。官方仓库 `257b75a9c1e0a2f373379da4a4eca1e60c527dcf` 指向的旧域当前返回元宝页面，发布方新域本机 DNS 无法解析，未取得含精确许可的原始 ZIP。待腾讯恢复官方入口，需核对 ZIP 内条款。 [官方仓库](https://github.com/naturalconv/NaturalConvDataSet) · [官方条款](https://ailab.tencent.com/ailab/nlp/dialogue/papers/NaturalConv_Release_license.pdf) |
| KdConv | 冻结提交 `653db76432de09a004ba708a68f8bbd5500e6bec` 的官方 data 树只列分割 JSON 和知识图谱 JSON。仓库 LICENSE 为 Apache-2.0，语料或上游图谱没有独立授权说明。待核实数据及第三方 KG 条款。 [官方仓库](https://github.com/thu-coai/KdConv) |
| CGED | 官方 README 写 CC BY-NC-ND 4.0，学术研究、技术评测和公益使用范围。简繁年段、错误类型边界应分别比对，本轮未导入。 [官方仓库](https://github.com/blcuicall/cged_datasets) |
| MagicData-RAMC | 官方 SLR123 发布记录为 180 小时，并明确 CC BY-NC-ND 4.0。口语扩展后续只按许可证使用发布原件。 [OpenSLR](https://www.openslr.org/123/) |
| HowNet | 已有官方 API bundle 可按冻结范围本地重验。HowNet 数据发布页查询超时，独立 core 数据协议及再分发权待官方核实。 [官方入口](https://hownet.thunlp.org/download) |

## P2 文献和资源候选

P2 目录中的理论参考用于比较标注和表示。英语 CCGbank 1.1 基于 Penn Treebank 转换，受 LDC 访问条款约束。HPSG 提供类型化特征约束，LFG 提供 c-structure 与 f-structure 分层，TAG 提供带局部依赖的嵌套树组合，动态句法和 TTR 提供增量对话与类型记录设计，Construction Grammar 提供形式与意义的配对。理论引用可用于比较，加入学生知识仍需单独证据和机制验证。[CCGbank](https://catalog.ldc.upenn.edu/LDC2005T13) · [HPSG](https://www.wiley.com/en-au/head-driven-phrase-structure-grammar-p-9780226674476) · [LFG](https://mitpress.mit.edu/9780262021586/the-mental-representation-of-grammatical-relations/) · [TAG](https://www.cambridge.org/core/books/abs/natural-language-parsing/tree-adjoining-grammars-how-much-contextsensitivity-is-required-to-provide-reasonable-structural-descriptions/81BFD6DAC6B0CB24A3042A06E964F2E1) · [Dynamic Syntax](https://www.wiley.com/en-gb/shop/general-introductory-linguistics/dynamic-syntax-the-flow-of-language-understanding-p-9780631176138) · [TTR](https://academic.oup.com/book/45788) · [Construction Grammar](https://press.uchicago.edu/ucp/books/book/chicago/C/bo3683810.html)

额外语篇、古汉语、台湾官话、上海话与领域候选已定位。SPS 古汉语和 UD Kyoto 继续保留 `lzh`，台湾 Sinica 的转换论文不能授权语料，上海话 ShUD 有独立 `wuu` 标识，Chinese PatentChar 是领域和字符粒度扩展。它们本轮仅索引，未参与句子计数或运行验证。[CDTB](https://catalog.ldc.upenn.edu/LDC2014T21) · [古汉语 UD](https://universaldependencies.org/lzh/) · [Sinica 转换](https://aclanthology.org/2022.law-1.4/) · [ShUD](https://aclanthology.org/2025.udw-1.20/) · [Chinese UD](https://universaldependencies.org/zh/)

## 复验入口

在 `research/semantic-foundation-01` 运行，目录参数需替换成本机对应路径。`fetch` 校验仓库 ZIP 及其最初 SHA。`convert` 默认重验公开注册表中的 SHA，输入历史 NLP-IR 文件从冻结本机路径读取。`validate` 使用已安装的 `jsonschema_rs` 0.63.2。本机先前 Foundation 工作提供该版本，无需额外下载。

```powershell
python -B tools/resources.py fetch --raw-dir <private/raw>
python -B tools/resources.py convert --raw-dir <private/raw> --foundation-root <previous-foundation-build> --private <private/treebank> --public <separate-manifests>
python -B tools/resources.py validate --private <private/treebank> --registry <separate-manifests>/resource_registry.json
python -B -m unittest discover -s tests -p test_treebank.py -v
```
