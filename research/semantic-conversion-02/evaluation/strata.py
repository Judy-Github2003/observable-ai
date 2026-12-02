"""Codex, 2026-12-02: report sealed native spans by corpus and controlled diagnostics by family."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from paired import GRAPH_MODES, load_unique, scenario_analysis
from run_candidate import LEGACY, digest, records


def score_arm(answers, inputs, references, scorer):
    coverage = set()
    source_results = defaultdict(Counter)
    family_results = defaultdict(Counter)
    for result in records(answers):
        identity = result["id"]
        if identity in coverage:
            raise ValueError("duplicate answer ID")
        coverage.add(identity)
        ref = references[identity]
        ref_state = ref["reference"]
        mode = ref_state["mode"]
        if mode == "ud":
            source = source_results[ref["source"]]
            source["units"] += 1
            target = scorer.ud_spans(inputs[identity]["turns"][0], ref_state["tokens"])
            if target:
                observed = scorer.parse_symbols(result["turns"][0]["trace"])
                scorer.facets(source, target, observed, "candidate_boundary")
        elif mode in GRAPH_MODES:
            scenario_analysis(scorer, ref_state, result["turns"][0], family_results[ref["cluster"]])
    if coverage != inputs.keys():
        raise ValueError("answer coverage mismatch")
    rates = {}
    for source, counts in sorted(source_results.items()):
        true = counts["candidate_boundary_correct"]
        found = counts["candidate_boundary_predicted"]
        total = counts["candidate_boundary_gold"]
        rates[source] = dict(counts) | {
            "precision": true / found if found else None,
            "recall": true / total if total else None,
            "f1": 2 * true / (found + total) if found + total else None,
        }
    return {"native_sources": rates, "projected_synthetic_families": family_results,
            "answers_sha256": digest(answers)}


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("input", "reference", "baseline", "candidate", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--legacy-module", type=Path, default=LEGACY)
    args = parser.parse_args()
    sys.path.insert(0, str(args.legacy_module / "benchmark"))
    import score as scorer
    input_rows = load_unique(args.input)
    reference_rows = load_unique(args.reference)
    if input_rows.keys() != reference_rows.keys():
        raise ValueError("reference coverage mismatch")
    report = {"scope": "separately named corpus spans and controlled projection families; no raw/text outputs",
              "input_sha256": digest(args.input), "reference_sha256": digest(args.reference),
              "baseline": score_arm(args.baseline, input_rows, reference_rows, scorer),
              "candidate": score_arm(args.candidate, input_rows, reference_rows, scorer)}
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({arm: report[arm]["native_sources"] for arm in ("baseline", "candidate")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
