# 第三方资料与发布边界

Codex 于 2026-12-01 核对本轮使用的第三方资料。项目源代码与以下数据的许可分别适用。本文的来源、空缺、统计、SHA、访问说明以及项目自编测试例可以随研究分支发布。原始语料、发布方文档中的原句标注样例和规范化逐句 JSONL 随本机归档留存，公共分支和共享结果 ZIP 仅交其可复验清单。

| 资料 | 归属、许可证及本轮决定 |
|---|---|
| **UD Chinese GSDSimp** | Peng Qi、Koichi Yasuoka 及 UD Chinese GSD 贡献者。r2.17 和 r2.19 仓库的 `LICENSE.txt` 标 CC BY-SA 4.0。在适用的改编标注范围保留署名、变更说明及相同许可。原百科文本的权利与树库标注分开，逐句语料及衍生物仅本机。 [官方树库](https://universaldependencies.org/treebanks/zh_gsdsimp/) |
| **UD Chinese-Beginner** | Kirian Guiller、Yidi Huang、Yixuan Li、Qishen Wu、Bruno Guillaume、Sylvain Kahane、Kim Gerdes 及 Chinese Grammar Wiki。精确 `LICENSE.txt` 对树库和原始例句均声明 CC BY-NC-SA 3.0，保留归属、非商业和相同方式共享条件。归档逐句观察及来源特有构式说明仅本机。 [官方树库](https://universaldependencies.org/treebanks/zh_beginner/) · [Chinese Grammar Wiki](https://resources.allsetlearning.com/chinese/grammar/Main_Page) |
| **UD Chinese-HK、Cantonese-HK、Chinese-CFL** | HK 标注署名 Kim Gerdes、John Lee、Herman Leung、Tak-sum Wong，CFL 署名 John Lee、Herman Leung、Keying Li。五个版本锁定的上游说明中这三份分别采用 CC BY-SA 4.0。影视字幕、会议文本和作文原文权利保持独立。逐句导入与转换仅本机。 [Chinese-HK](https://universaldependencies.org/treebanks/zh_hk/) · [Cantonese-HK](https://universaldependencies.org/treebanks/yue_hk/) · [Chinese-CFL](https://universaldependencies.org/treebanks/zh_cfl/) |
| **COW 1.1、OMW en:2.0** | Chinese Open WordNet 请保留 Shan Wang 和 Francis Bond 的引文及归档内完整 WordNet-style notice，OMW 依赖则按其自身的 WordNet 通知和免责文字。任何词典内容再发布需一并包含相应通知和免责。此次没有重新发布原典或批量释义。 [COW](https://bond-lab.github.io/cow/) · [OMW](https://omwn.org/) |
| **OpenHowNet core** | Fanchao Qi 等及 Dong Zhendong、Dong Qiang。API 代码 MIT，核心数据没有本轮独立核验的许可。历史数据及从其取得的逐记录衍生内容只保留本机。 [OpenHowNet](https://github.com/thunlp/OpenHowNet) |
| **CFN 1.0 文档、CPB 1.0 预览** | CFN 由山西大学团队及 CCL2023 组织者发布。其说明的 CC BY-NC 4.0 不扩展至后续赛事的数据或未审原文本。CPB 预览维持 LDC 样例范围，后续许可版本和底层 CTB 独立。逐句和词汇表输出仅本机。 [CFN](https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing) · [CPB](https://catalog.ldc.upenn.edu/LDC2005T23) |
| **LDC、CFSP、FIE、TalkBank、NaturalConv、KdConv、CGED、MagicData、CPG、CAMRP 等未导入资料** | 发布方、已知约束、官方继续路径和精确状态见 `RESOURCE_AUDIT.md` 与 `resource_registry.json`。未取得明确许可的材料及衍生物无公开分发决定。本轮共同交付仅包含可公开复核的元数据及链接。 |

`tools/resources.py` 只从官方不可变 URL 下载已钉住 SHA 的仓库 ZIP。CRC 与 SHA 先验证，随后仅投影允许范围内的文件。转换过程从公有分支之外读取历史只读原件或本轮 `private/raw`，原文输出到 `private/treebank`。没有用任何语料提供方的模型、密钥、注册资料或未核验镜像。
