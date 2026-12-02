# 中文语义标注与篇章资源检索

2026 年 12 月 1 日，Codex。结构化结果覆盖 20 个资源，见同目录的 `records-annotation.json`、`receipts-annotation.json` 和 `annotation_file_manifest.json`。外部查询从官方论文、作者渠道、会务网站和 LDC 目录开始，文档与原始语料按各自权利记录。

## 本机基线

检查本轮获授权项目目录的既有 NLP-FOUNDATION、SEMANTIC-FOUNDATION 和可见历史清单。找到 CPB 1.0 官方 XML 预览 724 字节，SHA-256 为 `357fcf15e3a2687a2a32723fe650b12b1488b411b18b87e4b5d56c0666020249`，另有同一源的 NLP-IR 投影。找到已有 CFN 1.0 官方文档小样，转换结果 2 行，含一条 schema 与一条例句，9,811 字节，SHA-256 为 `e5e97fb1b596aa10d0cbd6b5f8b59d96a451bb05d1543bd0d0254c53dbe68171`。本机可见路径及清单中，正式 CPB3、2024/2025 框架评测、其他列举的 LDC 产品及 SemEval 获授权正式包均待获取。

## 已获取并核验的篇章语料

GCDT 作者仓库固定到 `6846a7e21a3a91f29e1376fe4a0f27c4810f2f51`。实际取得 15,593,442 字节的 ZIP，CRC 全部通过，解压得到 807 个常规文件共 35,036,352 字节，逐文件 SHA-256 见清单。正文、修辞结构和辅助句法三个视图按 ID 核对出同一批 50 个文档，正式 RS3 有 9,717 个 EDU，CoNLL-U 有 62,905 个词元 ID 和 2,692 条带有原生文本字段的句子。其中训练、开发、测试文档为 40、5、5，保留 5 份与测试同 ID 的独立重标。另有自动翻译、自动句法及模型转换格式，均未记为额外人工标注。正式 XML 中 `gcdt_bio_bernoulli.xml` 的第 1 行第 275 列无法严格解析，报告保留原文件及其散列，其他两个同 ID 视图仍可解析。论文里 EDU 一致率 97.4%、κ 为 0.89，五份复标上 span、nuclearity 与 relation 的 Parseval F1 依次为 84.27、66.15、57.77。论文以 CC-BY 发布源文、标注、指南，未注明版本。仓库代码采用 Apache-2.0。原站署名及适用限制按文档源链接核准，正文及原标注在本轮留在本机。[项目仓库](https://github.com/logan-siyao-peng/GCDT) · [论文与授权说明](https://aclanthology.org/2022.aacl-short.47/)

## 已获取并核验的文档级事件语料

DocFEE 的五个 Figshare 附件端点在本环境返回 HTTP 403，作者仓库直连也曾超时，固定提交 `ea50c0fb3aa07b1995b9c0b99c41b41c9401219d` 的官方 codeload 归档最终取得 30,268,544 字节，SHA-256 为 `b0f9ad79ffe79b2a3b181b132e787d6c60dc781eb63023cd28aa7568bbbae53e`。外层归档与内层数据 ZIP 的 CRC 均通过，内层与作者仓库公布的 Git blob ID 一致。内层 `train.jsonl` 与 `test.jsonl` 同 Figshare v3 的字节数和 MD5 分别一致，因而核实取得两份正式语料。三个辅助附件 `README.pdf`、`sample.json` 和 `schema.json` 尚未取得。数据 DOI 声明 CC BY 4.0，原始上市公司公告逐份权利与作者代码许可另列。 [作者仓库](https://github.com/tongzhou21/DocFEE) · [Figshare 元数据](https://api.figshare.com/v2/articles/28632464) · [论文](https://doi.org/10.1038/s41597-025-05083-9)

实际解析 19,044 个文档行、35,475 个事件、9 个事件类型与 38 个事件类型对应角色槽，跨类型去重后有 30 种角色字段名。训练和测试文档行分别为 18,244 和 800，缺原生 ID 的文档行分别为 14,148 和 200，分析阶段为这些行以切分和行号定位。按上游论文，语料构建结合人工、规则和自动标注，报告的 κ 为 0.78，用的是 500 条抽样和三个自动实例。未逐项验证论文中人工评估参考子集与发布测试切分的对应。全文单位比对精确重叠时，长文档与单句的粒度差异会影响结果。[论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC12065892/)

## SemEval-2016 Task 9 计数审计

| 官方口径 | NEWS | TEXTBOOKS |
|---|---:|---:|
| 赛事页与论文正文 | 10,068 | 14,793 |
| 论文 Table 2 三个切分加总 | 10,068 | 15,459 |
| 作者发布仓库 README 三个切分加总 | 10,068 | 15,362 |

官方 Git 树返回 15 个普通 blob，其中 6 个 `.conll` 和对应 6 个 `.flat.txt`，按切分分别记录同源视图。目录元数据带仓库字节数、对象 ID、路径，无法判断哪些样本被过滤。正式内容涉及 CPB 6.01 及教材出处，发布说明和根树未找到许可。取得许可后的复验应以批准的明确提交逐切分计数，同时记录原生 CoNLL 句界、空段、重复图和 flat 导出对应关系。现阶段对文本计数的冲突标记待确认，保留全部正式口径。[组织方任务](https://alt.qcri.org/semeval2016/task9/) · [论文](https://aclanthology.org/S16-1167/) · [官方仓库](https://github.com/HIT-SCIR/SemEval-2016)

## 获取线索和审查结果

| 检索范围 | 取得的证据与申请动作 |
|---|---|
| 汉语框架、构式与嵌套角色 | CFSP 2024 README 指定 CC BY-NC 4.0，并限制评测集用途，历史入口要求比赛实名、报名与数据密码。CFSP 2025 论文报告 22,000 例、703 框架、690 个嵌套句和 101 种嵌套助元，官方天池 532338。向山西大学主办方申请年份对应快照和各 split 的脱离比赛使用许可。《以A为B》23,849 例和 141 框架，源自《人民日报》新闻，向论文通讯作者请求语料与源文权限。 [CFSP 2024 入口](https://github.com/SXUCFN/The-2nd-Chinese-Frame-Semantic-Parsing) · [CFSP 2025 论文](https://aclanthology.org/2025.ccl-2.7/) · [构式论文](https://aclanthology.org/2024.ccl-1.63/) |
| 成分句法、SRL、语义图与句式 | CPB3、CAMR2、CTB9、SPS 均由 LDC 按产品协议获取。申请表列本机科研、标注派生、评测发表和语料传递范围，负责人登录核查本机构成员状态及具体费用后办理。SPS 区分目录概览的 119,627 tokens 与目录表格的 119,267 characters。CPB3 的 26,467 动词 frameset 与 1,528 名词 frameset 不是物理文件数。 [CPB3](https://catalog.ldc.upenn.edu/LDC2013T13) · [CAMR2](https://catalog.ldc.upenn.edu/LDC2021T13) · [CTB9](https://catalog.ldc.upenn.edu/LDC2016T13) · [SPS](https://catalog.ldc.upenn.edu/LDC2025T06) |
| 叙实性与意合 | FIE 2025 已留存两份官方 v3 许可的散列。数据许可限参赛者以及高校、科研机构科研，禁止商业。参赛协议另限制团队访问及外传。正式测试只在竞赛窗口开放，申请应同时确认项目机构准入、自然语料与手工题范围。CPG 论文报 5,000 条，其中 CTB8 新闻 3,246、BCC 国际中文教育 1,754，官方仓库根未检出 LICENSE，联系组织方确认上游材料和评测切分。 [FIE 官方许可](https://github.com/UM-FAH-Yuan/FIE2025/tree/be35affa8096250c4933ffcf8c9546cfa1cf758c/Agreement%20%26%20License) · [FIE 总结](https://aclanthology.org/2025.ccl-2.20/) · [CPG 总结](https://aclanthology.org/2024.ccl-3.9/) |
| PDTB、中文连接词与额外 RST 树库 | LDC 的 CDTB 0.5 取 CTB8 新华社子集；CoNLL 2016 再加新标注，需分别核准数据条款。MCDTB 小组公开论文链接指向 Figshare 私有共享地址并标 CC BY 4.0，源素材为 CTB8，待确认下载中哪些文件仅含标注。Chinese DiMLex 仓库条款的适用说明指向德语连接词，请作者核实中文数据及原例句。西中 RST 可免费使用的目录字段有记录，语料站连接限时内未返回可核验快照。 [CDTB](https://catalog.ldc.upenn.edu/LDC2014T21) · [CoNLL 2016](https://www.cs.brandeis.edu/~clp/conll16st/rules.html) · [MCDTB](https://aclanthology.org/C18-1296/) · [DiMLex](https://github.com/discourse-lab/chinese-dimlex) · [西中 RST](https://live.european-language-grid.eu/catalogue/corpus/12965) |
| 共指和零项回指 | OntoNotes 5.0 中文需要产品协议，CoNLL 评测子集需追其许可。受控 WSC-ZA 论文报告 120 最小对、240 句，作者数据声明指示联系，申请时核实其 WSC 派生权和对照体使用条件。 [OntoNotes](https://catalog.ldc.upenn.edu/LDC2013T19) · [零项回指研究](https://aclanthology.org/W18-65/) · [WSC-ZA](https://www.mdpi.com/2073-8994/18/1/47) |
| 文档级事件 | DocFEE 的 Figshare v3 公布 CC BY 4.0，代码库根没有许可证，底层上市公司公告权利另列。作者仓库另有数据归档，需通过固定 Git blob 和 Figshare 所给 MD5 对照。DuEE 优先走百度官方目录后核验具体赛版数据许可，Paddle 软件许可证不能替代比赛数据条款。 [DocFEE 论文](https://doi.org/10.1038/s41597-025-05083-9) · [数据 DOI](https://doi.org/10.6084/m9.figshare.28632464.v3) · [DuEE](https://nlp.baidu.com/homepage/researchIntro/dataSet) |

GCDT 的私有比较表使用原生 CoNLL-U 句文本和词元词形，DocFEE 使用原生全文并保留切分。文档多视图相同、上游相同和句段重复分别计量。评测包或正式版授权未取得时，来源关系以论文已指出的范围为准。

## 复跑

在本地构建目录保留清单中的 GCDT 和 DocFEE ZIP、DocFEE Figshare 元数据与 FIE 两份官方许可。用 Python 3.11 或更新版本在此模块执行以下命令。审计脚本检查 ZIP 成员路径、CRC、GCDT 固定包 SHA-256、DocFEE 内层 Git blob、Figshare 发布 MD5，随后按上述口径计数。完整原文的比对投影写入本地受控目录。

```powershell
python -X utf8 tools/annotation_audit.py <SR02-build> metadata/annotation_file_manifest.json
python -X utf8 tools/annotation_catalog.py <SR02-build> metadata
```
