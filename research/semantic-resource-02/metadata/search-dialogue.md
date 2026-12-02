# 对话、口语与二语资源检索记录

检索日期为 2026-12-01。先检查项目 `datasets/`、历史 `build/` 的文件名和研究资源登记，以及下载目录中的 CrossWOZ、AS-SRL、HKCanCor 名称。未发现这三项发布的本地副本，随后从作者固定提交取得指定文件。检索记录中的目录、论文数字、实际下载文件和本地解析计数各自留档。

| 检索词 | 渠道和主要证据 | 处理结果 |
|---|---|---|
| `CrossWOZ Chinese dialogue data license GEM state acts`、`清华中文对话 CrossWOZ` | [作者代码与数据目录](https://github.com/thu-coai/CrossWOZ)、[原始论文](https://aclanthology.org/2020.tacl-1.19/)、[作者填写的 GEM 数据卡](https://huggingface.co/datasets/GEM/CrossWOZ/blob/main/CrossWOZ.json) | 获取三份语料 ZIP，独立排除未核实来源许可的 POI 库 |
| `KdConv knowledge-grounded dialogue original knowledge license`、`NewsDialogues news article grounding rights` | [KdConv 作者发布](https://github.com/thu-coai/KdConv)、[NewsDialogues 作者发布](https://github.com/SihengLi99/NewsDialogues)、[NewsDialogues 论文](https://aclanthology.org/2023.findings-acl.224/) | 分开记录代码、标注、底层 KG 和文章许可，保留作者申请路线 |
| `RealTalk-CN BAAI disfluency domain Hugging Face contact`、`SeniorTalk elderly Mandarin dataset transcript access` | [RealTalk-CN 作者仓库](https://github.com/Summer-Enzhi/RealTalk)、[BAAI 的 RealTalk-CN 发布](https://huggingface.co/datasets/BAAI/RealTalk-CN)、[SeniorTalk 作者发布](https://github.com/flageval-baai/SeniorTalk)、[SeniorTalk 托管卡](https://huggingface.co/datasets/evan0617/seniortalk) | RealTalk-CN 需用户批准分享账户信息。SeniorTalk 发布字段和正文的许可证冲突，待确认 |
| `臺灣華語口語語料庫`、`Sinica TMC MCDC8 academic license`、`Taiwan Mandarin spontaneous NCCU CABank transcripts` | [中研院中文目录](https://tmc.ling.sinica.edu.tw/corpus_list_ch/)、[中研院英文目录](https://tmc.ling.sinica.edu.tw/corpus_list_en/)、[ACLCLP 中文申请](https://www.aclclp.org.tw/use_mat_c.php#mcdc)、[CABank 台湾华语页面](https://talkbank.org/ca/access/TaiwanMandarin.html) | TMC、MCDC8、社會語音访谈和 NCCU 分立。保留申请或登录路径，不合计相互重叠的母集、子集 |
| `MagicData-RAMC text only OpenSLR`、`AISHELL-4 Mandarin meeting transcripts separately`、`CS-Dialogue Mandarin English the three text splits` | [Magic Data 中文发布](https://magichub.com/cn/datasets/magicdata-ramc/)、[RAMC 官方分发](https://www.openslr.org/123/)、[AISHELL-4 官方分发](https://www.openslr.org/111/)、[CS-Dialogue 作者文本清单](https://huggingface.co/datasets/BAAI/CS-Dialogue/blob/main/croissant.json) | RAMC 实测传输不足，AISHELL-4 仅定位含声的巨型档。CS-Dialogue 文本下载端点超时，保留官方目标与校验值来源 |
| `Mandarin CHILDES download transcript registration`、`Lancaster Los Angeles Spoken Chinese Corpus license` | [CHILDES 中文语料目录](https://talkbank.org/childes/access/Chinese/)、[TalkBank 访问规则](https://talkbank.org/childes/access.html)、[Lancaster LLSCC 发布页](https://www.lancaster.ac.uk/fass/projects/corpus/LLSCC/index.htm) | CHILDES 必须注册。LLSCC 有明确版权限制。两者只计目录证据 |
| `香港粵語語料庫 粵拼`、`HKCanCor Cantonese CC BY right source`、`AS-SRL speech semantic role labeling AISHELL-1` | [HKCanCor 原中英目录](https://github.com/fcbond/hkcancor/blob/39aeadf920e0b5ca93d0ad7792c59e740e7bdd65/index.html)、[语料许可证](https://github.com/fcbond/hkcancor/blob/39aeadf920e0b5ca93d0ad7792c59e740e7bdd65/data/LICENSE)、[AS-SRL 作者代码](https://github.com/fangfang123gh/SpeechSRL)、[AISHELL-1 原始许可](https://www.openslr.org/33/) | 获得两项的官方文本和标注。香港粤语与普通话分开，AS-SRL 口读样本与自然对话分开 |
| `中文 二语 学习者 纠错 共享 协议`、`MuCGEC multi-reference M2 source license` | [苏州大学原发布](https://github.com/SUDA-LA/CGECData)、[NAACL 论文](https://aclanthology.org/2022.naacl-main.227/) | 读取作者 2025 年协议。公开入口不影响大学或研究机构资格、组织内部传播和底层文本的额外条件 |

## 实物审计口径

- `dialogue_acquire.py` 从三个作者仓库的固定发布获取 11 个文件。压缩包均完成 ZIP CRC 检查。公开回执含安全文件名、字节数和 SHA-256。每个压缩包内文件的逐项哈希在本机私有清单，公开记录仅含清单摘要。
- CrossWOZ 实测 6,012 段、101,626 轮、205,405 条 act。三组的角色交替无断点。字段覆盖检查不代替双人盲标。私有重叠使用 101,562 轮，排除了 64 条命中联系信息模式的记录。
- HKCanCor UTF-8 包实测 58 份转写、10,801 个原生标记段、160,806 个符合词/词类/粤拼格式的行。原项目的录音文本和词总数是其他口径。私有重叠转写投影排除头部元数据和原标注确认的姓名词段，保留 10,207 段。词级行合并的投影不保留部分转写控制符，也不能作为粤语原语料的无损替代。
- AS-SRL 实测 9,000 条文本、15,182 个谓词框架、27,113 条参数角色，17 种角色。使用 1 起算且末位包含的原始 Unicode 区间，全部谓词和论元表面串通过对齐。该检查验证格式和字段一致性，与原作者报告的 86% 标注者一致率分开。
- 人工组织的口语任务、人写文本角色扮演、自然交谈、广播或读稿、儿童和成人按源记录。口语结果包仅含聚合、脚本、许可依据和文件回执。未经许可的授权或申请流程未提交。
