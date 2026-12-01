# 数据许可与交付范围

每个来源在 `resource_manifest.json` 中独立记录 `rights`。其中代码、数据、模型、语料正文、非商业限制、衍生与原件再分发分别记录。每份本地内容都可用清单中的 SHA-256 核对。逐来源审计还保存上游归属、范围及许可证位置。

| 来源 | 数据与材料的许可判断 | 本轮分发 |
|---|---|---|
| COW 1.1 / OMW en 2.0 / Princeton 3.0、3.1 | 各自 WordNet-style 许可；使用、改编或分发须保留对应公告和免责文字 | 源锁、记录数和获取入口 |
| OpenHowNet API 词典 | API 代码 MIT。本机官方包有数据本体，独立数据再分发条款尚未核实 | 数据与派生内容仅本机，分发版本、位置和哈希 |
| UD GSDSimp | 标注 CC BY-SA 4.0 并参考上游 README 关于标注权利范围及正文免责；改编后再分发须保留归属和适用的相同许可 | 清单、验证汇总、获取脚本 |
| CFN | 上游说明 CC BY-NC 4.0 及非营利研究的官方访问流程；公开格式示例和受保护的完整语料分别建档 | 协议、计数和测试；完整语料原件待授权 |
| CPB | 完整版本通过 LDC 许可和访问；公开预览的再次发布权利单独留待确认 | 各版本目录、样例格式转换器、计数与哈希 |
| PropBank 3.4 / 3.1 | 上游发行库 CC BY-SA 4.0；3.1 指针/骨架需要相应源语料以取得原文，源文本条款单独处理 | 版本、文件清单、记录数与解析报告 |
| VerbNet 3.4 | 3.x 数据许可证随官方项目分开发布，须保留作者归属与公告 | 钉住版本、许可位置及计数 |

本轮没有获取其他模型权重或调用收费资源。结果包只包含来源记录、代码、作者自建的合成示例和验证摘要。复现者通过清单从原发布者读取授权范围内的数据。完整原始报文、源库文字、衍生 JSONL 和带样本片段的验证日志保存在本机。许可证全文位置及精确文件哈希见各资源审计。 [COW](https://github.com/bond-lab/cow) [WordNet 许可](https://wordnet.princeton.edu/license-and-commercial-use) [OpenHowNet](https://github.com/thunlp/OpenHowNet) [UD GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/) [CFN](https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing) [CPB](https://catalog.ldc.upenn.edu/LDC2005T23) [PropBank](https://github.com/propbank/propbank-frames) [VerbNet](https://verbs.colorado.edu/verbnet/)
