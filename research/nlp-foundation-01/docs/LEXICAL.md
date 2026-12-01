# 词义与义原资源

本机于 2026-12-01 从发行方取得五个独立档案。原始输入留在工作树外的 `raw/lexical/`。清单记录每个档案的全部普通文件哈希、字节数与导入范围。复跑使用发行 URL 和清单 SHA-256，先校验整个档案，再读取指定成员。Princeton 官网的直连首次超时，随后用本机已有网络代理请求相同的 Princeton HTTPS 原件。

| 资源 | 官方档案 | SHA-256 | 字节 |
|---|---|---|---:|
| COW 1.1 | [bond-lab 正式发行](https://github.com/bond-lab/cow/releases/tag/v1.1) | `93e9357dda50a38ce626904c2229479afa177df74d9c504aebfeba06ff2f241e` | 2,902,528 |
| OMW 英语 WordNet 2.0 | [OMW 正式发行](https://github.com/omwn/omw-data/releases/tag/v2.0) | `0e09dfb7f096bc3f10b9de68ffecf13839fa22ae46fd9b227cec890d204ca1dc` | 11,288,332 |
| OpenHowNet API 资源包 | [发布者固定版本下载器](https://github.com/thunlp/OpenHowNet/blob/7b1e7122fab19d09c6ae4a8e25da055249de2d8d/OpenHowNet/Download.py) | `daaa31e2627e099e03ce15371f472c6f9ec5b3aac71a4e5e2ab5c4f4f38c44d4` | 74,698,239 |
| Princeton WordNet 3.0 | [Princeton 3.0 档案目录](https://wordnetcode.princeton.edu/3.0/) | `640db279c949a88f61f851dd54ebbb22d003f8b90b85267042ef85a3781d3a52` | 11,537,239 |
| Princeton WordNet 3.1 | [Princeton 档案目录](https://wordnetcode.princeton.edu/) | `3f7d8be8ef6ecc7167d39b10d66954ec734280b5bdcd57f7d9eafe429d11c22a` | 16,358,468 |

### COW 与 OMW

COW 1.1 的官方资产摘要和本机早先留存的 COW 压缩包都与新取得文件匹配。COW 发行说明中 46,189 个 synset、46,147 个有成员的 synset、82,660 个词条、82,404 个带发音的词条、105,175 个义项、6,534 条中文定义和 614 个例句均与实际解析一致。标签总数还包括 1,324 条英语定义，因此全部 `Definition` 节点是 7,858。中文词条数与 `Pronunciation` 节点总计 82,506 的统计单位不同。上游站点可变的在线版计数以其自身版本为准。 [COW 1.1 项目说明](https://github.com/bond-lab/cow/tree/75d76e52c80895052e181ee22859c405474015ff)

`cow/cow-1.1.xml` 声明 `omw-en:2.0` 依赖。用发行方指向的 `omw-en/omw-en.xml` 导入该层，保留两套命名空间、ID、原始关系方向、成员和 ILI。COW 中 44,156 个 synset 的原始 ILI 在 OMW 中恰有一个相同 ILI，2,033 个没有同值匹配。审计只说明精确 ILI 对应，后者不能据此被认定全为错误或全为新词义。COW 与 OMW 文件内的义项到 synset、反向成员以及词义与 synset 关系目标均可解析。COW 的 14,704 条 `SynsetRelation` 是有向节点计数，双向边与语义关系数的统计口径应分开。 [COW 依赖说明](https://github.com/bond-lab/cow/blob/75d76e52c80895052e181ee22859c405474015ff/README.md) · [OMW 2.0 格式与资产摘要](https://github.com/omwn/omw-data/releases/tag/v2.0)

COW 的 `cow/LICENSE` 及 OMW 的 `omw-en/LICENSE` 都在档案中，许可允许按各自要求保留完整版权声明和免责声明后分发。COW 的署名使用 Wang 和 Bond 2013 及发行包 `citation.bib`，OMW 的数据沿用 Princeton WordNet 3.0 版权声明。本轮 Git 与结果 ZIP 提供清单哈希和检索说明，原始与规范化语料均在本地。 [COW 许可证](https://bond-lab.github.io/cow/LICENSE) · [Princeton WordNet 许可](https://wordnet.princeton.edu/license-and-commercial-use)

### Princeton WNDB

两个版本使用独立来源 ID。WNDB 的语义指针保留类型符号、源与目标单词序号和目标 POS。卫星形容词保留原始 `s` 类型，并按形容词数据文件解析偏移引用。义项索引保留完整 sense key、sense number 和 tag count。释义保留发行文件的合并 gloss，主要数据、索引、例外词形和 3.0 `lexnames` 转成 IR。软件与文档、standoff 句例和其他辅助表列入全量成员哈希清单。 [WNDB 格式](https://wordnet.princeton.edu/documentation/wndb5wn) · [WordNet Sense Index](https://wordnet.princeton.edu/documentation/senseidx5wn)

3.0 实际为 117,659 个 synset、206,941 个义项、155,287 条 lemma 索引、5,952 条例外词形和 45 个 lexicographer 索引；791,474 条引用全部解析。3.1 实际为 117,791 个 synset、207,235 个义项、155,467 条 lemma 索引、5,952 条例外词形；792,673 条引用全部解析。两个版本本次范围内无解析错误。3.0 权利文本来自 `WordNet-3.0/LICENSE`，3.1 来自 `dict/data.noun` 开头 1–29 行，分别保留 2006 和 2011 年 Princeton 版本版权声明。每个规范化记录关联独立许可版本。 [Princeton 许可和使用范围](https://wordnet.princeton.edu/license-and-commercial-use)

### OpenHowNet

发布者说明公开的 `OpenHowNet.download()` 获取 API 资源包。按固定提交的下载器所给 URL 获得原件，转换器离线读取。没有可核验的 API 数据单独发行号，故使用物理档案哈希固定版本。仓库代码 LICENSE 是 MIT，官网描述 OpenHowNet 基于 MIT 并要求使用数据或 API 时引用 Qi 等（2019）及 Dong 和 Dong（2003）。实际 API 档案内没有独立数据许可文本。原件和衍生语料都留在本地，公开再分发状态保留 `UNKNOWN`。面向申请的独立原始文本有另一个官网下载入口；其 TLS 校验在本机代理路线上失败，未提交申请。API 档案中的 HowNet 字典实际可导入。 [官方数据入口](https://hownet.thunlp.org/download) · [官方 API 下载器](https://github.com/thunlp/OpenHowNet/blob/7b1e7122fab19d09c6ae4a8e25da055249de2d8d/OpenHowNet/Download.py)

代码逐一核验 `HowNet_dict_complete` 和 `sememe_all` 成员哈希，并用数据指令集合检查 pickle，再使用阻止类查找和持久对象加载的加载器。档案中的 `sense_tree` 采用对象序列化，只记录成员哈希。KDML 适配器从原生 `Def` 重建义原层次、边标签、替代分支和 `$`、`?`、`~` 占位符。原生 `syn` 及双语词形词性保留。`sememe_triples_taxonomy.txt` 保留每条原生有向关系。实际转换 237,974 个义项、2,540 个义原和 3,316 条分类关系。非空词形中，中文 135,008 种、英文 122,172 种。全部义项的 KDML 结构可读，义原树命名标签与分类边端点均可在该版本义原表解析。官网分别计数中英文条目、概念和义原，API 文档 237,973 与包内实测 237,974 的一条差值保留。API 核心字典的字段没有独立的原始例句或情感栏位，正式文本版仍需要单独取得。 [OpenHowNet 字典格式](https://github.com/thunlp/OpenHowNet/tree/7b1e7122fab19d09c6ae4a8e25da055249de2d8d)

### 可复验范围

四个格式规则测试覆盖 WN-LMF 多义、属性保留、WNDB 指针、HowNet KDML 角色及 pickle 哈希/指令拦截。额外真实来源测试通过 `NLP_FOUNDATION_RAW` 指定本地数据根，验证 COW 和已声明依赖的记录数及链接。入口为 `python -m unittest discover -s tests -p test_lexical.py -v`。统一转换入口负责冻结来源哈希、IR 字段、来源版本、访问状态与输出重放。

源图和计数收据可用 `python -m adapters.lexical --raw <raw-root>` 单独复跑。该入口验证五个档案的哈希并全量复查 COW/OMW、两个 Princeton 版本及 HowNet。
