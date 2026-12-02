"""Codex, 2026-12-02: separate legacy naming sensitivity and exact historical comparisons."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from paired import load_unique
from run_candidate import LEGACY, digest, records


def compatibility_aliases(graph, old_family):
    if not isinstance(graph, dict):
        return graph
    result = dict(graph)
    op = graph.get("operator")
    if op == "temporal_order":
        result["operator"] = "before"
    if op == "sufficient_condition" and old_family == "conditional-sufficiency":
        result["operator"] = "conditional"
    if isinstance(graph.get("args"), list):
        result["args"] = [compatibility_aliases(child, old_family) for child in graph["args"]]
    return result


def naming_ablation(inputs, reference, answers):
    sys.path.insert(0, str(LEGACY / "benchmark"))
    from score import full
    targets = load_unique(reference)
    questions = load_unique(inputs)
    if targets.keys() != questions.keys():
        raise ValueError("misaligned legacy inputs")
    counts, recovered, residual_roots = Counter(), Counter(), Counter()
    seen = set()
    for item in records(answers):
        if item["id"] in seen:
            raise ValueError("duplicate answer")
        seen.add(item["id"])
        label = targets[item["id"]]
        gold = label["reference"]["graph"]
        response, = item["turns"]
        if response["status"] != "RESOLVED":
            continue
        graph = response["graph"] or {}
        counts["resolved"] += 1
        strict = full(gold, graph)
        compatible = full(gold, compatibility_aliases(graph, label["cluster"]))
        counts["strict_exact"] += strict
        counts["strict_wrong_resolved"] += not strict
        counts["compatibility_exact"] += compatible
        counts["compatibility_wrong_resolved"] += not compatible
        if compatible and not strict:
            recovered[label["cluster"]] += 1
        if not compatible:
            residual_roots[str((gold.get("operator"), graph.get("operator")))] += 1
    if seen != questions.keys():
        raise ValueError("incomplete legacy answer coverage")
    return {"scope": "historical 600, locked answers; separate naming sensitivity only",
            "units": len(seen), "metrics": dict(counts), "recovered_by_family": dict(recovered),
            "residual_label_pairs": dict(residual_roots),
            "permitted_aliases": {"temporal_order": "before",
                                  "sufficient_condition": "conditional only in legacy conditional-sufficiency"},
            "sha256": {"input": digest(inputs), "reference": digest(reference), "answers": digest(answers)}}


def history(prior, current):
    old, new = (json.loads(path.read_bytes()) for path in (prior, current))
    if (old["historic_input_sha256"] != new["historic_input_sha256"] or
            old["old_archive_sha256"] != new["old_archive_sha256"]):
        raise ValueError("historical snapshots use different inputs")
    base, candidate = old["authentic_66"]["V2"], new["authentic_66"]["V2"]
    was, now = map(set, (base["correct_ids"], candidate["correct_ids"]))
    compact = lambda row: {k: v for k, v in row.items() if k != "correct_ids"}
    return {"scope": "historical 179-case/269-turn compatible replay; exact projection for the same 66",
            "questions": new["documents"], "turns": new["turns"],
            "authentic_66": {"SCV2_B": compact(base), "SCVC02_R03_B": compact(candidate),
                             "paired_wins": len(now - was), "paired_losses": len(was - now)},
            "historical_profile_statuses": {"SCV2_B": old["documents_by_arm"]["V2"],
                                            "SCVC02_R03_B": new["documents_by_arm"]["V2"]},
            "input_sha256": new["historic_input_sha256"], "prior_metrics_sha256": digest(prior),
            "candidate_legacy_scorer_metrics_sha256": digest(current),
            "known_limits": "legacy labels and field projection; no new main or sealed cases"}


def main():
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    alias = sub.add_parser("aliases")
    for key in ("input", "reference", "answers"):
        alias.add_argument("--" + key, type=Path, required=True)
    comp = sub.add_parser("historical")
    for key in ("prior", "current"):
        comp.add_argument("--" + key, type=Path, required=True)
    for command in (alias, comp):
        command.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    result = (history(options.prior, options.current) if options.mode == "historical"
              else naming_ablation(options.input, options.reference, options.answers))
    with options.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
