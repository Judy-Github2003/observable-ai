"""Codex, 2026-12-02. Describe locked holdout failure modes without exposing items."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from score_frozen import digest, graph, rows


def top_label(value, normalize_operator):
    if not isinstance(value, dict):
        return (None, None)
    if "operator" in value:
        return ("operator", normalize_operator(value["operator"]))
    return ("predicate", value.get("predicate"))


def outcome(expected, actual, counts, old_score):
    if expected.get("answer", {}).get("mode") == "last_location":
        status = (actual.get("state") or {}).get("answer_status", "NO_MEMORY_STATUS")
        queries = counts["answerable_query_phase"]
        queries[status] += 1
        candidate = graph(actual.get("top1")) or {}
        queries["first_candidate_is_question"] += candidate.get("operator") == "question"
        queries["nonnull_answer"] += actual.get("answer") is not None
    reference = expected.get("graph")
    selected = graph(actual.get("graph"))
    if not (reference and expected.get("legacy_projection", True) and actual.get("accepted")
            and not old_score.full(reference, selected)):
        return
    false_accepts = counts["incorrect_fixed_acceptance_breakdown"]
    in_retained = any(old_score.full(reference, graph(candidate)) for candidate in actual.get("retained", ()))
    false_accepts["strict_gold_in_retained" if in_retained else "strict_gold_absent_from_retained"] += 1
    if top_label(reference, old_score.normalize_operator) != top_label(selected, old_score.normalize_operator):
        false_accepts["nonmatching_root_operator_or_predicate"] += 1
    else:
        false_accepts["nonmatching_order_child_or_role_projection"] += 1


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("custody", "legacy-benchmark", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--arm", action="append", required=True)
    args = cli.parse_args()
    sys.path.insert(0, str(args.legacy_benchmark.resolve(strict=True)))
    import score as old_score

    reference_file = args.custody / "references.jsonl"
    custody = json.loads((args.custody / "PUBLIC_CUSTODY.json").read_bytes())
    if digest(reference_file) != custody["hashes"]["references.jsonl"]:
        raise ValueError("reference SHA mismatch")
    reference = {item["id"]: item["reference"] for item in rows(reference_file)}
    arms = {}
    for argument in args.arm:
        arm, source = argument.split("=", 1)
        predictions = rows(Path(source))
        if len(predictions) != len(reference) or {row["id"] for row in predictions} != reference.keys():
            raise ValueError("prediction/reference alignment")
        counts = {"answerable_query_phase": Counter(), "incorrect_fixed_acceptance_breakdown": Counter()}
        for prediction in predictions:
            raw = reference[prediction["id"]]
            targets = raw.get("turns", [raw])
            if len(targets) != len(prediction["turns"]):
                raise ValueError("turn alignment")
            for expected, actual in zip(targets, prediction["turns"]):
                outcome(expected, actual, counts, old_score)
        arms[arm] = counts
    report = {"purpose": "aggregate diagnostic of the already recorded frozen answers (no new prediction run)",
              "arms": arms}
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
