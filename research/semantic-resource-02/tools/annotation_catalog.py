"""Codex, 2026-12-01. Write annotation resource records and acquisition receipts."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from annotation_audit import DOCFEE_BLOB, DOCFEE_COMMIT, GCDT_COMMIT, file_record


OBSERVED_AT = "2026-12-01"
AGREEMENT = "https://www.ldc.upenn.edu/language-resources/data/obtaining"
FIE_COMMIT = "be35affa8096250c4933ffcf8c9546cfa1cf758c"


def rights(data=None, annotation=None, code=None, raw="未确认，原始内容留在受控本机。",
           derived="本轮仅发布书目与聚合统计。", **extra):
    return {"data_license": data, "annotation_license": annotation,
            "code_license": code, "redistribution_raw": raw,
            "redistribution_derived": derived, **extra}


def record(id, title, kind, official_url, profiles, reported, focus, *notes, **fields):
    base = {
        "resource_id": id, "title": title, "resource_type": kind,
        "official_url": official_url,
        "language_profiles": profiles.split(" / "),
        "reported_scope": reported, "annotation_focus": focus.split(" / "),
        "access_status": "REQUEST_PERMISSION", "rights_status": "UNKNOWN",
        "local_status": "NOT_PRESENT", "decision": "P1_REQUEST",
        "rights": rights(), "notes": list(notes),
    }
    base.update(fields)
    return base


def ldc(suffix, id, title, kind, profiles, reported, focus, *notes, **fields):
    return record(
        id, title, kind, f"https://catalog.ldc.upenn.edu/{suffix}", profiles, reported, focus,
        *notes,
        "登录或注册 LDC，选择产品，按机构会员状态检查适用价格与产品用户协议。由负责人核准条款和费用后，使用 LDC Web Download。",
        doi_or_catalog_id=suffix, rights_status="RESTRICTED_AGREEMENT",
        rights=rights("LDC 产品用户协议", "LDC 产品用户协议",
                      raw="受适用产品协议限制，正文和标注留在授权范围内。",
                      derived="申请时单列派生材料、公开评测与再分发拟用范围。",
                      access_agreement=AGREEMENT), **fields)


def catalog(manifest, build):
    gcdt = manifest["GCDT"]
    docfee = manifest.get("DOCFEE")
    docfee_dir = build / "private/downloads/DOCFEE"
    docfee_metadata = docfee_dir / "figshare-v3-metadata.json"
    fie_dir = build / "private/downloads/FIE2025"
    fie_files = [file_record(fie_dir / name, build)
                 for name in ("data-license-v3.pdf", "competition-agreement-v3.pdf")]
    return [
        record("SEMEVAL-2016-TASK9", "SemEval-2016 Task 9 Chinese Semantic Dependency Parsing",
               "SEMANTIC_DEPENDENCY", "https://alt.qcri.org/semeval2016/task9/",
               "普通话书面新闻 / 教材 / 口语化句", {"NEWS": 10068,
                   "TEXTBOOKS_task_and_paper_prose": 14793,
                   "TEXTBOOKS_paper_table2": [10817, 1546, 3096],
                   "TEXTBOOKS_repository_readme": [10754, 1535, 3073]},
               "语义依存有向无环图 / 多头词节点 / 语义弧标签",
               "任务页与论文正文报 14,793；论文表 2 合计 15,459；发布仓库 README 合计 15,362。NEWS 三方均为 10,068。未读取或统计正式语料行，原因是数据权利未明。",
               "已核对官方 Git 根树 921da4871874b9aa2adea3ab6b9b2c754ea78a16 的路径、blob 字节及对象 ID。新闻含前置 Chinese PropBank 6.01 来源，部分教材、新闻原文和标注权利应分别核准。",
               "向任务组织者确认精确 release、分文件样本数、正文与标注的许可、以及 CPB/教材上游权益，再按获批范围使用唯一来源。",
               overlap=["潜在的 CPB/CTB 上游重叠。未核验句级交集。"],
               annotation_quality={"reported_design": "人工语义依存标注与官方评测。"},
               rights=rights(data="组织者宣布发布，未检出授权条款。",
                             annotation="未检出仓库或评测活动适用的许可。",
                             code="发布仓库根树无 LICENSE。")),
        record("GCDT", "Georgetown Chinese Discourse Treebank", "DISCOURSE_TREEBANK",
               "https://github.com/logan-siyao-peng/GCDT",
               "普通话学术文本 / 传记 / 访谈 / 新闻 / 指导文",
               {"documents": 50, "tokens": 62905, "edus": 9717, "genres": 5},
               "RST EDU 边界 / 核心地位 / 修辞关系 / 文档元数据 / 派生的句法辅助视图",
               "按 6846a7e 提交，正文 XML、原生 RS3、CoNLL-U 相同 50 个文档 ID。另有 5 份复标，派生、自动翻译和训练工具目录不再累计为新增人工样本。",
               "双标五份为论文 IAA，正式源中有 1 份正文 XML 首行无法严格解析，已独立读取其同 ID RS3 与 CoNLL-U，保留原 bytes。",
               version=GCDT_COMMIT, doi_or_catalog_id="10.18653/v1/2022.aacl-short.47",
               actual_local_scope=gcdt["scope"], files=[gcdt["archive"]],
               rights=rights("论文说明 CC-BY（未注明版本，保留逐文来源）",
                             "论文说明 CC-BY（未注明版本），同一声明包含标注指南",
                             "Apache-2.0（仓库代码）",
                             raw="核对逐文署名及原站级条款后按适用 CC-BY 履行义务。本轮原文和标注仅本机。",
                             derived="派生标注和图含可维护署名、版本、源文链接及适用上游限制。",
                             model_license=None),
               annotation_quality={"human_rst": True,
                                   "derived_syntax": "CoNLL-U 辅助层含自动句法，非人工 UD 金标准",
                                   "edus_word_agreement": 0.974, "edus_kappa": 0.89,
                                   "parseval_span_nuclearity_relation": [84.27, 66.15, 57.77]},
               access_status="DOWNLOAD_NOW", rights_status="CLEAR_FOR_LOCAL_RESEARCH",
               local_status="PRESENT_HASH_VERIFIED", decision="P0_ACQUIRE",
               local_path="private/downloads/GCDT"),
        record("CFSP-2024", "第 2 届汉语框架语义解析评测（CCL 2024）", "FRAME_CORPUS",
               "https://github.com/SXUCFN/The-2nd-Chinese-Frame-Semantic-Parsing",
               "普通话书面语 / 新闻",
               {"evaluation_annotated_examples": 22000, "frames_approx": 695},
               "框架识别 / 助元识别与角色 / 词项或构式框架触发",
               "官方 README 要求天池账户、参赛实名，以及邮件报名表后取得数据解压密码，2024 窗口已结束。向山西大学主办方请求 archive 与离线科研授权，保留只用于评测的划分约束。",
               "CFN 1.0 文档小样已存在，未发现正式比赛 release。候选与 CFSP 2025 同框架家族，切分重叠须靠目标跨度和官方文档/句号核对。",
               version="CCL2024",
               annotation_quality={"released_design": "人工框架目标与句内角色跨距，保留构式目标及测试表述。"},
               access_status="USER_APPROVAL_REQUIRED", rights_status="NONCOMMERCIAL_ONLY",
               rights=rights(data="CC BY-NC 4.0（官方评测仓库），非营利科学研究。",
                             annotation="官方数据集条款为 CC BY-NC 4.0，具体切分用途和上游仍须核准。",
                             code="未核验独立代码许可。",
                             raw="基础许可含非商业分享及归属条件，竞赛获取、原文及切分另受实际条款限制。",
                             derived="在非商业和署名范围内核对上游条款，并保留验证集与测试集的竞赛使用限制。",
                             access_agreement="https://github.com/SXUCFN/The-2nd-Chinese-Frame-Semantic-Parsing")),
        record("CFSP-2025", "第 3 届汉语框架语义解析评测（CCL 2025）", "FRAME_CORPUS",
               "https://tianchi.aliyun.com/competition/entrance/532338",
               "普通话书面语 / 新闻",
               {"evaluation_annotated_examples": 22000, "frames": 703,
                "new_nested_sentences": 690, "nested_role_types": 101,
                "sentences_train_dev_test_a_test_b": [10700, 2300, 4400, 4600],
                "nested_train_dev_test_a_test_b": [423, 52, 81, 134]},
               "框架与助元 / 嵌套角色 / 词或构式激活",
               "官方天池说明 A/B 榜保留长期训练，数据页提示登录。由负责人登录检查最新版比赛协议，再向山西大学论文通讯作者李茹及主办方确认科研范围与具体版本。作者任务仓库 https://github.com/SXUNLP/The-3nd-Chinese-Frame-Semantic-Parsing。",
               "既有 CFN 1.0 小样与正式评测语料分开，2024/2025 有版本沿袭，未知具体句级复用。",
               version="2025 / CFN 2.2",
               annotation_quality={"nested_roles": "在同一句内标注不同跨度的嵌套角色，论文报告 690 句。"},
               access_status="REGISTER_AND_DOWNLOAD",
               rights=rights(data="天池比赛专用入口，具体数据条款待核验。",
                             annotation="正式发布标注权利待主办方确认。",
                             access_agreement="https://tianchi.aliyun.com/competition/entrance/532338")),
        record("YI-A-WEI-B", "面向“以A为B”构式语义场景的汉语框架识别数据集",
               "FRAME_CORPUS", "https://aclanthology.org/2024.ccl-1.63/",
               "现代汉语新闻",
               {"examples": 23849, "frames": 141}, "条件成分与构式触发 / 框架识别",
               "新闻来源为《人民日报》2020。联系山西大学论文通讯作者李茹索取完整版本、构式标注规范、分割和对原文的本机科研许可。",
               "论文公开版的许可覆盖论文，未核验数据版本与上游新闻再分发权。",
               annotation_quality={"reported_design": "构式场景区分并匹配框架。"}),
        ldc("LDC2013T13", "CPB3", "Chinese PropBank 3.0", "SRL_CORPUS",
            "普通话 / CTB7 文本", {"verbal_propositions": 173206, "nominal_propositions": 14525,
                                         "verbal_framesets": 26467, "nominal_framesets": 1528},
            "谓词框架 / 动词和名词论元",
            "本机有历史 CPB 1.0 XML 预览及 NLP-IR，未发现正式 CPB3。正文底本 CTB 7.0 另按 LDC2010T07 核准。",
            annotation_quality={"reported_design": "述词实例标注、配套述词 frame 文件，官方提供指南。"},
            overlap=["CPB3 对 CTB7 文件关联，上游历史版本与 CTB9 相关。"]),
        ldc("LDC2021T13", "CAMR2", "Chinese Abstract Meaning Representation 2.0", "SEMANTIC_GRAPH",
            "普通话新闻 / 论坛 / 博客",
            {"sentences": 20078, "three_parallel_views": 3}, "概念与关系图 / 词图对齐 / 并列的语法依存",
            "官方目录列 CTB8 底本。三种视图为同一语料 ID；CAMR1 及后续任务公开样例单独核验，均不计为本机 CAMR2。",
            annotation_quality={"reported_design": "人工 CAMR 与图/词关系对齐，传统 AMR 和句法依存转换另列。"},
            overlap=["与 CTB8 同源。20078 是句数，不能乘以三种格式。"]),
        ldc("LDC2016T13", "CTB9", "Chinese Treebank 9.0", "TREEBANK",
            "新闻 / 广播 / 论坛 / 网志 / 聊天 / 电话会话",
            {"files": 3726, "sentences": 132076, "words": 2084387, "characters": 3247331},
            "切词 / POS / Penn 括号成分句法",
            "四套导出视图共享正文。许可页面列多个原创新闻机构与版权方，正式版未获取。",
            annotation_quality={"validation": "LDC 报告自动校验并人工检查。"},
            overlap=["前代 CTB 是 CAMR、CPB、CDTB 的底本之一。正式比对需要双边合规文档 ID。"]),
        ldc("LDC2025T06", "SPS-TREEBANK", "Chinese Sentence Pattern Structure Treebank",
            "TREEBANK", "现代汉语及古汉语 / 散文 / 小说 / 论著",
            {"sentences": 5016, "tokens_overview": 119627, "characters_table": 119267,
                "chapters": 27, "books": 6},
            "动态词词义与结构方式 / 小句成分 / 复句和句群的逻辑关系",
            "目录区分概览 tokens 119627 和来源表 characters 119267，非同一统计单位。项目源文涵盖文学和古籍，不推定书目所有作品同样许可。",
            annotation_quality={"validation": "三层标注 UTF-8 XML，目录报告自动校验并人工检查。"}),
        record("FIE2025", "中文叙实性推理评测 2025", "FRAME_CORPUS",
               "https://github.com/UM-FAH-Yuan/FIE2025",
               "普通话原创句 / 自然语料 CCL",
               {"total_items": 2988, "human_written": 845, "from_CCL_corpus": 2143},
               "补句命题真值 / 说者承诺 / 事实性与上下文",
               "天池入口 https://tianchi.aliyun.com/competition/entrance/532342/introduction；正式测试集仅在七天比赛窗口开放。联系澳门大学组织方确认项目是否符合科研机构准入及测试金标范围，分开明确自然语料和手工题。",
               "已核验官方 2025-01-23 v3 两份条款。数据使用许可限定参赛者及高校、科研机构科研，禁商业。许可要求传播时附许可并要求受众同意，参赛协议另外限制团队内访问，禁止外传。",
               "论文许可与数据文件分立。评测采用 T、F、U 三分。",
               version=f"2025-01-23 条款 / {FIE_COMMIT}",
               actual_local_scope={"license_documents": len(fie_files), "corpus_downloaded": False},
               annotation_quality={"reported_procedure": "三位语言学标注员独立标注并讨论，金标按多数决定。"},
               access_status="USER_APPROVAL_REQUIRED", rights_status="RESTRICTED_AGREEMENT",
               local_status="PARTIAL", files=fie_files,
               rights=rights(data="自定义数据使用许可 v3，限参赛者和高校、科研机构科研，不商业。",
                             annotation="数据文件及标注按 2025-01-23 正式数据许可。",
                             code="官方根目录未发现许可证。",
                             raw="参赛队受限于团队访问和禁止外传。拟科研使用受主体资格、许可原文和组织方授权约束。",
                             derived="论文与材料注明来源与组织方报告。对来源语料、补句与重用金标需另核准。",
                             access_agreement=f"https://github.com/UM-FAH-Yuan/FIE2025/tree/{FIE_COMMIT}/Agreement%20%26%20License")),
        record("CHINESE-PARATAXIS-GRAPH", "中文意合图解析评测 CCL24-Eval Task 2",
               "SEMANTIC_GRAPH", "https://github.com/gertrude95/Chinese-Parataxis-Graph-Parsing",
               "国际中文教育阅读材料 / 新闻",
               {"sentences": 5000, "train": 2000, "dev": 1000, "test": 1000, "blind": 1000,
                "ctb8_news": 3246, "bcc_chinese_education": 1754},
               "单根有向事件图 / 事件实体属性 / 语义关系",
               "主办方论文 §3 有 5,000 标注、官方仓库 HEAD 已核验。向组织方确认可提供的三套 JSON 和盲测、标注授权及 CTB8/BCC 上游条件。",
               "评测数据句级意合图框架，与理论所支持的跨句完整层次概念分开。",
               version="61f9fb8dd8ea71abe368d5e1a9abe21d31b91fd1",
               annotation_quality={"reported_review": "8 名具有语言学背景的研究生进行并复审，争议由专家检查。"},
               overlap=["CTB8 新闻 3246 条，BCC 国际中文教育 1754 条，仅来源级关系。"],
               rights=rights(data="组织者发布，含 CTB8 和 BCC，授权待确认。",
                             code="官方仓库未检出 LICENSE 档。",
                             annotation="未见独立标注许可。")),
        ldc("LDC2014T21", "CDTB-0.5", "Chinese Discourse TreeBank 0.5", "DISCOURSE_TREEBANK",
            "普通话书面新闻 / 新华社", {"words_approx": 73000, "relations_approx": 5500,
                                              "pipe_columns": 27},
            "PDTB 篇章连接关系 / 论元跨度 / 显式与隐式关系",
            "目录注明 CTB 8.0 新华社子集。获取时保留官方 27 字段中的空列，按已标文档区分实际关系数。",
            overlap=["CTB8 新华社子集，需合法文档 ID 做与 CAMR/CPG 的交集。"]),
        record("CONLL2016-CHINESE-DISCOURSE", "CoNLL-2016 Chinese Discourse Shared Task",
               "DISCOURSE_TREEBANK", "https://www.cs.brandeis.edu/~clp/conll16st/rules.html",
               "普通话新闻", {"reported_basis": "CDTB 0.5 和赛事增标文本"},
               "篇章关系 / 论元 / 新增盲测",
               "向 CoNLL-2016 主办方确认历史参与的数据协议与复用资格，并核查是否需要原始 CDTB/CTB LDC 权利。",
               overlap=["与 CDTB 0.5 有已知版本继承，实际比赛三份切分独立维护。"]),
        ldc("LDC2013T19", "ONTONOTES5-CHINESE", "OntoNotes 5.0 中文部分", "TREEBANK",
            "普通话新闻 / 广播 / 网络",
            {"Chinese_coreference_derived_paper_documents": 1729,
             "Chinese_coreference_derived_paper_mentions": 143620,
             "Chinese_recoverable_zero_pronouns_derived_paper": 17129},
            "成分句法 / 词义 / 谓词论元 / 共指 / 零指代",
            "具体计数来自研究论文的中文共指衍生口径，官方产品包含三种语言多个层次，复核应逐 layer 与文件清单进行。",
            overlap=["CoNLL-2012 中文共指任务采用 OntoNotes 原数据，保留原版授权链。"]),
        record("WSC-ZA", "Chinese Winograd-Style Zero Anaphora Benchmark", "TREEBANK",
               "https://www.mdpi.com/2073-8994/18/1/47", "普通话受控句",
               {"sentences": 240, "minimal_pairs": 120}, "零形回指 / 受控最小对 / 两个候选实体",
               "作者转换 New Chinese Collection of Winograd Schemas 的 284 句，手审排除 44 句。按文末数据声明询问作者实际文件和上游改编许可。",
               annotation_quality={"reported_design": "成对样例中改变消歧线索、保持候选及结构，适合最小差异对照。"}),
        record("MCDTB", "Chinese Macro Discourse TreeBank", "DISCOURSE_TREEBANK",
               "https://aclanthology.org/C18-1296/", "普通话新闻",
               {"documents": 720}, "宏观篇章结构 / 主题 / RST-like 核心性与修辞关系",
               "论文指向的 https://figshare.com/s/250474dba44e4161b040 显示私有共享与 CC BY 4.0。混合 CTB8 新闻，需作者确认附件是否仅含作者的标注层，否则先取得 CTB8 正文使用条件。",
               annotation_quality={"reported": "独立标注与核对，论文报告多项 κ 大于 0.6。"},
               rights=rights(data="使用 CTB8 源新闻，Figshare 页面许可不能单独证明上游授权。",
                             annotation="发布页面显示 CC BY 4.0，须核实适用到具体标注附件。")),
        record("CHINESE-DIMLEX", "Chinese DiMLex Discourse Connective Lexicon", "LEXICON",
               "https://github.com/discourse-lab/chinese-dimlex", "普通话书面语",
               {"connectives": 226}, "连接词 / 词形变体 / PDTB3 语义与 POS",
               "作者机构元数据列 226 连接词。仓库许可说明提到 German connective lexicon，请作者单独确认中文 XML 与引用例句的适用许可。",
               overlap=["可在取得文件后按连接词规范化键与 COW、HowNet 对齐。"]),
        record("RST-ZH-ES", "RST Spanish-Chinese Treebank", "DISCOURSE_TREEBANK",
               "https://live.european-language-grid.eu/catalogue/corpus/12965",
               "中文 / 西班牙语平行专业文本", {"reported_parallel_texts": 100},
               "双语篇章 RST / 跨语言对齐",
               "ELG 列可免费使用。出版者主页连接未响应，待确认可下载 release、词源文档与再分发范围。",
               annotation_quality={"rst": "人工 RST，词性自动标注。"},
               rights=rights(data="ELG 免费使用标记，完整发布与原文条件待确认。"),
               access_status="SEARCH_ONLY", decision="P2_MONITOR"),
        record("DUEE", "百度 DuEE 中文文档事件抽取资源", "SRL_CORPUS",
               "https://nlp.baidu.com/homepage/researchIntro/dataSet", "简体中文新闻",
               {"sentences_approx": 17000, "events_approx": 20000, "event_types": 65},
               "事件触发及论元 / 领域事件模式",
               "从百度项目页进入对应竞赛版，核查专用条款、上游文本、Gold 标注和开放的范围。DuEE、DuEE-Fin 版本分开。Paddle 工程代码许可不等于竞赛语料许可。"),
        record("DOCFEE", "DocFEE Document-Level Chinese Financial Event Extraction",
               "SRL_CORPUS", "https://doi.org/10.6084/m9.figshare.28632464.v3",
               "普通话上市公司财报和公告",
               {"documents_reported": 19044, "event_types": 9, "role_types": 38},
               "篇章级事件实例 / 事件论元 / 多事件多角色",
               "Figshare 数据 v3 CC BY 4.0。作者仓库提交归档包含两份正式语料，逐文件字节与 Figshare v3 声明的 MD5 一致。三份非语料附档未到货，Figshare 官方端点返回 HTTP 403。",
               "团队以人工、规则和 LLM 协作构建数据。论文验证中的人工参考子集与下载测试切分的逐项对应未核验。训练与测试分别有 14,148、200 行缺少 native doc_id，分析保留各切分局部行标识。",
               version="Figshare v3", doi_or_catalog_id="10.6084/m9.figshare.28632464.v3",
               access_status="DOWNLOAD_NOW", rights_status="CLEAR_FOR_LOCAL_RESEARCH",
               local_status="PRESENT_HASH_VERIFIED" if docfee else "PARTIAL",
               actual_local_scope=docfee["scope"] if docfee else {"metadata_receipt_only": True},
               annotation_quality={"reported_pipeline": "人机协作与大规模自动标注",
                                   "reported_agreement_kappa": 0.78,
                                   "reported_agreement_scope": "500 个抽样由 HAC-Ann 三个自动实例独立标注，论文验证口径"},
               decision="P0_ACQUIRE",
               files=([docfee["archive"]] if docfee else []) + [file_record(docfee_metadata, build)],
               rights=rights(data="CC BY 4.0（作者 Figshare 数据 v3）",
                             annotation="数据采集条目为 CC BY 4.0，正文公告版权须逐源确认。",
                             code="作者仓库没有根目录 LICENSE。",
                             raw="数据作者规定署名，底层公告权益仍须核对。本轮只保留本机版本。",
                             model_license=None)),
    ]


def receipts(records, build, manifest):
    results = []
    for entry in records:
        id = entry["resource_id"]
        receipt = {
            "resource_id": id, "official_url": entry["official_url"],
            "access_status": entry["access_status"], "retrieval_time": OBSERVED_AT,
            "result": "NOT_ATTEMPTED", "files": entry.get("files", []),
            "command_or_route": entry["notes"][-1],
            "rights_note": entry["rights"]["redistribution_raw"],
        }
        if receipt["files"]:
            receipt["retrieval_time"] = datetime.fromtimestamp(
                (build / receipt["files"][0]["path"]).stat().st_mtime, timezone.utc).isoformat()
        if id == "GCDT":
            receipt.update(
                result="DOWNLOADED", error=None,
                command_or_route=f"https://codeload.github.com/logan-siyao-peng/GCDT/zip/{GCDT_COMMIT}",
                rights_note="论文 CC-BY 源文、标注和指南，代码 Apache-2.0。完整文件级 SHA 另列。",
            )
        elif id == "DOCFEE":
            obtained = id in manifest
            receipt.update(
                result="DOWNLOADED" if obtained else "PARTIAL",
                error=("Figshare 附件路由 HTTP 403。经固定作者仓库快照验证语料均与 Figshare v3 声明匹配，三份非语料附档待取得。"
                       if obtained else "作者 Figshare 附件路由 HTTP 403，作者 GitHub 归档网络超时。"),
                command_or_route=(f"https://codeload.github.com/tongzhou21/DocFEE/zip/{DOCFEE_COMMIT} "
                                  f"（语料 Git blob {DOCFEE_BLOB}，对照 https://api.figshare.com/v2/articles/28632464）"),
            )
        elif id == "FIE2025":
            receipt.update(
                result="PARTIAL", error="仅取得并核验官方许可两份，正式文档与金标需按协议申请。",
                command_or_route=entry["rights"]["access_agreement"],
            )
        elif id == "SEMEVAL-2016-TASK9":
            receipt.update(
                result="BLOCKED", error="正式语料和派生材料的使用条款未找到。",
                command_or_route="https://api.github.com/repos/HIT-SCIR/SemEval-2016/git/trees/921da4871874b9aa2adea3ab6b9b2c754ea78a16?recursive=1 （仅树元数据）",
            )
        results.append(receipt)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("metadata", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.metadata / "annotation_file_manifest.json").read_text(encoding="utf-8"))
    resources = catalog(manifest, args.build)
    files = {"records-annotation.json": resources,
             "receipts-annotation.json": receipts(resources, args.build, manifest)}
    for filename, payload in files.items():
        (args.metadata / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
