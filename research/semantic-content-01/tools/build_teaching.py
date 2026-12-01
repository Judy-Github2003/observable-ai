"""Build private teaching, contrast and dialogue cohorts. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from inventory import digest, write

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sco import teaching


def rows(path, records):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")


def build(destination):
    destination.mkdir(parents=True, exist_ok=True)
    annotations, pairs, dialogues = {}, {}, {}
    def save(annotation, context=()):
        tagged = dict(annotation)
        if context:
            tagged["context_prefix_sha256"] = teaching.surface_hash(tuple(context))
            tagged["annotation_id"] = "OA:SC01:ANNOTATION:" + teaching.surface_hash(
                (tuple(context), annotation["text"]))[:24]
        identity = tagged["annotation_id"]
        existing = annotations.get(identity)
        if existing is not None and existing["semantic_ir"] != tagged["semantic_ir"]:
            raise ValueError(f"conflicting authored meaning: {identity}")
        annotations.setdefault(identity, tagged)
        return identity

    for pair in teaching.contrast_pairs():
        for annotation in pair.pop("_items"):
            save(annotation)
        pairs.setdefault(pair["pair_id"], pair)

    for annotation in teaching.nested_lessons():
        save(annotation)
    dev_texts = {x["text"] for x in annotations.values()}
    held_dialogues = []
    # A positive dialogue evaluation samples distinct mode/predicate pairs.
    # Identical neutral setup turns may occur in different conversations but
    # are not counted as distinct standalone annotations.
    for doc in teaching.dialogues():
        if doc["dialogue_id"] in dialogues:
            continue
        prefix, refs = [], []
        for turn in doc["turns"]:
            refs.append(save(turn, prefix if turn["intent"] != "establish" else ()))
            prefix.append(turn["text"])
        dialogues[doc["dialogue_id"]] = {**doc, "annotation_ids": refs}
        if doc["split"] == "PROJECT_TEST" and doc["turns"][-1]["text"] not in dev_texts:
            held_dialogues.append(doc)

    names = {"annotations.jsonl": annotations.values(), "contrast_pairs.jsonl": pairs.values(),
             "dialogues.jsonl": dialogues.values()}
    for name, records in names.items():
        rows(destination / name, records)
    write(destination / "authored_dialogue_probe.json", held_dialogues)
    statuses = Counter(row["split"] for row in annotations.values())
    return {"evidence_id": teaching.TEACHER, "batch_id": "BATCH-EXAMPLE-0002", "batch_dialogues": "BATCH-DIALOGUE-0001",
            "contract_source_sha256": digest(ROOT / "sco" / "teaching.py"),
            "transport": "local teaching generated from explicit Codex-authored contracts; 0 external teacher APIs",
            "output_files_sha256": {name: digest(destination / name) for name in (*names, "authored_dialogue_probe.json")},
            "teacher_curated_authored_annotation_records": len(annotations),
            "annotation_statuses": dict(statuses),
            "contrastive_pairs": len(pairs),
            "distinct_contrast_taxonomy": sorted({p["contrast"] for p in pairs.values()}),
            "unique_contrast_surfaces": len({p[key] for p in pairs.values() for key in ("left", "right")}),
            "synthetic_dialogues": len(dialogues), "authentic_dialogues": 0,
            "synthetic_dialogue_turns": sum(len(d["turns"]) for d in dialogues.values()),
            "dialogue_modes": dict(Counter(d["family"] for d in dialogues.values())),
            "dialogue_probe": len(held_dialogues), "independent_annotation": False,
            "teacher_annotations_on_authentic_text": 0,
            "student_batch_activation_scope": "Material for instruction and testing; ability release owns rule and Class IDs."}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    result = build(args.private)
    write(args.report, result)
    print(json.dumps({k:v for k,v in result.items() if "sha256" not in k}, ensure_ascii=False))


if __name__ == "__main__":
    main()

