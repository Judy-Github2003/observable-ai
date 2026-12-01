"""Build a local, version-pinned lexical projection from the verified Foundation IR.

Codex, 2026-12-01. The output remains in the private build directory.
"""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path


COW_FORMS = ("海豚", "哺乳动物", "银行", "桥", "梨", "铜", "雾", "游泳", "苹果", "书", "笔",
             "灯塔", "积木", "书店", "语法", "合作", "火车", "月球")
MISSING = "戴帽子的蜥蜴岛"
HERE = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def pull_cow(path, expected_sha):
    if digest(path) != expected_sha:
        raise ValueError("Foundation normalized COW hash differs from the pinned receipt")
    entries = {form: {} for form in COW_FORMS}
    for line in path.open(encoding="utf-8"):
        record = json.loads(line)
        if record["record_kind"] != "lexical_entry":
            continue
        lexical = record["knowledge"]
        matched = set((lexical["lemma"], *[form for form in lexical.get("forms", [])
                                          if isinstance(form, str)])) & entries.keys()
        if not matched:
            continue
        ref, = record["provenance"]["source_records"]
        if ref["source_file_sha256"] != "93e9357dda50a38ce626904c2229479afa177df74d9c504aebfeba06ff2f241e":
            raise ValueError("unrecognized COW archival bytes")
        evidence, = record["evidence"]
        for surface in matched:
            for sense in lexical["senses"]:
                entries[surface][sense] = {
                    "sense_id": sense, "source_id": "COW-1.1", "version": "1.1",
                    "evidence_ids": [evidence["evidence_id"]],
                    "source_record_id": evidence["record_id"], "source_sha256": ref["source_file_sha256"],
                    "native_pos": lexical["pos"],
                }
    if not all(entries.values()):
        raise ValueError("one or more predeclared source controls have no active records")
    return {key: [rows[sense] for sense in sorted(rows)] for key, rows in sorted(entries.items())}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cow", type=Path, required=True)
    parser.add_argument("--lexicon", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    pin = json.loads((HERE / "evidence" / "BASELINE_INTEGRITY.json").read_bytes())["cow_normalized_sha256"]
    entries = pull_cow(args.cow, pin)
    write(args.lexicon, entries)
    write(args.receipt, {"source_id": "COW-1.1", "version": "1.1", "record_kind": "lexical_entry",
                         "source_artifact_sha256": pin, "active_forms": len(entries),
                         "active_source_senses": sum(map(len, entries.values())),
                         "status": "PRIVATE_RESEARCH_PROJECTION",
                         "missing_control": MISSING, "lexicon_sha256": digest(args.lexicon),
                         "world_facts_or_role_assignments": 0})


if __name__ == "__main__":
    main()

