"""Reuse the frozen OA-Treebank and existing Tatoeba export. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import bz2
import json
from pathlib import Path
import re
import unicodedata

from inventory import TATOEBA_SHA, digest, write

TATOEBA_SOURCE = "TATOEBA-CMN-LOCAL"
TATOEBA_VERSION = "bzip2-sha256-" + TATOEBA_SHA[:12]
ORIGIN = "https://tatoeba.org/en/downloads"
TERMS = "https://tatoeba.org/en/terms_of_use"
RESEARCH = Path(__file__).resolve().parents[1]
TEST_CHAR = re.compile(r"[\u4e00-\u9fff]")


def stable_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def comparable_surface(text):
    # This key only flags repeat test wording. It is never used as a sense ID.
    return "".join(c for c in unicodedata.normalize("NFC", text)
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def authentic(tree, tatoeba, destination, gold, tree_pin):
    if digest(tree) != tree_pin or digest(tatoeba) != TATOEBA_SHA:
        raise ValueError("a local corpus differs from its frozen fingerprint")
    ids, exact_seen, folded_seen = set(), set(), set()
    counts, source_counts = Counter(), Counter()
    test_ids = {item["native_id"] for item in gold}
    answer_keys, sample = {}, {}
    with destination.open("x", encoding="utf-8", newline="\n") as output:
        def emit(row):
            text = row["raw_text"]
            if row["sentence_id"] in ids:
                raise ValueError("duplicate native sentence identity")
            ids.add(row["sentence_id"])
            normalized = comparable_surface(text)
            if not normalized or not TEST_CHAR.search(normalized):
                counts["empty_or_no_han"] += 1
                return False
            same = stable_hash(unicodedata.normalize("NFC", text))
            if same in exact_seen:
                counts["exact_normalized_duplicates"] += 1
                return False
            exact_seen.add(same)
            fold = stable_hash(normalized)
            if fold in folded_seen:
                counts["punctuation_only_duplicates"] += 1
                return False
            folded_seen.add(fold)
            output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")
            source_counts[row["source_refs"][0]["source_id"]] += 1
            return True

        with tree.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("split") == "NOT_ASSIGNED":
                    counts["documentation_examples_excluded"] += 1
                    continue
                emit(row)
        with bz2.open(tatoeba, "rt", encoding="utf-8", newline="") as stream:
            for line in stream:
                raw_id, language, text = line.rstrip("\r\n").split("\t", 2)
                if language != "cmn" or not raw_id.isdigit():
                    raise ValueError("unexpected Tatoeba language or ID")
                counts["tatoeba_input_rows"] += 1
                ident = f"{TATOEBA_SOURCE}/{TATOEBA_VERSION}/{raw_id}"
                row = {"sentence_id": ident, "document_id": ident, "document_basis": "SENTENCE_ONLY",
                       "split": "PROJECT_TEST" if raw_id in test_ids else "LOCAL_UNASSIGNED",
                       "language_profile": "cmn-contributed-mixed-script",
                       "raw_text": text, "raw_text_sha256": stable_hash(text),
                       "speaker": None, "author": None, "views": {"availability": "TEXT_ONLY"},
                       "source_refs": [{"source_id": TATOEBA_SOURCE, "source_release": TATOEBA_VERSION,
                           "source_record_id": raw_id, "source_file_sha256": TATOEBA_SHA,
                           "source_url": f"https://tatoeba.org/en/sentences/show/{raw_id}",
                           "document_basis": "NATIVE_SENTENCE_ID_ONLY", "rights": "CC BY 2.0 FR export",
                           "attribution_state": "see native sentence record; author metadata absent from local export",
                           "publication": "LOCAL_ONLY"}]}
                if not emit(row):
                    if raw_id in test_ids:
                        raise ValueError(f"gold sentence not eligible after deduplication: {raw_id}")
                    continue
                if raw_id in test_ids:
                    sample[raw_id] = row
        if {g["native_id"] for g in gold} != set(sample):
            raise ValueError("frozen authentic exam references missing local native sentences")
        distinct_eval = {comparable_surface(record["raw_text"]) for record in sample.values()}
        if len(distinct_eval) != len(sample):
            raise ValueError("duplicated authentic held-out sentence")
        for item in gold:
            src = sample[item["native_id"]]
            answer_keys[item["native_id"]] = {**item, "text": src["raw_text"], "text_sha256": src["raw_text_sha256"],
                                                "source_ref": src["source_refs"][0], "document_id": src["document_id"]}
    return {"policy": "exact NFC and punctuation/space variants dedup globally; no authority across scripts",
            "source_counts": dict(source_counts), "quality_controls": dict(counts),
            "unique_authentic_sentences": sum(source_counts.values()),
            "corpus_sha256": digest(destination), "tatoeba_source_sha256": TATOEBA_SHA,
            "scope": "LOCAL_PRIVATE corpus, no author field in the Tatoeba dump and no conversation boundaries",
            "tatoeba_rights_docs": [ORIGIN, TERMS]}, [answer_keys[item["native_id"]] for item in gold]


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("tree", "tatoeba", "gold", "out", "report"):
        p.add_argument("--" + name, required=True, type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pin = json.loads((RESEARCH / "evidence" / "INVENTORY.json").read_bytes())["assets"]["SF01-TREEBANK"]["sha256"]
    gold = json.loads(args.gold.read_bytes())
    totals, exam = authentic(args.tree, args.tatoeba, args.out / "authentic_sentences.jsonl", gold, pin)
    write(args.out / "authentic_exam.json", exam)
    write(args.report, {**totals, "gold_native_id_plan_sha256": digest(args.gold),
                        "authentic_exam_sha256": digest(args.out / "authentic_exam.json"),
                        "authentic_exam_items": len(exam)})
    print(json.dumps(totals, ensure_ascii=False))


if __name__ == "__main__":
    main()

