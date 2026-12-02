# 中文词义、词法与词汇语法资源查找记录

审计日期 2026-12-01。先在项目、下载目录、现存字典目录及认知飞轮内按发行物名称定向查找。未找到 MiCLS、THUOCL、CLD 2.1 与 MCL-WiC 的同版本本地原件，因此从发布者路由获取。仓库内的 [资源记录](records-lexical.json) 和 [获取回执](receipts-lexical.json) 对应到 22 个候选。实物仅在本机 `private/downloads`。11 个文件合计 59,660,340 字节，逐文件复算 SHA-256，ZIP 成员另算未压缩内容哈希。待授权数据只使用目录、文件树、版本说明和论文证据。

## 检索记录

| 检索范围和关键词 | 核对入口 | 结果与边界 |
| --- | --- | --- |
| `MiCLS MorBERT Chinese WSD Contemporary Chinese Dictionary`，`中文 词义消歧 MiCLS` | [ACL 论文](https://aclanthology.org/2024.acl-long.819/) · [发布卡](https://huggingface.co/datasets/wyy209/MiCLS) | 核准论文编号，保存官方 HF 固定 revision。核对 MIT 发布卡与 CCD 改写、FiCLS／《人民日报》／造句网及构词训练底料的来源层。未核实单独的模型权重许可。 |
| `基于网络词典的现代汉语词义消歧`，`SUDA word sense annotated dataset dataset license` | [CCL 论文](https://aclanthology.org/2023.ccl-1.4/) · [实验室代码库](https://github.com/SUDA-LA/Modern-Chinese-Word-Sense-Annotated-dataset) | Git 树包含公开数据文件及 GlossBERT、ESC 的各自代码许可证。未发现适用于数据的根目录许可或明确原来源再许可。保留申请路径。 |
| `厦门 词义标注规则库 多义词 验证语料 3775` | [厦门大学语言数据服务](https://nclds.xmu.edu.cn/default) · [单词查阅入口](https://nclds.xmu.edu.cn/dpw) | 规则、全量人工验证集和单义项网页示例分别登记。学校词表和自动分词标注的通用语料另列。中心未公布全量导出许可。 |
| `短语结构知识库 335 676`，`现代汉语语法信息词典 配价 词汇句法搭配` | [PKU 数据系列](https://opendata.pku.edu.cn/dataverse/clkb) · [知识库项目概述](https://eecs.pku.edu.cn/en/info/1041/1077.htm) | 确认六个数据集目录，核对短语 CFG 数据库、语法词典、多级标注语料、多语义类、术语和共同材料各自范围。目录的宽松条款需要和受限文件条款分别核对。 |
| `CCL2026 语料库 API 批量 下载 开放许可` | [上线公告](https://ccl.pku.edu.cn/news/535/detail) · [检索站点](https://cclcorpus.pku.edu.cn/) | 官方确认现代、古代、学习者语料的服务和声明规模。未找到面向本项目的授权批量接口和衍生许可说明。 |
| `Chinese Wordnet SemCor LOPE annotation Taiwan`，`Sinica Balanced Corpus license` | [NTU LOPE 发布卡](https://huggingface.co/datasets/lopentu/Chinese-Wordnet-SemCor) · [论文](https://arxiv.org/abs/2401.09758) · [ACLCLP 来源许可](https://www.aclclp.org.tw/doc/asbc_agr_e.pdf) | 已有官方 Parquet 发行。语义标签的公开 MIT 标识与中华语料来源的转移限制需分别核实。未找到允许转移该来源摘句的明确授权。 |
| `Chinese lexical collocation lexical database frequency`，`开放中文词库 词法 正字法` | [THUOCL](https://github.com/thunlp/THUOCL) · [CLD v2.1](https://www.chineselexicaldatabase.com/download.php) · [CLD 官方说明](https://publikationen.uni-tuebingen.de/xmlui/bitstream/handle/10900/79801/CLD2.1.pdf?sequence=1&isAllowed=y#page=2) | 清华领域库与 CLD 定量变量表均实物获取。两个资源适合补词形、领域、构词和频率。近义词角色限制、配价和已标注句法需另外取证。 |
| `Chinese word-in-context Chinese lexical substitution gold` | [MCL-WiC 仓库](https://github.com/SapienzaNLP/mcl-wic) · [论文](https://aclanthology.org/2021.semeval-1.3/) · [CHNLS 论文](https://aclanthology.org/2023.emnlp-main.3/) · [CHNLS 仓库](https://github.com/KpKqwq/CHLS) | 获取 MCL-WiC 正式语料及测试 gold，存两份不同档案。CHNLS 含新闻、小说、维基，未能核准各层许可。 |
| `Chinese word property association valency`，`Chinese semantic change word usage graphs` | [LDC Chinese CogBank](https://catalog.ldc.upenn.edu/LDC2020T01) · [ChiWUG 论文](https://aclanthology.org/2023.lchange-1.10/) · [ChiWUG 官方 Zenodo](https://zenodo.org/records/10023263) | CogBank 有词语属性关联与人工筛查，需核对 LDC 协议。ChiWUG 作为后续历时义项线索，Zenodo 同时显示 CC BY-ND 4.0 和禁止再发布的备注，检索本轮仅留官方出处。来源包含《人民日报》摘句。 |

## 实际文件与计数解释

- MiCLS 有 131,699 条 TSV 候选行，包含 80,424 条正标签、51,102 条负标签和 173 条无标签 OOV。去除跨 split 完全相同的目标词与上下文后有 80,262 对。训练／验证／测试累计观察到 18 次与前序 split 重合。OOV 的 173 句均使用全角占位字符，原文精确匹配可能漏掉潜在重复。词库 20,492 行、15,000 个词形，语素库有 7,930 个条目 ID。语素 ID 在本机按下划线分解得 3,605 个前缀，与卡片声明的 3,000 字符采用不同口径，尚缺作者的字符去重方法。论文 94.30% 一致度针对人工复核的低置信候选子集，原论文报告该子集正例占比超过 90%。
- MCL-WiC 有 22,000 对全语言项目。汉语同语开发集、同语测试集和英汉测试集各 1,000 对，每组 500 同义项标签、500 异义项标签。三组所有 ID 均匹配发布者 gold。抽得 5,000 条中文句子出现记录，3,990 个不同原文，967 个同语精确词形。中文同语数据 4,000 个字符跨度均可切回相同目标词。原始标注统计与跨语译文关系仍保留任务自身的单位。
- THUOCL 11 个领域实读 157,172 条合格式词条，精确词形 156,289 个。地名文件有 1 行未通过有效词条检查，4 条已读词条的第二列非整数，出现在地名、饮食及法律。不要把非整数值作为文档频率。
- CLD 2.1 的 CSV 实读 48,644 行、269 列，列宽检查全部通过。13,085,236 是表格总单元格数。作者版本说明声明 GNU GPL，下载档案无独立 LICENSE 成员，版本号留待澄清。压缩档还含一个 macOS 补充元数据成员，文件哈希有记录但不计作语料。

## 打包权限和漏合并风险

- 北大短语库 [NPDNSO](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/NPDNSO) 的三类样例加总 444 条，官方去重值为 335，完整库为 676。网页一般说明与实际 MDB 层的条款并列出现。受限 MDB 不允许通过常规自助 Request Access 表单申请，改由数据集联系按钮确认。目录另有可浏览的两个文档，未算作语料下载。
- [语法词典 EDQWIL](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/EDQWIL) 当前元数据 V3，条款的引用模板仍写 V2。 [多级语料 SEYRX5](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/SEYRX5) 的 5,200 万和 2,800 万在官网概述与 Dataverse 的计量单位不同。 [术语库 PUDSHB](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/PUDSHB) 的中英文规模也有冲突。申请时需同时核对版本、文件和可对外使用范围。
- [多语概念词典 JAU6RB](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/JAU6RB) 使用老版本 WordNet 的词义对齐。COW、HowNet 和旧 WordNet 都可作为对齐对象，但单纯词形相同只提供待核证线索。 [共同材料 XR0STB](https://opendata.pku.edu.cn/dataset.xhtml?persistentId=doi:10.18170/DVN/XR0STB) 仅作历史目录线索。
- 当前私有比较文件使用原词形、句子和 split。规模和 overlap 分属不同口径。新闻原料共源、简繁异写、释义改写、句内跨越以及近义同形都需要额外核实，不从精确匹配直接推导。
