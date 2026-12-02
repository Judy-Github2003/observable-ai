"""Codex, 2026-12-01. Audit named archives and write private overlap inputs."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import xml.etree.ElementTree as ET
from zipfile import ZipFile


GCDT_COMMIT = "6846a7e21a3a91f29e1376fe4a0f27c4810f2f51"
GCDT_SHA256 = "df0d64f36dccd8b119093b4710b0e8053d1f1dbeaba3056f131e3c2d9360c435"
DOCFEE_COMMIT = "ea50c0fb3aa07b1995b9c0b99c41b41c9401219d"
DOCFEE_BLOB = "e0befa3d5b5d80dc54241cc59ea59a9e0aa21f0b"


def file_record(path, root):
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"path": path.relative_to(root).as_posix(),
            "bytes": path.stat().st_size, "sha256": digest}


def extract_checked(archive, destination):
    members = archive.infolist()
    seen = set()
    if sum(member.file_size for member in members) > 512 * 1024 ** 2:
        raise ValueError("Unexpected uncompressed archive size")
    for member in members:
        name = member.filename
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
                or stat.S_ISLNK(member.external_attr >> 16)):
            raise ValueError(f"Unsafe archive member {name!r}")
        key = path.as_posix().casefold()
        if key in seen:
            raise ValueError(f"Duplicate Windows member name {name!r}")
        seen.add(key)
    if (bad := archive.testzip()) is not None:
        raise ValueError(f"Archive member failed CRC {bad!r}")
    archive.extractall(destination)
    return [destination / member.filename for member in members if not member.is_dir()]


def read_sentences(path):
    sentence = None
    token_forms = []
    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        if line.startswith("# text = "):
            sentence = line.removeprefix("# text = ")
        elif line.split("\t", 1)[0].isdigit():
            token_forms.append(line.split("\t", 2)[1])
        elif not line and sentence is not None:
            yield sentence, token_forms
            sentence = None
            token_forms = []


def inspect_gcdt(root, overlap):
    source_dir = root / "private/downloads/GCDT"
    path = source_dir / f"GCDT-{GCDT_COMMIT[:12]}.zip"
    archive_record = file_record(path, root)
    if archive_record["sha256"] != GCDT_SHA256:
        raise ValueError("Unexpected GCDT archive version or bytes")
    extracted = source_dir / "extracted"
    with ZipFile(path) as archive:
        members = extract_checked(archive, extracted)

    data = extracted / f"GCDT-{GCDT_COMMIT}" / "data"
    counts_by_split = {}
    genres = Counter()
    relations = Counter()
    distinct_sentences = set()
    xml_parse_failures = []
    with (overlap / "GCDT.jsonl").open("w", encoding="utf-8") as rows:
        for split in ("train", "dev", "test"):
            counts = Counter()
            views = [{item.stem: item for item in (data / view / split).glob(f"*.{view}")}
                     for view in ("xml", "rs3", "conllu")]
            xml_docs, rst_docs, conllu_docs = views
            if xml_docs.keys() != rst_docs.keys() or xml_docs.keys() != conllu_docs.keys():
                raise ValueError(f"Mismatched gold view document IDs for {split}")
            counts["documents"] = len(xml_docs)
            for document_id, path in sorted(xml_docs.items()):
                try:
                    metadata = ET.parse(path).getroot().attrib
                except ET.ParseError as error:
                    # The upstream file stays unchanged. Recover only the two identifiers
                    # needed for aggregate counts and retain the strict parse failure.
                    xml_parse_failures.append({"document_id": document_id,
                                               "line": error.position[0],
                                               "column": error.position[1]})
                    head = path.read_text(encoding="utf-8").splitlines()[0]
                    metadata = dict(re.findall(r'\b(id|genre)="([\w-]+)"', head))
                genre = metadata["genre"]
                if metadata["id"] != document_id:
                    raise ValueError(f"Mismatched XML document ID for {document_id}")
                genres[genre] += 1
                discourse = ET.parse(rst_docs[document_id]).getroot()
                counts["edus"] += len(discourse.findall(".//segment"))
                relations.update(node.attrib["relname"] for node in
                                 discourse.findall(".//segment") + discourse.findall(".//group")
                                 if "relname" in node.attrib)
                for sentence, token_forms in read_sentences(conllu_docs[document_id]):
                    counts["sentences"] += 1
                    counts["syntactic_tokens"] += len(token_forms)
                    distinct_sentences.add(sentence)
                    row = {"text": sentence, "split": split,
                           "document_id": document_id, "label": genre,
                           "token_forms": token_forms}
                    rows.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts_by_split[split] = dict(counts)
    double_annotated = list((data / "rs3" / "double").glob("*.rs3"))
    double_ids = {path.stem for path in double_annotated}
    test_ids = {path.stem for path in (data / "rs3" / "test").glob("*.rs3")}
    if double_ids != test_ids:
        raise ValueError("Second-pass discourse trees differ from test document set")
    totals = Counter()
    for counts in counts_by_split.values():
        totals.update(counts)
    member_files = [file_record(path, root) for path in sorted(members)]
    return {
        "scope": {
            "regular_archive_members": len(member_files),
            "uncompressed_bytes": sum(row["bytes"] for row in member_files),
            "canonical_totals": dict(totals),
            "exact_distinct_conllu_sentences": len(distinct_sentences),
            "counts_by_split": counts_by_split,
            "documents_by_genre": dict(sorted(genres.items())),
            "rs3_relations_by_native_label": dict(sorted(relations.items())),
            "second_annotation_documents": len(double_annotated),
            "strict_xml_parse_failures": xml_parse_failures,
        },
        "archive": archive_record,
        "members": member_files,
    }


def inspect_docfee(root, overlap):
    source_dir = root / "private/downloads/DOCFEE"
    path = source_dir / f"codeload-{DOCFEE_COMMIT[:12]}.zip"
    figshare_path = source_dir / "figshare-v3-metadata.json"
    declaration = json.loads(figshare_path.read_text(encoding="utf-8-sig"))
    if declaration.get("version") != 3 or "CC BY 4.0" not in declaration["license"]["name"]:
        raise ValueError("Unexpected DocFEE publisher version or license")
    declared = {row["name"]: row for row in declaration["files"]}
    extracted = source_dir / "extracted"
    with ZipFile(path) as archive:
        outer_members = extract_checked(archive, extracted)

    nested = extracted / f"DocFEE-{DOCFEE_COMMIT}" / "data/DFREE_dataset.zip"
    with nested.open("rb") as source:
        digest = hashlib.sha1(f"blob {nested.stat().st_size}\0".encode("ascii"))
        if hashlib.file_digest(source, lambda: digest).hexdigest() != DOCFEE_BLOB:
            raise ValueError("Unexpected DocFEE Git blob")
    with ZipFile(nested) as dataset:
        corpus_files = extract_checked(dataset, source_dir / "corpus")
    if {item.name for item in corpus_files} != {"train.jsonl", "test.jsonl"}:
        raise ValueError("Unexpected DocFEE corpus file set")

    counts_by_split = {}
    md5_matches = []
    document_ids = set()
    roles_by_type = {}
    with (overlap / "DOCFEE.jsonl").open("w", encoding="utf-8") as output:
        for item in sorted(corpus_files):
            expected = declared[item.name]
            with item.open("rb") as source:
                md5 = hashlib.file_digest(source, "md5").hexdigest()
            if item.stat().st_size != expected["size"] or md5 != expected["supplied_md5"]:
                raise ValueError(f"DocFEE {item.name} differs from Figshare v3")
            md5_matches.append({"file": item.name, "bytes": item.stat().st_size,
                                "figshare_file_id": expected["id"], "md5": md5})
            split = item.stem
            counts = Counter()
            event_types = Counter()
            with item.open("r", encoding="utf-8") as source:
                for line_number, line in enumerate(source, 1):
                    document = json.loads(line)
                    native_id = document.get("doc_id")
                    doc_id = native_id or f"jsonl:{split}:{line_number}"
                    content = document["content"]
                    counts["documents"] += 1
                    if native_id is None:
                        counts["missing_native_document_ids"] += 1
                    else:
                        counts["repeated_native_document_ids"] += int(native_id in document_ids)
                        document_ids.add(native_id)
                    counts["document_characters"] += len(content)
                    events = document["events"]
                    counts["events"] += len(events)
                    counts["eventless_documents"] += int(not events)
                    counts["multi_event_documents"] += int(len(events) > 1)
                    for event in events:
                        event_type = event["event_type"]
                        event_types[event_type] += 1
                        roles = set(event) - {"event_type", "event_id"}
                        counts["event_role_fields"] += len(roles)
                        roles_by_type.setdefault(event_type, set()).update(roles)
                    row = {"text": content, "split": split, "document_id": doc_id}
                    output.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts_by_split[split] = {**counts, "events_by_native_type": dict(sorted(event_types.items()))}

    locale_members = [file_record(item, root) for item in sorted(outer_members + corpus_files)]
    return {
        "scope": {
            "matched_figshare_archive_corpus_files": md5_matches,
            "unacquired_non_corpus_figshare_files": sorted(set(declared) - {"train.jsonl", "test.jsonl"}),
            "counts_by_split": counts_by_split,
            "unique_native_document_ids": len(document_ids),
            "roles_by_native_type": {key: sorted(items) for key, items in sorted(roles_by_type.items())},
            "unique_named_roles": len(set().union(*roles_by_type.values())),
            "regular_archive_members": len(outer_members),
            "regular_extracted_files_including_corpus": len(locale_members),
            "uncompressed_bytes_including_corpus": sum(item["bytes"] for item in locale_members),
            "overlap_unit": "native financial document, not a single sentence",
        },
        "archive": file_record(path, root),
        "members": locale_members,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Local SR02 build directory")
    parser.add_argument("manifest", type=Path, help="Destination for counts and file receipts")
    options = parser.parse_args()
    overlap = options.root / "private" / "overlap"
    overlap.mkdir(parents=True, exist_ok=True)
    audit = {"GCDT": inspect_gcdt(options.root, overlap)}
    if (options.root / "private/downloads/DOCFEE" / f"codeload-{DOCFEE_COMMIT[:12]}.zip").exists():
        audit["DOCFEE"] = inspect_docfee(options.root, overlap)
    options.manifest.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")


if __name__ == "__main__":
    main()
