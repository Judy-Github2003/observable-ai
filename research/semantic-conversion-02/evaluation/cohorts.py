"""Codex, 2026-12-02: select pinned development/previously reported challenge cohorts."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import json

from run_candidate import digest, records

SEED = b"SCVC02-fixed-diagnostic-v1"


def fixed_rank(item):
    return sha256(SEED + item["id"].encode()).hexdigest()


def write_jsonl(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def select(mode, input_path, reference_path, output_dir, answers=None):
    inputs = {row["id"]: row for row in records(input_path)}
    reference = list(records(reference_path))
    if inputs.keys() != {row["id"] for row in reference}:
        raise ValueError("misaligned original files")
    output_dir.mkdir(exist_ok=False, parents=True)
    if mode == "legacy-challenge":
        selected = [row for row in reference if row["group"] == "complex_logic"
                    and row["reference"]["mode"] == "composed_graph"]
        purpose = "Old challenge set, previously exposed reports; not the new sealed test."
        if len(selected) != 600 or any(row["split"] != "holdout" for row in selected):
            raise ValueError("old challenge mismatch")
    else:
        targets = {"composed_graph": 240, "full_event": 100, "event_roles": 100,
                   "reference_dialogue": 60, "wsd": 40, "ud": 30, "as_srl": 30}
        buckets = defaultdict(list)
        for row in reference:
            if row.get("split") != "dev":
                raise ValueError("diagnostic set must use development only")
            mode_name = row["reference"]["mode"]
            if mode_name in targets:
                buckets[mode_name].append(row)
        selected = [item for mode_name, n in targets.items()
                    for item in sorted(buckets[mode_name], key=fixed_rank)[:n]]
        purpose = "Frozen 600-unit stratified development diagnosis, not a new or sealed test."
        if len(selected) != sum(targets.values()):
            raise ValueError("insufficient items for fixed strata")
    chosen = {row["id"] for row in selected}
    questions, labels = [output_dir / (name + ".jsonl") for name in ("input", "reference")]
    write_jsonl(questions, (inputs[row["id"]] for row in selected))
    write_jsonl(labels, selected)
    summary = {"purpose": purpose, "units": len(chosen), "turns": sum(len(inputs[key]["turns"]) for key in chosen),
               "modes": dict(Counter(row["reference"]["mode"] for row in selected)),
               "parent_pins": {"input_sha256": digest(input_path), "reference_sha256": digest(reference_path)},
               "input_sha256": digest(questions), "reference_sha256": digest(labels)}
    if answers:
        base = output_dir / "baseline.jsonl"
        matched = [row for row in records(answers) if row["id"] in chosen]
        if len(matched) != len(chosen) or {row["id"] for row in matched} != chosen:
            raise ValueError("baseline answers do not cover the cohort exactly")
        write_jsonl(base, matched)
        summary["baseline_sha256"] = digest(base)
        summary["parent_pins"]["baseline_sha256"] = digest(answers)
    with (output_dir / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("dev-diagnostic", "legacy-challenge"), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--baseline-answers", type=Path)
    args = parser.parse_args()
    select(args.mode, args.input, args.reference, args.directory, args.baseline_answers)


if __name__ == "__main__":
    main()
