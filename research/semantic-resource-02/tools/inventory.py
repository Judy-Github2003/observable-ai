"""Audit real local data and freeze the audit inputs. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def fileinfo(path, root, expected=None, *, lines=False):
    name = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
    row = {"path": name, "expected_sha256": expected}
    if not path.is_file():
        return {**row, "status": "MISSING"}
    if lines:
        h = sha256()
        count, last = 0, b""
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(4 << 20), b""):
                h.update(block)
                count += block.count(b"\n")
                last = block[-1:]
        current = h.hexdigest()
        row["actual_lines"] = count + bool(last and last != b"\n")
    else:
        with path.open("rb") as stream:
            current = file_digest(stream, "sha256").hexdigest()
    return {**row, "sha256": current, "bytes": path.stat().st_size,
            "status": "SHA_MATCH" if expected == current else "SHA_MISMATCH" if expected else "MEASURED"}


def sources(raw, manifest, root):
    buckets = []
    checked = {}
    for source in manifest:
        files = []
        for pin in source.get("files", []):
            path = raw / pin["path"]
            if path not in checked:
                checked[path] = fileinfo(path, root, pin.get("sha256"))
            row = checked[path]
            if row.get("bytes") != pin.get("bytes") and "bytes" in pin and row["status"] != "MISSING":
                row = {**row, "size_status": "MISMATCH", "expected_bytes": pin["bytes"]}
            files.append(row)
        buckets.append({"source_id": source["source_id"], "version": source["version"], "files": files,
                        "historical_metadata_access_status": source.get("access_status", source.get("retrieval_status"))})
    return buckets, checked


def sql_counts(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as connection:
        table_names = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        quote = lambda name: '"' + name.replace('"', '""') + '"'
        return {table: connection.execute(f"SELECT count(*) FROM {quote(table)}").fetchone()[0]
                for table in table_names}


def local_sqlite(root):
    folder = root / "build/arls-r03/materials/lex_full"
    output = {}
    for db in sorted(folder.glob("*.sqlite")):
        row = fileinfo(db, root)
        card = db.with_suffix(".json")
        if card.is_file():
            meta = read(card)
            raw = Path(meta["path"])
            raw = raw if raw.is_absolute() else root / raw
            # The sidecar pin identifies the upstream input, independently of SQLite bytes.
            row["declared_upstream_input"] = fileinfo(raw, root, meta.get("sha256"))
            row["build_sidecar"] = fileinfo(card, root)
        row["row_counts"] = sql_counts(db)
        output[db.stem] = row
    local_books = {}
    for book, filename in (("gushici-zidian", "dictionary.sqlite"), ("gushici-cidian", "dictionary.sqlite"),
                           ("gushici-chengyu", "idioms.sqlite")):
        path = Path("C:/字典") / book / filename
        row = fileinfo(path, root)
        if row["status"] != "MISSING":
            row["table_row_counts"] = sql_counts(path)
            row["rights_state"] = "Oral project record only. Read-only table counts; no text copied or compared."
        local_books[book] = row
    return output, local_books


def corpus_counts(path):
    ids = set()
    profiles, sources = Counter(), Counter()
    for line in path.open(encoding="utf-8"):
        row = json.loads(line)
        identity = row["sentence_id"]
        if identity in ids:
            raise ValueError("prior authentic corpus contains duplicated native IDs")
        ids.add(identity)
        profiles[row["language_profile"]] += 1
        sources[row["source_refs"][0]["source_id"]] += 1
    return {"unique_sentence_ids": len(ids), "profiles": profiles, "sources": sources}


def audit(root):
    research = root / "build/semantic-resource-02/worktree/research"
    found = root / "build/nlp-foundation-01"
    sf = root / "build/semantic-foundation-01"
    sc = root / "build/semantic-content-01"
    imported, raw_files = sources(found / "raw", read(research / "nlp-foundation-01/resource_manifest.json"), root)
    ud_baseline = [row for row in read(research / "semantic-foundation-01/resource_registry.json")["sources"]
                   if row["source_id"] in {"UD-GSDSIMP", "UD-CHINESE-BEGINNER", "UD-CHINESE-HK", "UD-YUE-HK", "UD-CHINESE-CFL"}]
    ud, ud_files = sources(sf / "private/raw", ud_baseline, root)
    normalized = {}
    norm = found / "normalized"
    for source in read(norm / "conversion_manifest.json")["sources"]:
        if pin := source.get("output"):
            row = fileinfo(norm / pin["path"], root, pin["sha256"], lines=True)
            row.update(expected_bytes=pin["bytes"], expected_records=source["records"],
                       version=source["version"], official_kind_receipt=source["kinds"])
            normalized[source["source_id"]] = row
    sf_manifest = read(research / "semantic-foundation-01/treebank_manifest.json")
    tree = sf / "private/treebank/sentences.jsonl"
    tree_pin = next(row for row in sf_manifest["private_files"] if row["path"] == tree.name)
    sc_manifest = read(research / "semantic-content-01/evidence/AUTHENTIC_CORPUS.json")
    corpus = sc / "private/corpus-r2/authentic_sentences.jsonl"
    lexical_release = sc / "private/lex-batch-0003"
    check_lex = read(lexical_release / "manifest.json")
    release = read(research / "semantic-content-01/evidence/STUDENT_RELEASE.json")

    path_assets = {
        "sf01_treebank": fileinfo(tree, root, tree_pin["sha256"], lines=True),
        "sc01_authentic_corpus": fileinfo(corpus, root, sc_manifest["corpus_sha256"], lines=True),
        "sc01_cow_wn_lmf_index": fileinfo(lexical_release / "lexicon.sqlite", root, check_lex["database_sha256"]),
        "sc01_lexical_manifest": fileinfo(lexical_release / "manifest.json", root),
    }
    if path_assets["sc01_authentic_corpus"]["status"] == "SHA_MATCH":
        path_assets["sc01_authentic_corpus"]["units"] = corpus_counts(corpus)
    reports = research / "semantic-content-01"
    for filename in ("grammar_manifest.json", "def_manifest.json", "teaching_data_manifest.json",
                     "predicate_manifest.json", "lexical_class_manifest.json", "relation_manifest.json"):
        path_assets[filename] = fileinfo(reports / filename, root)
    for filename in ("annotations.jsonl", "contrast_pairs.jsonl", "dialogues.jsonl"):
        pin = read(reports / "evidence/TEACHING_PRODUCTION.json")["output_files_sha256"][filename]
        path_assets["sc01_" + filename] = fileinfo(sc / "private/teaching-r2" / filename, root, pin, lines=True)
    source_tatoeba = root / "datasets/staging/DATA-01/bilingual/tatoeba/cmn_sentences.tsv.bz2"
    path_assets["tatoeba_local_upstream"] = fileinfo(source_tatoeba, root, sc_manifest["tatoeba_source_sha256"])
    indexes, local_books = local_sqlite(root)
    return {"audit_root": "C:/自研逻辑模型", "foundation_raw": imported, "ud_r219_original": ud,
            "physical_foundation_raw_files": len(raw_files), "physical_ud_r219_files": len(ud_files),
            "foundation_raw_status_counts": Counter(row["status"] for row in raw_files.values()),
            "ud_r219_status_counts": Counter(row["status"] for row in ud_files.values()),
            "foundation_normalized": normalized, "historical_experiment_assets": path_assets,
            "existing_sqlite_indexes": indexes, "private_dictionaries": local_books,
            "read_only_student_summary": {"release_id": release["release_id"], "grammar_compiled": release["active_grammar"],
                "defs_reusable": read(reports / "def_manifest.json")["counts"]["distinct_reusable_operations"],
                "predicate_classes": release["active_predicate_classes"],
                "source_sense_classes": check_lex["statistics"]["active_source_sense_classes"]}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = audit(args.root.resolve())
    write(args.output, inventory)
    print(json.dumps({key: inventory[key] for key in (
        "physical_foundation_raw_files", "foundation_raw_status_counts",
        "physical_ud_r219_files", "ud_r219_status_counts", "read_only_student_summary")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
