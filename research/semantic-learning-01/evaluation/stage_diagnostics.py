"""Codex, 2026-12-02. Diagnose measured root collisions and stage-specific replay effects."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from time import perf_counter

from capture_live import LearningEngine, SparseAdaGrad, audit_network, file_hash, records
from fit_live import qualifies


def summarize(result, label):
    rows = result["interpretations"]
    hits = [row for row in rows if qualifies(label, row["graph"])]
    first = rows[0] if rows else None
    return {
        "candidates": frozenset(row["candidate_id"] for row in rows),
        "top": first["candidate_id"] if first else None,
        "correct_top": bool(hits and first is hits[0]),
        "retained_correct": bool(hits),
        "accepted_correct": qualifies(label, result.get("graph")),
        "accepted_wrong": bool(result.get("graph")) and not qualifies(label, result["graph"]),
        "proof_candidates": sum(row["proof_qualified"] for row in rows),
    }


def collisions(result, label, totals):
    rows = result["interpretations"]
    if not rows or qualifies(label, rows[0]["graph"]):
        return
    correct = [row for row in rows[1:] if qualifies(label, row["graph"])]
    if not correct:
        return
    first = rows[0]
    old = [row for row in correct if row["features"] == first["features"]]
    new = [row for row in old if row["sl01_features"] != first["sl01_features"]]
    totals["wrong_first_correct_retained"] += 1
    totals["strictly_tied_old_vector_cases"] += bool(old)
    totals["all_correct_rows_tied_old_vector_cases"] += len(old) == len(correct)
    totals["separated_by_new_vector_cases"] += bool(new)
    totals["tied_old_candidate_pairs"] += len(old)
    totals["separated_by_new_vector_pairs"] += len(new)


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("prompts", "labels", "checkpoint", "source", "overlay", "context-overlay", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--prior-collisions", type=Path)
    parser.add_argument("--sample", type=int, default=144)
    args = parser.parse_args()
    requests = {row["id"]: row for row in records(args.prompts)}
    labels = {row["id"]: row for row in records(args.labels) if row["references"]}
    sort_key = lambda key: sha256(("sl01-stage-probe|" + key).encode()).digest()
    chosen = set(sorted(labels, key=sort_key)[:args.sample])
    prior = set()
    if args.prior_collisions:
        prior = {row["case_id"] for row in loads(args.prior_collisions.read_bytes())["rows"]}
        chosen |= prior.intersection(labels)
    keys = sorted(chosen, key=sort_key)
    stage_names = ("role", "span", "join", "root")
    state = SparseAdaGrad.restore(loads(args.checkpoint.read_bytes()))
    network = audit_network()
    pair_results = {}
    arm_results = {}
    base = {}
    for arm in ("full", "zero", *stage_names, "restored"):
        start = perf_counter()
        engine = LearningEngine(args.source, overlay=args.overlay, context_overlay=args.context_overlay,
                                learned={} if arm == "zero" else state.weights,
                                knowledge=False, capture=True, capture_local=False,
                                **{"learn_" + stage: stage != arm for stage in stage_names})
        counts, pair, ties, prior_ties = Counter(), Counter(), Counter(), Counter()
        try:
            for key in keys:
                result = engine.parse(requests[key]["text"], "b", 768, beam=16)
                label = labels[key]
                sample = summarize(result, label)
                counts.update({name: int(value) for name, value in sample.items()
                               if name not in ("candidates", "top")})
                if arm == "zero":
                    collisions(result, label, ties)
                    if key in prior:
                        collisions(result, label, prior_ties)
                if arm == "full":
                    base[key] = sample
                else:
                    previous = base[key]
                    pair["candidate_sets_changed"] += sample["candidates"] != previous["candidates"]
                    pair["first_choice_changed"] += sample["top"] != previous["top"]
                    for metric in ("correct_top", "retained_correct", "accepted_correct", "accepted_wrong"):
                        pair[metric + "_gains"] += sample[metric] and not previous[metric]
                        pair[metric + "_losses"] += not sample[metric] and previous[metric]
                    pair["logical_output_changed"] += sample != previous
        finally:
            engine.sources.close()
        arm_results[arm] = {**counts, "wall_seconds": perf_counter() - start}
        if arm == "zero":
            arm_results[arm].update(collisions=dict(ties), prior_collision_stratum=dict(prior_ties))
        if arm != "full":
            pair_results[arm] = pair
    if network or pair_results["restored"]["logical_output_changed"]:
        raise RuntimeError("unexpected network or non-repeatable weight restore")
    report = {"requests": len(keys), "random_hash_sample_n": min(args.sample, len(labels)),
              "additional_targeted_cases": len(keys) - min(args.sample, len(labels)),
              "matched_prior_collision_cases": len(prior.intersection(labels)),
              "sample_rule": "deterministic hash sample plus earlier exposed collision witnesses",
              "original_assets_retained": True, "new_contracts": False, "route": "b", "budget": 768, "beam": 16,
              "checkpoint_sha256": state.snapshot()["sha256"], "prompts_sha256": file_hash(args.prompts),
              "labels_sha256": file_hash(args.labels), "sample_membership_sha256": sha256("\n".join(keys).encode()).hexdigest(),
              "network_events": network, "arms": arm_results, "differences_vs_full": pair_results}
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
