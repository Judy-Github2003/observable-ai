"""Codex, 2026-12-02. Independently join real candidate traces to native local references."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from math import comb, isfinite, sqrt
from pathlib import Path
from random import Random
import sys

from common import assets, checksum, read, rows, save, write_line


def matched_options(domains, wanted):
    """Retain exact options per role, including empty slots for missing roles."""
    return {role: {x["id"] for x in domains[role]
                   if (x["graph"].get("name"), tuple(x.get("span") or ())) in values}
            if role in domains else set() for role, values in wanted.items()}


def strict_native(trace, prompt, label, context_weights, exact_alignment, translation, compile_forest, unfactorable):
    annotations = [x for x in label.get("local_labels", ()) if x["kind"] == "role"]
    by_frame = defaultdict(lambda: defaultdict(set))
    invalid = set()
    for ref in annotations:
        group = (ref["predicate"], tuple(ref["anchor"]))
        if not exact_alignment(prompt, ref, translation):
            invalid.add(group)
            continue
        for value in ref["references"]:
            if value.get("name"):
                by_frame[group][ref["role"]].add((value["name"], tuple(ref["span"])))
    for group in invalid:
        by_frame.pop(group, None)
    metrics = Counter({
        "comparable": bool(by_frame), "trace_incomplete": bool(trace["parents"]),
        "reference_role_count": len(annotations), "unaligned_anchor_groups": len(invalid),
    })
    loss_candidates = []
    seen = set()
    objective_codes = Counter()
    for event in trace["local"]:
        data = event["data"]
        key = (data.get("predicate", data.get("frame")), tuple(data.get("anchor", ())))
        wanted = by_frame.get(key)
        if not wanted:
            continue
        if event["code"] == "ANCHOR_SLOTS":
            metrics["layout_matched"] += 1
            if data["typed_counts"] and not all(data["typed_counts"].values()):
                metrics["empty_type_guard"] += 1
            continue
        if event["code"] != "AFTER_CONSTRAINT_FILTER":
            continue
        domains = data["domains"]
        metrics["role_domain_observed"] += 1
        options = matched_options(domains, wanted)
        if options and any(options.values()):
            metrics["exact_role_domain"] += 1
        if not options or not all(options.values()):
            objective_codes["NO_EXACT_ALL_ROLES"] += 1
            continue
        fingerprint = (key, data["construction"],
                       tuple((role, tuple(x["id"] for x in choices)) for role, choices in domains.items()))
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        try:
            forest = compile_forest(domains, predicate=key[0], construction=data["construction"],
                                    anchor=data["anchor"], labels=options, max_states=2500, max_edges=8000)
        except unfactorable:
            objective_codes["UNFACTORABLE"] += 1
            continue
        outcome = forest.evaluate_nll(context_weights)
        objective_codes[outcome["status"]] += 1
        if outcome["status"] != "OK":
            continue
        gradient = outcome["gradient"]
        if not all(isfinite(x) for x in (*gradient.values(), outcome["loss"])):
            raise ValueError("Nonfinite native result")
        norm = sqrt(sum(x * x for x in gradient.values()))
        metrics["correct_joint_domain"] += 1
        metrics["loss_computed"] += 1
        metrics["nonzero_gradient"] += norm > 1e-12
        loss_candidates.append({"frame": key[0], "anchor": key[1], "construction": data["construction"],
                                "loss": outcome["loss"], "gradient_l2": norm, "gradient": gradient,
                                "forest_counts": forest.counts})
    return metrics, objective_codes, loss_candidates


def predicted(directory):
    receipt = read(directory / "REPLAY_RECEIPT.json")
    predictions = list(sorted(directory.glob("pred-*.jsonl.gz")))
    pins = {ref["prediction_sha256"] for ref in receipt["predictions"]}
    if {checksum(path) for path in predictions} != pins:
        raise ValueError("Predictions do not match runtime receipts")
    for path in predictions:
        yield from rows(path)


def paired_95(values):
    if not values:
        return None
    rng = Random(610523)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n))/n for _ in range(1200))
    return [means[30], means[-31]]


def transition(before, after, key, cases):
    changes = [int(bool(after[case].get(key))) - int(bool(before[case].get(key))) for case in cases]
    gains, losses = changes.count(1), changes.count(-1)
    changed = gains + losses
    paired_p = min(1., 2 * sum(comb(changed, j) for j in range(min(gains, losses) + 1)) / 2**changed)
    return {"cases": len(cases), "gains": gains, "losses": losses, "net": gains-losses,
            "paired_bootstrap_95_fraction": paired_95(changes), "paired_mcnemar_exact_p": paired_p}


def grade(args):
    release, locations = assets(args.build)
    fda3 = args.build / "failure-diagnosis-03/worktree/research/failure-diagnosis-03"
    sys.path[:0] = [str(release / "app"), str(release / "app/tools"), str(locations["fda"] / "fda-task"),
                    str(fda3 / "tools")]
    from adapters.live import frozen_imports
    frozen = locations["fda"] / "frozen"
    frozen_imports(frozen / "research")
    from learning_census import exact_alignment
    from scvc02.engine import SPAN_TRANSLATION
    from sl01.role_forest import UnfactorableRoleForest, compile_role_forest
    from train_local import role_forests

    prompts = {item["id"]: item["text"] for item in rows(args.inputs)}
    labels = {item["id"]: item for item in rows(args.labels)}
    if labels.keys() != prompts.keys():
        raise ValueError("Native grading membership mismatch")
    phase = args.build / "semantic-learning-02/private/training/epoch3.json"
    weights = read(frozen / "checkpoint.json")["weights"] | read(phase)["role_weights"]
    groups = {case: label.get("development_origin", "native_test") for case, label in labels.items()}
    cohort549_file = (args.build / "failure-diagnosis-03/private/learning/native-loss-guards/"
                      "NATIVE_TRAIN_OBJ_TRACE.private.jsonl.gz")
    cohort549 = {item["sample_id"] for item in rows(cohort549_file)
                 if item["first_observed_supervision_boundary"] == "LAYOUT_OBSERVED_ROLE_DOMAIN_ABSENT"
                 and item["alignment"]["exact_clause_typed_empty_layouts_observed"]} & labels.keys()
    args.out.mkdir(parents=True, exist_ok=False)
    results = {}
    cases_by_arm = {}
    for name, src in args.arm:
        scope = defaultdict(Counter)
        case_metrics = {}
        objective_codes = Counter()
        native_artifact = args.out / (name + ".private.jsonl")
        with native_artifact.open("x", encoding="utf8", newline="\n") as stream:
            for prediction in predicted(Path(src)):
                case = prediction["id"]
                if case in case_metrics:
                    raise ValueError("Duplicate local prediction")
                trace = prediction["training"]
                metrics, codes, local = strict_native(trace, prompts[case], labels[case], weights,
                                                       exact_alignment, SPAN_TRANSLATION, compile_role_forest,
                                                       UnfactorableRoleForest)
                carry = Counter()
                for status, forest in role_forests(trace, labels[case]):
                    row = forest.evaluate_nll(weights) if forest is not None else {"status": status}
                    carry[row["status"]] += 1
                metrics["legacy_partial_objective"] = bool(carry["OK"])
                metrics["verified_world_writes"] = any((t.get("state") or {}).get("verified_world_write")
                                                       for t in prediction["turns"])
                metrics["external_actions"] = any((t.get("state") or {}).get("external_action")
                                                  for t in prediction["turns"])
                obj = {key: bool(value) for key, value in metrics.items()}
                case_metrics[case] = obj
                scope[groups[case]].update(obj)
                scope[groups[case]]["cases"] += 1
                if case in cohort549:
                    scope["historical_exact_empty_549"].update(obj)
                    scope["historical_exact_empty_549"]["cases"] += 1
                objective_codes.update(codes)
                write_line(stream, {"id": case, "scope": metrics, "legacy_objectives": carry,
                                    "strict_objectives": codes, "strict_forests": local})
        if case_metrics.keys() != labels.keys():
            raise ValueError("Incomplete native evaluation")
        cases_by_arm[name] = case_metrics
        results[name] = {"scopes": scope, "strict_objective_counts": objective_codes,
                         "private_sha256": checksum(native_artifact),
                         "replay_sha256": checksum(Path(src) / "REPLAY_RECEIPT.json")}
    names = list(cases_by_arm)
    base = cases_by_arm[names[0]]
    comparisons = {}
    scopes = {profile: [case for case in labels if groups[case] == profile] for profile in set(groups.values())}
    if cohort549:
        scopes["historical_exact_empty_549"] = sorted(cohort549)
    for name in names[1:]:
        comparisons[name] = {profile: {key: transition(base, cases_by_arm[name], key, membership) for key in
                             ("correct_joint_domain", "nonzero_gradient", "legacy_partial_objective")}
                             for profile, membership in scopes.items()}
    summary = {"input_sha256": checksum(args.inputs), "reference_sha256": checksum(args.labels),
               "n": len(labels), "historical_549_matched": len(cohort549), "arms": results, "comparisons": comparisons,
               "metric": "exact all annotated roles and anchored spans; finite nonconflicting role forest with observed choices",
               "legacy_compare": "frozen partial annotation objective preserved as a separate count"}
    save(args.out / "NATIVE_METRICS.json", summary)
    for name, result in results.items():
        for profile, counts in result["scopes"].items():
            print(name, profile, *[counts[key] for key in ("cases", "correct_joint_domain", "nonzero_gradient", "legacy_partial_objective")])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for flag in ("build", "inputs", "labels", "out"):
        p.add_argument("--" + flag, type=Path, required=True)
    p.add_argument("--arm", nargs=2, action="append", required=True)
    grade(p.parse_args())
