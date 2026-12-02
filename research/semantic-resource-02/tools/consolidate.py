"""Consolidate reviewed resource metadata and real file receipts. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import re
import sys

HERE = Path(__file__).resolve().parents[1]
LANES = ("annotation", "core", "dialogue", "lexical")
PAYLOAD_RESULTS = {"DOWNLOADED", "PARTIAL"}


def read(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(payload, encoding="utf-8", newline="\n")


def write_markdown(path, lines):
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")


def by_id(filename):
    rows = [row for lane in LANES for row in read(HERE / "metadata" / f"{filename}-{lane}.json")]
    result = {row["resource_id"]: row for row in rows}
    if len(rows) != len(result):
        raise ValueError(f"duplicate resource ID in {filename}")
    return result


def canonical_file(item):
    path = item["path"].replace("\\", "/")
    if path.startswith("private/"):
        path = "build/semantic-resource-02/" + path
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or ":" in path or not path:
        raise ValueError(f"unexpected receipt path: {path}")
    if type(item["bytes"]) is not int or item["bytes"] < 0 or not re.fullmatch("[0-9a-f]{64}", item["sha256"]):
        raise ValueError(f"invalid measured receipt for {path}")
    return {"path": path, "bytes": item["bytes"], "sha256": item["sha256"]}


def actual_files(resource, items, manual):
    rows = {}
    for item in [*items, *manual.get(resource, {}).get("members", [])]:
        current = canonical_file(item)
        prior = rows.setdefault(current["path"], current)
        if prior != current:
            raise ValueError(f"inconsistent file receipt {current['path']}")
    return list(rows.values())


def validate(records, receipts, validation_deps):
    if validation_deps:
        sys.path.insert(0, str(validation_deps.resolve()))
    from jsonschema_rs import Draft202012Validator
    for schema, rows in [("resource_record", records), ("acquisition_receipt", receipts)]:
        validator = Draft202012Validator(read(HERE / "schemas" / f"{schema}.schema.json"), validate_formats=True)
        for item in rows:
            try:
                validator.validate(item)
            except ValueError as error:
                raise ValueError(f"{schema} invalid for {item['resource_id']}: {error}") from error
    for r, a in zip(records, receipts, strict=True):
        if any(r[key] != a[key] for key in ("resource_id", "access_status", "official_url")):
            raise ValueError(f"catalog and receipt disagree for {r['resource_id']}")
        if a["result"] in PAYLOAD_RESULTS | {"LOCAL_REUSED"} and not a["files"]:
            raise ValueError(f"successful receipt has no files for {r['resource_id']}")
        if not r.get("rights"):
            raise ValueError(f"missing rights assessment for {r['resource_id']}")


def render_cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r")):
        return "'" + text
    return text


def write_table(path, columns, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows([columns, *([render_cell(value) for value in row] for row in rows)])
    with path.open(encoding="utf-8-sig", newline="") as stream:
        result = list(csv.reader(stream, strict=True))
    if result[0] != columns or len(result) != len(rows) + 1 or any(len(r) != len(columns) for r in result):
        raise ValueError(f"CSV round-trip failed for {path.name}")
    if len({r[0] for r in result[1:]}) != len(rows):
        raise ValueError(f"invalid duplicate CSV resource IDs for {path.name}")


def receipts_by_path(receipts):
    paths = {}
    for a in receipts:
        for file in a["files"]:
            old = paths.setdefault(file["path"], file)
            if old != file:
                raise ValueError(f"resource receipts disagree on {file['path']}")
    return paths


def check_files(paths, root):
    for row in paths.values():
        path = (root / row["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size != row["bytes"]:
            raise ValueError(f"missing file or inconsistent size: {row['path']}")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != row["sha256"]:
                raise ValueError(f"hash mismatch for {row['path']}")


def documents(records, receipts, results, overlap):
    catalog = ["# 中文资源目录", "",
               "资源行保留原生标注对象、版本和语言背景。文件数、词形数、句数、片段数和关系数各用自身单位。"
               "完整原始计数及审查备注见资源机器表。", "",
               "| ID | 官方资源 | 适用层 | 获取状态 | 本机获取结果 |",
               "| --- | --- | --- | --- | --- |"]
    log = ["# 获取与本机复用回执", "",
           f"共 {len(records)} 项，完整获取 {results['downloads']} 项，部分获取 {results['partial']} 项，"
           f"既有复用 {results['local_reused']} 项。获取及解压留存 {results['acquired_unique_files']:,} 个物理对象、"
           f"{results['acquired_total_bytes']:,} 字节。此数含归档、展开文件及已保存的部分证据，按路径去重。", "",
           "获取清单列每个物理对象的路径、精确字节数和 SHA-256。目录相对项目根路径。"
           "授权阻塞、只读查询与传输错误分别记录。", "",
           "| 结果 | 资源及正式入口 | 证据文件 | 结果或阻塞 |",
           "| --- | --- | --- | --- |"]
    requests = ["# 待获取与申请草稿", "",
                "下列申请、注册、只查或权利不明资源均保留按项行动。草稿供负责人选择。"
                "本轮没有代表负责人提交资料、同意条款、发出信件或付费。", "",
                "> 我们在 Observable AI 开展非商业中文语言学资源研究。拟申请指定版本的原始语料、"
                "标注规范和随包声明，保存在受控本机并仅发布资源元数据与聚合统计。请分别说明原文、"
                "人工标注、代码、音频和面向下游独立公开项目的派生权限，以及合法共享或引用的条件。"
                "如需签署、收费或机构授权，请提供官方协议、费用与申请路径。", ""]
    for r, a in zip(records, receipts, strict=True):
        key, url = r["resource_id"], r["official_url"]
        title = r["title"].replace("|", "／").replace("[", "〔").replace("]", "〕")
        anchor = f"[{title}]({url})"
        catalog.append(f"| {key} | {anchor} | {r['resource_type']} | {r['access_status']} | {a['result']} |")
        bullet = re.sub(r"\s+", " ", str(a.get("error") or "")).replace("|", "／").strip()
        log.append(f"| {a['result']} | {key} · {anchor} | {len(a['files']):,} | {bullet} |")
        if a["result"] in {"BLOCKED", "PARTIAL", "NOT_ATTEMPTED"}:
            rights = r["rights"]
            routes = list(dict.fromkeys(s for s in (a.get("command_or_route"), rights.get("access_agreement")) if s))
            requests += [f"## {key}", "", f"{title} · {r['access_status']} · {a['result']}。 [官方入口]({url})", ""]
            requests += [f"- 获取路线或条款 {route}" for route in routes]
            requests += [f"- 当前证据 {bullet}"] if bullet else []
            requests += [f"- 审核备注 {note}" for note in r.get("notes", [])]
            requests += [""]
    write_markdown(HERE / "RESOURCE_CATALOG.md", catalog)
    write_markdown(HERE / "ACQUISITION_LOG.md", log)
    write_markdown(HERE / "ACCESS_REQUEST_DRAFTS.md", requests)
    overlap_report(overlap)


def overlap_report(overlap):
    result = ["# 重叠、切分与新增覆盖", "",
              "以原文本的 NFC 为精确匹配。保守折叠只去除空白和标点。"
              "两种口径均保留简繁、方言及同形多义差异。原生 parallel_id 单独测。"
              "原数据和逐条投影在私有目录，公开证据仅保留聚合计数和投影 SHA-256。", "",
              "| 资源 | 投影行 | 不同文本 | SC01 精确/折叠 | SF01 UD 精确/折叠 | 源内训练与保留组重叠键 |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for key, row in overlap["records"].items():
        if not row["eligible_text_rows"]:
            continue
        pools = row["baseline_intersections"]
        sc, sf = pools["SC01-98457"], pools["SF01-UD-PROJECTION"]
        result.append(f"| {key} | {row['projection_rows']:,} | {row['unique_exact_texts']:,} | "
                      f"{sc['exact']:,}/{sc['folded']:,} | {sf['exact']:,}/{sf['folded']:,} | "
                      f"{row['internal_cross_split_folded_keys']:,} |")
    result += ["", "| 资源 | 候选词形 | 命中 COW | 命中 HowNet | 同时命中 |",
               "| --- | ---: | ---: | ---: | ---: |"]
    for key, row in overlap["records"].items():
        if row["unique_wordforms_compared"]:
            result.append(f"| {key} | {row['unique_wordforms_compared']:,} | {row['cow_surface_intersection']:,} | "
                          f"{row['hownet_surface_intersection']:,} | {row['both_dictionary_surface_intersection']:,} |")
    segmentation = overlap.get("docfee_sentence_comparison")
    if segmentation:
        result += ["", "DocFEE 全文比较另做句段敏感性检查。按中文句号、问叹号和换行切出 "
                   f"{segmentation['segment_rows']:,} 个非空段，含 {segmentation['distinct_nfc_segments']:,}"
                   " 个不同精确字符串。其 SC01 精确/折叠匹配为 "
                   f"{segmentation['baseline_intersections']['SC01-98457']['exact']}/"
                   f"{segmentation['baseline_intersections']['SC01-98457']['folded']}。"
                   "原有事件与文档分组继续使用发布者原生粒度。"]
    result += ["", "## 可用分组证据", ""]
    for key, row in overlap["records"].items():
        if row["projection_document_or_group_ids"] or row["native_parallel_ids"]:
            result.append(f"- {key} 的投影保有 {row['projection_document_or_group_ids']:,} 个投影文档/组 ID（可能使用本地替代键）、"
                          f"{row['native_parallel_ids']:,} 个原生 parallel_id。")
    result += ["",
        "- SC01 按既有 98,457 个句 ID 比较，SF01 的 9,752 条投影与 SC01 存在共同源。两列不能相加。"
        "无 split 的材料可辅助比对文本，不能据此宣称没有训练或测试泄漏。",
        "- 繁体 GSD 的 4,997 个平行 ID 与本地 GSDSimp 全部匹配，只有 10 个精确表面字符串匹配。"
        "简繁两版联合划分时应以平行 ID 分组。香港 UD 也应保留各自原生平行关系。",
        "- MiCLS 对 SC01/SF01 的已声明训练文本各观察到 1 个官方保留组折叠键匹配。"
        "两组基线可能参照同一源文本。MiCLS 的目标词标记、全角占位符和不同分词都会影响字符串匹配。"
        "MiCLS 源内训练与评测折叠键数与完全相同的目标词和上下文跨 split 计数属于不同单位。",
        "- COW 有 76,362 个不同词形，HowNet 有 135,008 个不同中文词形，表面交集 24,752。"
        "专名、义原、多义词和 WSD 标签身份需要原生词义 ID 与语境证据。当前没有跨源义项对齐。",
        "- GCDT 新增篇章连接与核性。AS-SRL 新增语音转写角色。HKCanCor 新增粤语对话。"
        "Kyoto 与通假字补充历史语法和假借关系。与本地 201 项 Grammar 和 73 项 Def 的比较只做覆盖说明，"
        "本轮未运行学生。有限的字面重叠不足以确认文档、语音说话人或底本独立。",
        "- 未获得全文、协议禁止处理、无一致文档锚点或无法还原官方划分的资料，"
        "只记录公开文献能够证明的来源谱系。CTB、CPB、CAMR 可能共享部分底本，"
        "以及 AS-SRL 从 AISHELL-1 转写获得的来源记录。DocFEE 有 4,696 个原生文档 ID，剩余 14,348 行用本地 split/行号键。", "",
        "逐资源计数与两两精确/折叠交集见 [OVERLAP_RESULTS.json](evidence/OVERLAP_RESULTS.json)。"]
    write_markdown(HERE / "OVERLAP_AND_GAP_REPORT.md", result)


def main(root, validation_deps, verify_only):
    mine, acquired = by_id("records"), by_id("receipts")
    if mine.keys() != acquired.keys():
        raise ValueError("resource IDs in catalog and receipts differ")
    manual = read(HERE / "metadata" / "annotation_file_manifest.json")
    records = [mine[key] for key in sorted(mine)]
    receipts = [acquired[r["resource_id"]] for r in records]
    for r, a in zip(records, receipts, strict=True):
        key = r["resource_id"]
        a["files"] = actual_files(key, a["files"], manual)
        if r.get("files") or a["files"]:
            r["files"] = actual_files(key, r.get("files") or a["files"], manual)
    validate(records, receipts, validation_deps)
    paths = receipts_by_path(receipts)
    if root:
        check_files(paths, root)
    additions = receipts_by_path(a for a in receipts if a["result"] in PAYLOAD_RESULTS)
    overlap = read(HERE / "evidence" / "OVERLAP_RESULTS.json")
    counts = Counter(a["result"] for a in receipts)
    summary = {"resources": len(records), "downloads": counts["DOWNLOADED"], "partial": counts["PARTIAL"],
               "local_reused": counts["LOCAL_REUSED"], "receipt_status_counts": dict(counts),
               "access_status_counts": dict(Counter(r["access_status"] for r in records)),
               "acquired_unique_files": len(additions), "acquired_total_bytes": sum(f["bytes"] for f in additions.values()),
               "receipt_unique_file_count": len(paths), "projection_resources": len(overlap["records"])}
    expected = {"summary": summary, "receipts": receipts}
    if verify_only:
        if read(HERE / "DOWNLOAD_MANIFEST.json") != expected or read(HERE / "metadata/resource_records.json") != records:
            raise ValueError("published manifest differs from source receipts")
        for name in ("RESOURCE_QUALITY_MATRIX.csv", "LICENSE_AND_ACCESS_MATRIX.csv"):
            with (HERE / name).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.reader(stream, strict=True))
            if [row[0] for row in rows[1:]] != sorted(mine) or any(len(row) != len(rows[0]) for row in rows):
                raise ValueError(f"published CSV differs from resource catalog: {name}")
    else:
        write_json(HERE / "metadata/resource_records.json", records)
        write_json(HERE / "DOWNLOAD_MANIFEST.json", expected)
        quality = []
        licenses = []
        for r, a in zip(records, receipts, strict=True):
            k = r["resource_id"]
            q = overlap["records"].get(k, {})
            quality.append((k, r["title"], r["official_url"], r["resource_type"], r.get("version"),
                            " · ".join(r["language_profiles"]), " · ".join(r["annotation_focus"]),
                            r["reported_scope"], r.get("actual_local_scope"), r.get("annotation_quality"),
                            len(a["files"]), sum(x["bytes"] for x in a["files"]) if a["files"] else None,
                            q.get("baseline_intersections"), q.get("internal_cross_split_folded_keys"), r.get("notes")))
            l = r["rights"]
            licenses.append((k, r["title"], r["official_url"], r["access_status"], r["rights_status"],
                             l["code_license"], l["data_license"], l["annotation_license"],
                             l["redistribution_raw"], l["redistribution_derived"], l.get("access_agreement"),
                             a["result"], a.get("command_or_route"), a.get("error"), a.get("rights_note")))
        write_table(HERE / "RESOURCE_QUALITY_MATRIX.csv",
                    ["resource_id", "title", "official_url", "resource_type", "version", "language_profile",
                     "annotation_focus", "reported_scope", "actual_local_scope", "annotation_quality",
                     "receipt_files", "receipt_bytes", "baseline_text_overlap", "internal_cross_split_keys", "notes"], quality)
        write_table(HERE / "LICENSE_AND_ACCESS_MATRIX.csv",
                    ["resource_id", "title", "official_url", "access_status", "rights_status", "code_license",
                     "raw_data_license", "annotation_license", "raw_redistribution", "derived_redistribution",
                     "access_agreement", "acquisition_result", "official_route", "error_or_blocker", "rights_note"], licenses)
        documents(records, receipts, summary, overlap)
    print(json.dumps(summary | {"hashes_recomputed": len(paths) if root else None, "schema_verified": True}))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, help="Recompute each physical receipt SHA-256 under this project")
    cli.add_argument("--validation-deps", type=Path, help="Optional path to the local jsonschema_rs install")
    cli.add_argument("--verify-only", action="store_true")
    args = cli.parse_args()
    main(args.root.resolve() if args.root else None, args.validation_deps, args.verify_only)
