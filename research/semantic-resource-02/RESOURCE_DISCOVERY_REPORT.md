# SEMANTIC-RESOURCE-02 中文语言学资源获取报告

本轮核验并登记 **91 项资源**，覆盖任务包全部具名候选。**14 项取得所登记范围内的语料，1 项部分获取，12 项复用本机已有定本**。另外 40 项阻塞、24 项未发起下载。官方链接、发行版本、大小和测得记录数按项保留。 [资源机器清单](metadata/resource_records.json) [获取回执](DOWNLOAD_MANIFEST.json)

公开获取清单含 904 个物理文件、387,051,115 字节。完整本机下载目录还保存实验副产物、私有成员清单与早期失败包，共 909 个物理文件、404,435,631 字节。已分别记录 SHA-256，失败包不计为成功数据。 [下载目录摘要](evidence/ACQUISITION_FILE_SUMMARY.json)

## 可直接复核的增量

| 资源 | 本机实读 | 质量与适用边界 |
| --- | --- | --- |
| MiCLS | 131,699 候选行，80,262 个不同的目标词和上下文组合 | 词义标签与词典版本绑定。173 个 OOV 原始上下文有占位符，需单列。 [作者论文](https://aclanthology.org/2024.acl-long.819/) |
| MCL-WiC、CLD 2.1、THUOCL | 3,000 对中文 WiC 与官方 gold 匹配。CLD 48,644 个词形；THUOCL 157,172 条有效词行 | WiC 是成对同义判定。词频或领域词条不能直接当作中文义项标注。 [MCL-WiC 任务](https://aclanthology.org/2021.semeval-1.3/) [CLD 发布](https://www.chineselexicaldatabase.com/download.php) [THUOCL 发布](https://github.com/thunlp/THUOCL) |
| GCDT | 50 个篇章文档，9,717 个 EDU，2,692 个有原生文本的 CoNLL-U 句子 | 保留 RST 核性及关系；其转换句法质量与人工篇章标注分开。 [发布方](https://github.com/logan-siyao-peng/GCDT) |
| DocFEE | 19,044 个文档、35,475 个事件、9 个原生类别 | 以金融公告为主。4,696 个文档有原生 ID，其余使用本地定位键。 [Figshare v3](https://doi.org/10.6084/m9.figshare.28632464.v3) |
| CrossWOZ、HKCanCor、AS-SRL | 6,012 对话、101,626 轮；58 份粤语转写、10,801 个标记段；9,000 条普通话转写与 27,113 个论元标记 | CrossWOZ 的对话文件范围完整，单独的 POI 数据库待权利复核。AS-SRL 完成跨度表面串复算；HKCanCor 保持粤语标签体系。 [CrossWOZ](https://github.com/thu-coai/CrossWOZ) [HKCanCor](https://github.com/fcbond/hkcancor) [AS-SRL](https://github.com/fangfang123gh/SpeechSRL) |
| UD 与通假字 | Kyoto 86,239 句、TueCL 100 句、PUD 1,000 句、繁体 GSD 4,997 句；通假字 12,498 条标注、4,247 节点 | 繁体 GSD 与本地简体数据是原生平行的两个版本。古籍文本分版本，通假、形声边、语料和评测条目单计。 [UD](https://universaldependencies.org/download.html) [通假字论文](https://aclanthology.org/2023.ccl-1.47/) |

## 许可与重叠

GCDT、对话与语音资源分别记录代码、文本、标注及样例／衍生权利。Kyoto 总览标为公有领域，固定下载的随包许可为 CC BY-SA 4.0，保留冲突证据并按随包较严格口径处理。SemEval Task 9 教材子库的三个官方统计口径不一致，保留各口径且未下载权利未确认的载荷。 [许可表](LICENSE_AND_ACCESS_MATRIX.csv) [标注来源审计](metadata/search-annotation.md) [Kyoto 随包许可](https://github.com/UniversalDependencies/UD_Classical_Chinese-Kyoto/blob/ce0a5837f4bc31e5b0fffb8da6a2fd079d18ded9/LICENSE.txt)

COW 与 HowNet 的词形交集为 24,752。繁体 GSD 的 4,997 个平行 ID 与本机简体版全部匹配。MiCLS 官方保留组的 1 个折叠文本键分别与两个相互关联的本机基线训练组相交。文档级、句级、词形级和原生切分的分母分开。 [重叠与缺口](OVERLAP_AND_GAP_REPORT.md)

本轮 Git 仅提交资源研究模块。学生能力、知识注入、运行时和历史实验保留原状。
