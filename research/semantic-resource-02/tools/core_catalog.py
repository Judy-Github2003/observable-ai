"""Catalog pinned local resources and the acquisition receipts owned by this lane.

Codex, 2026-12-01. Reuse measured counts and publish only file metadata.
"""
from argparse import ArgumentParser
import bz2
import json
from pathlib import Path

from inventory import fileinfo

DAY = "2026-12-01"


def load(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def file_fields(item):
    return {key: item[key] for key in ("path", "bytes", "sha256")}


def record(key, title, kind, url, profiles, focus, license_text, code=None, annotation=None, *,
           access="LOCAL_ALREADY_PRESENT", rights="CLEAR_FOR_LOCAL_RESEARCH",
           decision="REUSE_LOCAL", distribution="需按所列条款逐层核验，交付仅含元数据",
           gate=None, note=None, reported=None):
    return dict(resource_id=key, title=title, resource_type=kind, official_url=url,
                language_profiles=profiles.split("|"), annotation_focus=focus.split("|"),
                reported_scope=reported or {}, access_status=access, rights_status=rights,
                retrieved_at=DAY, decision=decision,
                local_status="NOT_PRESENT",
                rights=dict(code_license=code, data_license=license_text,
                            annotation_license=annotation, access_agreement=gate,
                            redistribution_raw=distribution, redistribution_derived=distribution),
                notes=[note] if note else [])


def count_text_archive(path):
    with bz2.open(path, "rb") as stream:
        return sum(bool(line.strip()) for line in stream)


def main(project, target):
    private = project / "build/semantic-resource-02/private"
    inventory_path = private / "LOCAL_FILE_HASHES.json"
    inv = load(inventory_path)
    normalized = inv["foundation_normalized"]
    historical = inv["historical_experiment_assets"]
    raw = {entry["source_id"]: entry for entry in inv["foundation_raw"] + inv["ud_r219_original"]}
    records, receipts = [], []

    def add(r, files=(), actual=None, version=None, result="LOCAL_REUSED", error=None, route=None):
        if files:
            r.update(local_status="PRESENT_HASH_VERIFIED", files=[file_fields(f) for f in files])
            r["local_path"] = r["files"][0]["path"]
        if actual:
            r["actual_local_scope"] = actual
        if version:
            r["version"] = version
        records.append(r)
        receipts.append(dict(resource_id=r["resource_id"], official_url=r["official_url"],
                             access_status=r["access_status"], retrieval_time=DAY, result=result,
                             files=r.get("files", []), error=error,
                             command_or_route=route or r["official_url"],
                             rights_note=r["rights"]["redistribution_raw"]))

    common = ("WordNet License", "https://wordnet.princeton.edu/license-and-commercial-use")
    local_lex = [
        ("COW-1.1", "Chinese Open WordNet 1.1", "https://bond-lab.github.io/cow/",
         "zh|zh-Hant", "lexical_entry|lexical_sense|synset", "COW 专用许可（软件和数据库），保留完整署名及免责声明",
         "COW 专用许可", "本地 WN-LMF 原始数据库与规范化文件均核对；独立义项不按表面去重。固定版仍沿用本地发布包的原始声明。"),
        ("HOWNET-OPEN", "OpenHowNet 核心词义与义原", "https://github.com/thunlp/OpenHowNet",
         "zh|en", "sense|sememe|role", "项目方邀请科研使用并要求引用；独立下载的词典原始载荷许可未明确",
         "MIT（API 代码）", "继续复用本机已冻结文件计算本地词形数，只公开聚合；不推导义项对齐。"),
        ("OMW-EN-2.0", "Open Multilingual Wordnet English 2.0", "https://github.com/omwn/omw-data",
         "en", "synset|lexical_sense", common[0], None, "English WordNet 词义映射参考，不能当作中文原生标注。"),
        ("PWN-3.0", "Princeton WordNet 3.0", common[1], "en", "synset|lexical_sense",
         common[0], common[0], "本机英文词义参照。"),
        ("PWN-3.1", "Princeton WordNet 3.1", common[1], "en", "synset|lexical_sense",
         common[0], common[0], "与 3.0 保留版本区别。"),
    ]
    for key, title, url, profiles, focus, license_text, code, note in local_lex:
        n = normalized[key]
        r = record(key, title, "LEXICON", url, profiles, focus, license_text, code, license_text, note=note)
        add(r, [*raw[key]["files"], n],
            {"normalized_rows": n["actual_lines"], "kind_counts": n.get("official_kind_receipt")}, n["version"])

    for key, title, slug, profile, license_text, source in [
        ("UD-GSDSIMP", "UD Chinese GSDSimp", "zh_gsdsimp", "cmn-Hans", "CC BY-SA 4.0", "书面维基，繁转简的平行元数据保留"),
        ("UD-CHINESE-BEGINNER", "UD Chinese Beginner", "zh_beginner", "cmn-Hans-teaching", "CC BY-NC-SA 3.0", "Chinese Grammar Wiki 分级教材"),
        ("UD-CHINESE-HK", "UD Chinese HK", "zh_hk", "cmn-Hant-HK", "CC BY-SA 4.0", "香港电影字幕和立法会记录的繁体中文层，与 Cantonese HK 平行"),
        ("UD-YUE-HK", "UD Cantonese HK", "yue_hk", "yue-Hant-HK", "CC BY-SA 4.0", "粤语平行样本"),
        ("UD-CHINESE-CFL", "UD Chinese CFL", "zh_cfl", "cmn-Hans-learner", "CC BY-SA 4.0", "二语学习者作文"),
    ]:
        r = record(key, title, "TREEBANK", f"https://universaldependencies.org/treebanks/{slug}/index.html",
                   profile, "UD syntax|morphology", license_text, None, license_text, note=source,
                   rights="NONCOMMERCIAL_ONLY" if "-NC-" in license_text else "CLEAR_FOR_PUBLIC_REUSE")
        sent = historical["sc01_authentic_corpus"]["units"]["sources"][key]
        add(r, raw[key]["files"], {"files": len(raw[key]["files"]), "prior_projection_sentence_rows": sent}, "r2.19")

    tatoeba = record("TATOEBA-CMN-LOCAL", "Tatoeba 本地中文句子快照", "TREEBANK",
                     "https://tatoeba.org/en/downloads", "cmn-Hans|cmn-Hant", "contributed sentences",
                     "文本默认 CC BY 2.0 FR，可有条目级 CC0", "AGPL-3.0（网站项目，另计）",
                     None, note="众包例句，来源 ID 可对齐。旧 TSV 缺作者列，公开逐条引用须恢复可归属的句子链接或署名；音频逐条授权。")
    add(tatoeba, [historical["tatoeba_local_upstream"]],
        {"raw_tsv_nonempty_rows": count_text_archive(project / historical["tatoeba_local_upstream"]["path"]),
         "prior_projection_sentence_rows": 88831},
        "DATA-01 local pinned snapshot")
    baseline = record("SC01-AUTHENTIC-98457", "SC01 冻结真实中文句子索引", "TREEBANK",
                      "https://github.com/Judy-Github2003/observable-ai/pull/6",
                      "cmn-Hans|cmn-Hant|yue-Hant-HK|cmn-Hans-learner", "cross-source sentence index",
                      "Tatoeba、各树库分别授权", None, "按源文件；统一索引保留来源",
                      note="发现口径按 98,457 条原始 ID，重复表面另算。")
    add(baseline, [historical["sc01_authentic_corpus"]],
        historical["sc01_authentic_corpus"]["units"], "SC01 pinned r2")

    for key, title, url, profile, kind, focus, note in [
        ("UD-CLASSICAL-CHINESE-KYOTO", "UD Classical Chinese Kyoto", "https://universaldependencies.org/treebanks/lzh_kyoto/",
         "lzh", "TREEBANK", "historical dependency syntax|morphology",
         "官网总览列公有领域，固定下载随包 LICENSE.txt 为 CC BY-SA 4.0。本轮保留较严格条款，书/章资料边界依上游元数据。"),
        ("UD-CHINESE-PUD", "UD Chinese PUD", "https://universaldependencies.org/treebanks/zh_pud/index.html",
         "cmn-Hant-translated", "TREEBANK", "parallel dependency syntax|morphology",
         "官方测试分片含翻译及平行 ID。原文域与翻译路径单列；# newdoc 标志不能视为独立原始文章数。"),
        ("UD-CHINESE-GSD", "UD Chinese GSD（繁体）", "https://universaldependencies.org/treebanks/zh_gsd/index.html",
         "cmn-Hant", "TREEBANK", "parallel dependency syntax|morphology",
         "与本机简体版通过原生 parallel_id 对齐。两种字形版本保留相同切分组。"),
        ("UD-CLASSICAL-CHINESE-TUECL", "UD Classical Chinese TueCL", "https://universaldependencies.org/treebanks/lzh_tuecl/index.html",
         "lzh", "TREEBANK", "historical dependency syntax|morphology",
         "独立人工标注的官方测试分片，须与京都版按文本和来源分组核重。"),
        ("TONGJIAZI-CCL2023", "古汉语通假字资源库", "https://aclanthology.org/2023.ccl-1.47/",
         "lzh", "LEXICON", "phonographic borrowing|graph|annotated corpus|evaluation",
         "文本、知识库及评测分别统计。固定归档中的三份压缩包使用作者 README 明示的公开解包口令通过 CRC，保留原书版本来源。"),
    ]:
        a = load(private / f"{key}.receipt.json")
        license_text = a["data_license"]
        r = record(key, title, kind, url, profile, focus, license_text,
                   license_text if key.startswith("TONGJIAZI") else None, license_text,
                   access="DOWNLOAD_NOW", rights="CLEAR_FOR_LOCAL_RESEARCH" if key.endswith("KYOTO")
                   else "CLEAR_FOR_PUBLIC_REUSE", decision="P0_ACQUIRE", note=note,
                   reported={"paper_corpus_approx": 11000, "paper_nodes": 4185, "paper_edges": 8350,
                             "paper_evaluation_rows": 19678} if key.startswith("TONGJIAZI") else
                   {"release": "UD r2.19; see official treebank description"})
        r["annotation_quality"] = {"guidelines": url if key.startswith("TONGJIAZI") else
                                   "https://universaldependencies.org/guidelines.html",
                                   "agreement": None, "license_evidence": a.get("license_file")
                                   or "https://github.com/frederick-wang/tongjiazi-resources",
                                   "release_commit": a.get("commit") or a["version"]}
        actual = dict(a["parsed"], extracted_files=a["extracted_file_count"],
                      extracted_bytes=a["extracted_bytes"], archive_bytes=a["archive"]["bytes"],
                      splits=a.get("split_counts"), crc_verified=a["crc_verified"])
        add(r, [a["archive"], *a["extracted_files"]], actual, a["version"], "DOWNLOADED",
            route=a["download_url"])

    for key, title, url, kind, focus, access, decision, gate, note, reported in [
        ("ASACC", "中央研究院古漢語文獻語料庫", "https://ancientchinese.ling.sinica.edu.tw/ASACC_version/",
         "TREEBANK", "historical concordance|edition metadata", "SEARCH_ONLY", "P2_MONITOR",
         "按文献版本检索。通过研究所联系窗口申请指定历史分区及允许用途。",
         "有现代标点、整理、校注版本并列，未核验统一批量授权。", {}),
        ("CTEXT", "Chinese Text Project 中国哲学书电子化计划", "https://ctext.org/faq",
         "LEXICON", "classical text concordance", "SEARCH_ONLY", "P2_MONITOR",
         "官网 FAQ 与 Data Wiki/API 条款分开核对，逐书核实版本，再向维护者申请固定快照。",
         "任务中保留查询线索；无统一批量数据授权。浏览器读取 FAQ 遭 HTTP 403。", {}),
        ("CHANT", "香港中文大学汉达文库", "https://www.chant.org/",
         "TREEBANK", "historical concordance|edition provenance", "REQUEST_PERMISSION", "P2_MONITOR",
         "先查机构图书馆是否订阅，再向汉达文库索取指明库、篇章、版本的书面研究许可。",
         "官方提供查询手册。未核验批量下载与现代整理权利。", {}),
        ("ACH-SDP-24HISTORIES", "基于二十四史的古汉语语义依存库", "https://aclanthology.org/2022.ccl-1.40/",
         "SEMANTIC_DEPENDENCY", "event|participant|semantic dependency", "REQUEST_PERMISSION", "P1_REQUEST",
         "由论文通讯作者确认完整标注版、标注规范、历史底本和本地研究条件。",
         "作者报告标注一致率 kappa 78.83%。没有核验到许可明确的完整下载。", {"sentences": 3000, "kappa": 0.7883}),
        ("ANCIENT-WSD-CCL2021", "古汉语历时词义标注", "https://aclanthology.org/2021.ccl-1.50/",
         "WSD_CORPUS", "diachronic lexicography|sense labels", "RIGHTS_UNKNOWN", "P1_REQUEST",
         "向论文作者确认两张工作表的底本权限及数据、义项衍生发布条款。",
         "作者提供 https://github.com/iris2hu/ancient_chinese_sense_annotation ，两张工作表所在仓库未见许可。", {}),
        ("CHISIEC", "CHisIEC 古汉语历史信息抽取标注", "https://aclanthology.org/2024.lrec-main.283/",
         "SEMANTIC_GRAPH", "historical entity|relation", "RIGHTS_UNKNOWN", "P1_REQUEST",
         "通过论文作者确认固定 NER/RE 数据包、二十四史各底本以及代码和数据再分发书面条款。",
         "论文链接官方作者仓库 https://github.com/tangxuemei1995/CHisIEC ，该仓库官方 license API 返回 HTTP 404；论文 CC BY-NC 不覆盖所有载荷。",
         {"books": 13, "named_entities": 14194, "relations": 8609}),
        ("UD-CHINESE-PATENTCHAR", "UD Chinese PatentChar", "https://github.com/UniversalDependencies/UD_Chinese-PatentChar",
         "TREEBANK", "patent claims|character syntax", "RIGHTS_UNKNOWN", "P1_REQUEST",
         "请 UD 维护者确认 r2.19 README 所列 NC 条款与 LICENSE.txt 的适用范围及 CNIPA 原文权利。",
         "专利权利要求，字符级人工结构转换为 UD。许可冲突范围尚未澄清。", {}),
        ("FANYA-HANWEN", "泛亚汉文语料库", "https://github.com/ShiraTheMogul/fanyahanwen-corpus",
         "TREEBANK", "East Asian classical text metadata", "SEARCH_ONLY", "P2_MONITOR",
         "使用仓库书目定位候选版本，按书分别核对来源与公开下载；项目网站请求曾超时。",
         "仓库声明 CC BY-SA 4.0，现代底本与译注权利独立。全文标注证据欠缺。", {}),
        ("GUJILAB-CLASSICAL", "Gujilab Structured Classical Chinese Corpus", "https://huggingface.co/datasets/gujilab/chinese-classical-corpus",
         "TREEBANK", "classical document text", "RIGHTS_UNKNOWN", "P2_MONITOR",
         "请维护者提供逐书版本和来源许可清单。",
         "数据卡整体标 CC0，逐书声明未核实。与作者另外发布的模型生成题分开，未验证人工语义标注。", {}),
    ]:
        r = record(key, title, kind, url, "lzh", focus, None, access=access,
                   rights="UNKNOWN", decision=decision, gate=gate, note=note, reported=reported)
        add(r, result="BLOCKED" if access in {"REQUEST_PERMISSION", "RIGHTS_UNKNOWN"} else "NOT_ATTEMPTED",
            error=note, route=gate)

    for key, title, url, kind, focus, route, note, reported, license_text in [
        ("CNESP", "CNeSp 汉语否定与推测语料", "https://aclanthology.org/P15-1064/",
         "DISCOURSE_TREEBANK", "negation cue|speculation cue|scope",
         "联系 ACL 论文中的苏州大学通讯作者，申请官方固定下载和逐域授权。",
         "作者明确允许科研免费下载。论文中的 HTTP 与对应 HTTPS 在本机均返回 HTTP 410；未发现同一机构的可用替代。",
         {"sentences": 16841, "domains": ["scientific", "financial", "review"]}, "原作者明示研究使用；再分发未核验"),
        ("NEGPAR", "NegPar 英汉平行否定标注", "https://github.com/qianchu/NegPar",
         "DISCOURSE_TREEBANK", "negation cue|scope|negated event|parallel",
         "请作者确认中文译本和修订标注可用条款，保留四篇小说的平行来源。",
         "作者人工修订英文及投影后中文。官方仓库无 LICENSE，中文译本不继承英文原作公有领域状态。"
         "不下载中文原文。",
         {"stories": 4, "paper": "https://www.research.ed.ac.uk/files/74978955/NegPar.pdf"}, None),
        ("CSL-NEGATION-SCOPE", "汉语二语否定范围人工标注", "https://aclanthology.org/2021.bea-1.1/",
         "LEARNER_CORPUS", "negation scope|learner correction",
         "从论文的 PKU CoLI 作者路线索取 2021 版与学习者作文协议，询问分组和原文匿名处理条件。",
         "作者标注英语、日语母语者原句与母语改正文本。论文链接的入口仍未核验到固定文件及适用许可。",
         {"learner_sentences": 8000}, None),
        ("CLIMP", "CLiMP 汉语最小对立控制集", "https://github.com/beileixiang/CLiMP",
         "GRAMMAR_KB", "classifier agreement|complement selection|syntactic contrasts",
         "由作者确认固定 CLiMP_corpus.zip、数据和生成规则条款。",
         "仓库显示语料 ZIP，官方 license API 返回 404。合成最小对立可用于控制，需与自然来源分开。",
         {"contrasts": 16, "pairs_per_contrast": 1000, "paper": "https://arxiv.org/abs/2101.11131"}, None),
        ("EXDLEF", "ExDLEF 篇章级事件事实性库",
         "https://jcst.ict.ac.cn/cn/article/doi/10.1007/s11390-024-2655-1",
         "SEMANTIC_GRAPH", "event factuality|certainty|negation",
         "向论文作者申请固定数据、原始新闻来源和文档/事件权利，确认 DLEF-v2 的继承条件。",
         "论文给出五类事实性，但公布的统计表不是完整文本语料。保留事件、文档与句间范围差异。",
         {"chinese_factuality_table_rows": 5150, "english_factuality_table_rows": 5030}, None),
        ("DEIE", "DEIE 中文新闻篇章事件标注", "https://aclanthology.org/2024.lrec-main.410/",
         "SEMANTIC_GRAPH", "cross-sentence events|arguments|event relations",
         "向论文通讯作者确认 GitHub 固定发布包的新闻原文、标注、派生分发许可。",
         "官方作者仓库 https://github.com/Lilice-r/DEIE 发布 train/dev/test；license API 返回 404。论文 CC BY-NC 不覆盖语料。",
         {"documents": 20000, "events_approx": 56000, "arguments_approx": 242000}, None),
    ]:
        r = record(key, title, kind, url, "cmn-Hans", focus, license_text,
                   access="DOWNLOAD_NOW" if key == "CNESP" else "REQUEST_PERMISSION",
                   rights="CLEAR_FOR_LOCAL_RESEARCH" if key == "CNESP" else "UNKNOWN",
                   decision="P1_REQUEST", gate=route, note=note, reported=reported)
        add(r, result="BLOCKED", error=note, route=route)

    write(target / "metadata/records-core.json", records)
    write(target / "metadata/receipts-core.json", receipts)
    core_summary = dict(inv)
    core_summary["foundation_raw"] = [
        {key: value for key, value in item.items() if key != "files"} | {
            "physical_files": len(item["files"]),
            "bytes": sum(f["bytes"] for f in item["files"]),
            "matched": sum(f["status"] == "SHA_MATCH" for f in item["files"])}
        for item in inv["foundation_raw"]]
    core_summary["private_dictionaries"] = {
        "catalogued_databases": len(inv["private_dictionaries"]),
        "status": "file hashes, sizes and table counts retained in local inventory only; text not read"}
    core_summary.pop("audit_root")
    core_summary["full_local_inventory"] = fileinfo(inventory_path, project)
    write(target / "evidence/LOCAL_INVENTORY_SUMMARY.json", core_summary)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    main(args.root.resolve(), Path(__file__).resolve().parents[1])
