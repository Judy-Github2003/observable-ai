# Codex 2026-12-03. Validate blind corpus contracts without opening a candidate.
"""Verify the data freeze, prediction schema and corpus history disjointness."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path
import unicodedata


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding="utf8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def normalize(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text)
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def verify_pair(directory, split, record):
    input_path = directory / f"{split}.inputs.jsonl"
    reference_path = directory / f"{split}.reference.jsonl"
    if digest(input_path) != record["inputs_sha256"] or digest(reference_path) != record["reference_sha256"]:
        raise ValueError(f"{split} digest differs from freeze")
    inputs, refs = rows(input_path), rows(reference_path)
    inputs_by_id = {row["id"]: row for row in inputs}
    refs_by_id = {row["id"]: row for row in refs}
    if len(inputs_by_id) != len(inputs) or len(refs_by_id) != len(refs) or inputs_by_id.keys() != refs_by_id.keys():
        raise ValueError(f"{split} has duplicated or unpaired identifiers")
    unique = set()
    for row in inputs:
        if set(row) != {"id", "text", "tokens"}:
            raise ValueError(f"{row['id']} exposes reference-side columns")
        gold = refs_by_id[row["id"]]
        text = normalize(row["text"])
        if text in unique or len(gold["pos"]) != len(row["tokens"]):
            raise ValueError(f"{row['id']} normalized duplicate or unaligned annotation")
        unique.add(text)
        if "".join(row["tokens"]) != row["text"]:
            raise ValueError(f"{row['id']} has token reconstruction loss")
        expected = gold["expected"]
        if expected["status"] == "ACCEPT" and expected["syntax_status"] != "COMPLETE":
            raise ValueError(f"{row['id']} acceptance/complete conflict")
    if dict(Counter(gold["expected"]["status"] for gold in refs)) != record["counts_by_expected_status"]:
        raise ValueError(f"{split} label distribution differs from freeze")
    return unique, len(inputs)


def history(paths, current):
    overlaps = {}
    for path in paths:
        historical = {normalize(item["text"]) for item in rows(path) if isinstance(item.get("text"), str)}
        overlaps[path.name + ":" + path.parent.name] = {
            "n_historical": len(historical), "n_overlap": len(historical & current)}
    return overlaps


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--sealed", type=Path, required=True)
    parser.add_argument("--history", action="append", type=Path, default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.public / "PANEL_FREEZE.json").read_text(encoding="utf8"))
    dev, a = verify_pair(args.public, "development", manifest["development"])
    sealed, b = verify_pair(args.sealed, "sealed", manifest["sealed"])
    if dev & sealed:
        raise ValueError("development and sealed normalized text overlap")
    direct = args.public / "development.direct.jsonl"
    if digest(direct) != manifest["direct_probe_sha256"]:
        raise ValueError("direct probe digest differs from freeze")
    supplementary = args.sealed / "published.inputs.jsonl"
    published_overlap_count = (len({normalize(item["text"]) for item in rows(supplementary)} & sealed)
                               if supplementary.exists() else None)
    checks = {"freeze_version": manifest["freeze_version"], "development": a, "sealed": b,
              "sealed_vs_development": len(dev & sealed),
              "all_inputs_keys_exact": ["id", "text", "tokens"],
              "token_reconstruction_and_pos_length_checked": a + b,
              "sealed_vs_prior_stcn01_prompts": history(args.history, sealed),
              "sealed_vs_published_supplement": published_overlap_count,
              "reference_files_are_separate": True}
    args.out.write_text(json.dumps(checks, indent=2) + "\n", encoding="utf8")
    print(json.dumps(checks))


if __name__ == "__main__":
    main()
