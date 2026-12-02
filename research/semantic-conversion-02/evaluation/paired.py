"""Codex, 2026-12-02: paired analyses using the original projected graph scorer."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from math import comb
from pathlib import Path
from statistics import median
import sys

from run_candidate import LEGACY, digest, records

GRAPH_MODES = {"composed_graph", "full_event", "event_roles"}


def compare_exact(previous, current):
    if previous.keys() != current.keys():
        raise ValueError("paired arms do not have the same scored outcomes")
    n = len(previous)
    better = sum(previous[k] < current[k] for k in previous)
    worse = sum(previous[k] > current[k] for k in previous)
    changed = better + worse
    probability = (min(1.0, 2 * sum(comb(changed, i) for i in range(min(better, worse) + 1))
                       / (1 << changed)) if changed else 1.0)
    return {"units": n, "baseline_correct": sum(previous.values()), "candidate_correct": sum(current.values()),
            "wins": better, "losses": worse, "paired_delta": (better - worse) / n if n else None,
            "mcnemar_exact_two_sided": probability if n else None}


def scenario_analysis(scorer, gold, answer, out):
    graph = gold["graph"]
    out["reference_units"] += 1
    correct = answer.get("graph") is not None and scorer.full(graph, answer["graph"])
    selected = correct and answer["status"] == "RESOLVED"
    out["selected_projection"] += selected
    out["wrong_resolved_projection"] += answer["status"] == "RESOLVED" and not correct
    shown = [rec.get("graph") for rec in answer.get("candidates", [])]
    found_in_shown = any(scorer.full(graph, g) for g in shown[:12])
    out["recall_at_12"] += found_in_shown
    out["shown_any"] += any(scorer.full(graph, g) for g in shown)
    if "pre_beam" not in answer:
        out["not_instrumented"] += 1
        return
    out["instrumented"] += 1
    generated = any(scorer.full(graph, g) for g in answer["pre_beam"])
    retained = any(scorer.full(graph, g) for g in answer["post_beam"])
    pre_display = any(scorer.full(graph, g) for g in answer["pre_display"])
    out["generated_projection"] += generated
    out["retained_projection"] += retained
    out["pre_display_projection"] += pre_display
    if selected:
        return
    if pre_display:
        out["RANKED_WRONG_OR_UNRESOLVED"] += 1
    elif generated and not retained:
        out["PRUNED_ROOT"] += 1
    elif generated or retained:
        out["LOST_AFTER_ROOT"] += 1
    elif answer["trace"].get("budget_exhausted"):
        out["BUDGET_OR_MISSING_ROOT"] += 1
    else:
        out["NOT_GENERATED_AT_ROOT"] += 1


def summarize_arm(path, inputs, references, scorer, forms):
    by_group = defaultdict(Counter)
    stage_counts = defaultdict(Counter)
    candidate_stages = defaultdict(Counter)
    paired = defaultdict(dict)
    timing = defaultdict(list)
    used = defaultdict(list)
    seen = set()
    status = Counter()
    for answer in records(path):
        ident = answer["id"]
        if ident in seen or ident not in references:
            raise ValueError("invalid coverage or duplicate input")
        seen.add(ident)
        reference = references[ident]
        case = inputs[ident]
        turns = case["turns"]
        outcomes = answer["turns"]
        if len(turns) != len(outcomes):
            raise ValueError(f"turn count mismatch under case {ident}")
        gold = reference["reference"]
        mode = gold["mode"]
        group = f"{reference['group']}:{mode}"
        exact, stage = scorer.score_sample(by_group[group], reference, outcomes, turns, forms)
        by_group[group]["expression_runtime_error"] += sum("expression_error" in result for result in outcomes)
        stage_counts[group][stage] += 1
        if exact is not None:
            paired[group][ident] = exact
        if mode in GRAPH_MODES:
            scenario_analysis(scorer, gold, outcomes[0], candidate_stages[group])
        for text, result in zip(turns, outcomes):
            length = "1-24" if len(text) <= 24 else "25-80" if len(text) <= 80 else "81+"
            bucket = "dialogue:" + length if len(turns) > 1 else "single:" + length
            timing[bucket].append(result["elapsed_ms"])
            work = result["trace"].get("used")
            if isinstance(work, (int, float)):
                used[bucket].append(work)
            status[result["status"]] += 1
    latency = {bucket: {"turns": len(values), "p50_ms": median(values),
                        "p95_ms": scorer.percentile(values, 95), "p99_ms": scorer.percentile(values, 99),
                        "median_reported_search_operations": median(used[bucket]) if used[bucket] else None}
               for bucket, values in sorted(timing.items())}
    return {"answer_sha256": digest(path), "units": len(seen), "turn_statuses": dict(status),
            "groups": dict(by_group), "diagnoses": dict(stage_counts),
            "root_candidate_stages": dict(candidate_stages), "input_length_latency": latency}, paired, seen


def load_unique(path):
    data = {}
    for row in records(path):
        if row["id"] in data:
            raise ValueError(f"duplicate ID in {path.name}")
        data[row["id"]] = row
    return data


def compare(options):
    sys.path.insert(0, str(options.legacy_module))
    sys.path.insert(0, str(options.legacy_module / "benchmark"))
    import score as scorer
    from scv2.teacher import FRAMES_BY_KEY

    forms = {key: value.forms for key, value in FRAMES_BY_KEY.items()}
    inputs = load_unique(options.input)
    references = load_unique(options.reference)
    if inputs.keys() != references.keys():
        raise ValueError("unpaired reference set")
    baseline, paired_baseline, seen_baseline = summarize_arm(options.baseline, inputs, references, scorer, forms)
    candidate, paired_candidate, seen_candidate = summarize_arm(options.candidate, inputs, references, scorer, forms)
    if seen_baseline != seen_candidate or (not options.allow_partial and seen_candidate != inputs.keys()):
        raise ValueError("arms do not cover the same requested set exactly")
    if paired_baseline.keys() != paired_candidate.keys():
        raise ValueError("missing comparable groups")
    paired = {group: compare_exact(paired_baseline[group], paired_candidate[group]) for group in sorted(paired_baseline)}
    previous = {item: correct for mode in paired_baseline.values() for item, correct in mode.items()}
    current = {item: correct for mode in paired_candidate.values() for item, correct in mode.items()}
    return {"input_sha256": digest(options.input), "reference_sha256": digest(options.reference),
            "projection": "SCV2 scoring contract (partial projection, not full IR); native strata separate",
            "legacy_frame_forms": "fixed legacy projection for native AS-SRL comparability",
            "baseline": baseline, "candidate": candidate, "by_group": paired,
            "combined_graph_and_session_projection": compare_exact(previous, current),
            "source_provenance": dict(Counter(references[ident].get("origin", "UNSPECIFIED")
                                               for ident in seen_candidate))}


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("input", "reference", "baseline", "candidate", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--legacy-module", type=Path, default=LEGACY)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    summary = compare(args)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print(json.dumps({k: summary[k] for k in ("combined_graph_and_session_projection", "by_group")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
