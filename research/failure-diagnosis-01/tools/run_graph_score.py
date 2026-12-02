"""Codex, 2026-12-02. Independent grading of paired SL01 graph interventions."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import partial
from pathlib import Path
from statistics import median
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.graph import (feature_collision, graph_outcome, json_rows, keyed,
                            load_evaluators, recursive_projection, sha)
from fda.interventions import Replay, assess, coalition_values, exact_shapley
from run_graph_census import CANDIDATE_RUNTIME, read, vector_hash, write_json, write_line
from run_graph_replay import ARM_NAMES, SEMANTIC_FIELDS


FACTORS = {
    "baseline": (), "budget": ("budget",), "beam": ("beam",), "joint": ("beam", "budget"),
    "root_score_off": ("root_score_off",), "sham": (), "restore": (),
}
METRICS = ("generated", "retained", "top1", "accepted_correct")
PROBE_ARMS = ("budget", "beam", "joint", "root_score_off")
PINS = {"input": "inputs_sha256", "checkpoint": "checkpoint_sha256", "assets": "assets_sha256",
        "runtime": "runtime_modules_sha256", "route": "route"}


def unchanged_archived(gold, fresh):
    archived = gold["baseline"]
    before = graph_outcome(fresh, gold["reference"], lambda _expected, _actual: False)
    return (gold["archived_top1"] == fresh["top1"] and gold["archived_result_graph"] == fresh["graph"]
            and gold["archived_status"] == fresh["status"] and archived["accepted"] == before["accepted"]
            and gold["archived_retained_sha256"] == vector_hash(fresh["retained"]))


def summarize_pairs(counts, statuses, controlled, outcomes, views):
    counts.update(["units", "valid_restore" if controlled else "invalid_restore"])
    if not controlled:
        return
    base = outcomes["baseline"]
    for name in PROBE_ARMS:
        row = outcomes[name]
        counts.update([f"{name}/cases"])
        for metric in METRICS:
            counts.update([f"{name}/{metric}/{statuses[name][metric]['status']}"])
        if base["accepted_wrong"] != row["accepted_wrong"]:
            counts.update([f"{name}/accepted_wrong/{int(base['accepted_wrong'])}->{int(row['accepted_wrong'])}"])
        if views[name]["candidate_hash"] != views["baseline"]["candidate_hash"]:
            counts.update([f"{name}/candidate_set_changed"])
        if views[name].get("generated") != views["baseline"].get("generated"):
            counts.update([f"{name}/observed_generated_set_or_order_changed"])
        if views[name]["top1"] != views["baseline"]["top1"]:
            counts.update([f"{name}/top1_graph_changed"])
        counts.update([f"{name}/stage/{base['stage']}->{row['stage']}"])
    for metric in METRICS:
        signs = [outcomes[name][metric] for name in ("baseline", "budget", "beam", "joint")]
        if all(type(value) is bool for value in signs):
            counts.update([f"joint/{metric}/cells/" + "".join(map(str, map(int, signs)))])
        else:
            counts.update([f"joint/{metric}/unobserved"])


def observed_support(outcomes, controlled, view, trial, archive_observed):
    if not (controlled and archive_observed):
        return []
    base = outcomes["baseline"]
    evidence = []
    for arm in ("budget", "beam", "joint"):
        repaired = [m for m in ("generated", "retained") if base[m] is False and outcomes[arm][m] is True]
        if repaired:
            evidence.append({"code": "F12", "arm": arm, "recovered": repaired,
                             "note": "Manipulated search configuration exposes correct structure in the measured scope."})
    if (not base["top1"] and base["retained"] is True and outcomes["root_score_off"]["top1"]
            and view["baseline"]["candidate_hash"] == view["root_score_off"]["candidate_hash"]):
        evidence.append({"code": "F14", "arm": "root_score_off", "recovered": ["top1"],
                         "note": "Removal of the learned root score changes first choice with same candidate set."})
    if (base["top1"] and not base["accepted_correct"] and outcomes["root_score_off"]["accepted_correct"]
            and view["baseline"]["top1"] == view["root_score_off"]["top1"]
            and view["baseline"]["candidate_hash"] == view["root_score_off"]["candidate_hash"]):
        evidence.append({"code": "F15", "arm": "root_score_off", "recovered": ["accepted_correct"],
                         "note": "Score-mediated acceptance changed with identical selected graph and candidate identities.",
                         "scores": {arm: {key: view[arm][key] for key in ("result_score", "margin")}
                                    for arm in ("baseline", "root_score_off")}})
    if trial and trial.get("same_vector_and_offset"):
        evidence.append({"code": "F13", "arm": "observed", "recovered": [],
                         "note": "A reference-matching root and the wrong top root tie in both recorded features and offset."})
    return evidence


def runtime_pins(research, verified_snapshot, modules):
    manifest = read(verified_snapshot / "FROZEN_REPLAY.json")
    if manifest["runtime_commit"] != CANDIDATE_RUNTIME:
        raise ValueError("wrong archived runtime commit")
    packages = {"scvc02": "semantic-conversion-02", "solver01": "semantic-solver-01",
                "solver02": "semantic-solver-02", "sl01": "semantic-learning-01"}
    counts = Counter()
    for module, digest in modules.items():
        package, _, member = module.partition(".")
        path = Path(packages[package]) / package / ((member or "__init__") + ".py")
        current, archived = research / path, verified_snapshot / "snapshot" / "research" / path
        archived_digest = manifest["runtime_blob_sha256"][(Path("research") / path).as_posix()]
        if sha(current) != digest or sha(archived) != archived_digest:
            raise ValueError("graph runtime failed current/archive pin")
        if archived_digest == digest:
            counts.update(["exact"])
        elif current.read_bytes().replace(b"\r\n", b"\n") == archived.read_bytes().replace(b"\r\n", b"\n"):
            counts.update(["newline_normalized_equal"])
        else:
            raise ValueError("probe runtime diverged from frozen SL01 snapshot")
    return counts


def latency(rows):
    ordered = sorted(rows)
    if not ordered:
        return None
    return {"n": len(ordered), "p50_ms": median(ordered),
            "p95_ms": ordered[min(len(ordered)-1, int(len(ordered)*.95))]}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("research", "census", "replay", "output", "verified-snapshot"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    legacy, frozen, _ = load_evaluators(args.research)
    comparators = {"development": partial(recursive_projection, score=legacy),
                   "challenge": partial(recursive_projection, score=legacy),
                   "historical_custody": legacy.full}
    panel = read(args.census / "GRAPH_CENSUS.json")["panel"]
    refs = args.census / "probe_labels.jsonl"
    labels_sha = sha(refs)
    if labels_sha != panel["reference_sha256"]:
        raise ValueError("diagnostic reference hash differs")
    labels = keyed(json_rows(refs))
    groups = defaultdict(Counter)
    all_stats = Counter()
    kvas, timings = defaultdict(Counter), defaultdict(list)
    cases_seen = set()
    receipts = []
    layout_observed = Counter()
    pin_check = None
    source_graph_hashes = set()
    with (args.output / "GRAPH_INTERVENTION_EVIDENCE.jsonl").open("x", encoding="utf8", newline="\n") as detail:
        for shard in sorted(args.replay.glob("shard-*.jsonl")):
            receipt = read(shard.with_suffix(".run.json"))
            digest = sha(shard)
            assert receipt["output_sha256"] == digest and not receipt["socket_attempts"]
            assert (receipt["schema"], receipt["query_only_assets"], receipt["inputs_sha256"], tuple(receipt["arms"])
                    ) == ("fda.graph-replay.v1", True, panel["input_sha256"], ARM_NAMES)
            receipts.append(receipt)
            pins = runtime_pins(args.research, args.verified_snapshot, receipt["runtime_modules_sha256"])
            if pin_check is not None and pins != pin_check:
                raise ValueError("inconsistent module pins across probes")
            pin_check = pins
            blob = {key: receipt[other] for key, other in PINS.items()}
            source_graph_hashes.add(vector_hash(blob))
            row_count = 0
            for row in json_rows(shard):
                row_count += 1
                ident, views = row["id"], row["arms"]
                gold = labels[ident]
                if ident in cases_seen or gold["cohort"] != row["cohort"] or tuple(views) != ARM_NAMES:
                    raise ValueError("mismatched replay membership/arm")
                cases_seen.add(ident)
                compare = comparators[row["cohort"]]
                target = gold["reference"]
                base = views["baseline"]
                archive_same = unchanged_archived(gold, base)
                all_stats.update(["archive_exact" if archive_same else "archive_diff"])
                cohort = f"{row['cohort']}/{gold['selection_class']}"
                if not archive_same:
                    groups[cohort].update(["archive_difference"])
                invariant = vector_hash({**blob, "id": ident, "config": {"budget": base["budget"], "beam": base["beam"]},
                                         "reference_sha256": labels_sha, "comparator": sha(Path(legacy.__file__)),
                                         "scope": "legacy strict projection", "snapshot": "fresh parse context"})
                hash_fields = {arm: vector_hash({key: view[key] for key in SEMANTIC_FIELDS if key in view})
                               for arm, view in views.items()}
                outcome = {arm: graph_outcome(view, target, compare) for arm, view in views.items()}
                statuses = {}
                for arm in PROBE_ARMS:
                    statuses[arm] = {}
                    for metric in METRICS:
                        def replay(name):
                            hit = outcome[name][metric]
                            return Replay(ident, invariant, FACTORS[name], hit, None if hit is None else float(not hit),
                                          hash_fields[name], f"{digest}:{ident}:{name}")
                        statuses[arm][metric] = assess(replay("baseline"), replay(arm), replay("restore"),
                                                       sham=replay("sham"))
                same = hash_fields["baseline"] == hash_fields["restore"] == hash_fields["sham"]
                summarize_pairs(groups[cohort], statuses, same, outcome, views)
                summarize_pairs(all_stats, statuses, same, outcome, views)
                trial = feature_collision(base, target, compare)
                supported = observed_support(outcome, same, views, trial, archive_same)
                support_codes = sorted({r["code"] for r in supported})
                for code in support_codes:
                    layout_observed[code] += 1
                mapped_cause = "MULTIPLE_SUPPORTED" if len(support_codes) > 1 else "UNLOCALIZED"
                if outcome["baseline"]["accepted_correct"]:
                    mapped_cause = None
                if same and archive_same and gold["selection_class"] == "failure":
                    all_stats["distinct_frozen_failure_with_valid_pair"] += 1
                    all_stats["failure_primary_class/" + (mapped_cause or "none")] += 1
                    for metric in METRICS:
                        all_stats[f"distinct_failure_with_any_{metric}_rescue"] += any(
                            statuses[arm][metric]["status"] == "TARGET_RESCUED" for arm in PROBE_ARMS)
                    if all(type(outcome[name]["accepted_correct"]) is bool for name in ("baseline", "budget", "beam", "joint")):
                        replays = [Replay(ident, invariant, FACTORS[name], outcome[name]["accepted_correct"],
                                          float(not outcome[name]["accepted_correct"]), hash_fields[name],
                                          f"{digest}:{ident}:{name}") for name in ("baseline", "budget", "beam", "joint")]
                        table = coalition_values(replays, ("beam", "budget"), value="target")
                        kvas[cohort].update(exact_shapley(table, ("beam", "budget")))
                        kvas[cohort]["fully_measured_case_count"] += 1
                elif same and archive_same:
                    all_stats["distinct_positive_control_with_valid_pair"] += 1
                for arm, view in views.items():
                    timings[f"{row['cohort']}/{arm}"].append(view["elapsed_ms"])
                write_line(detail, {"id": ident, "historical_case_id": gold["historical_case_id"],
                            "historical_ref": gold["record_ref"], "cohort": row["cohort"], "turn": gold["turn"],
                            "selection_class": gold["selection_class"], "frozen_behavior_unchanged": archive_same,
                            "controls": {"restore": hash_fields["baseline"] == hash_fields["restore"],
                                         "sham": hash_fields["baseline"] == hash_fields["sham"]},
                            "invariant_sha256": invariant, "outcomes": outcome, "tests": statuses,
                            "stable_outcome_sha256": hash_fields, "root_feature_collision": trial,
                            "supported_causes": support_codes, "conditional_support": supported,
                            "primary_cause": mapped_cause, "receipt": digest})
            if row_count != receipt["rows"]:
                raise ValueError("incorrect graph probe shard count")
    if cases_seen != labels.keys() or len(source_graph_hashes) != 1 or len(receipts) != receipts[0]["workers"]:
        raise ValueError("incomplete or heterogeneous graph replay shards")
    output = {"schema": "fda.graph-interventions.v1", "cohorts": groups, "totals": all_stats,
              "same_runtime_as_SL01_release": CANDIDATE_RUNTIME,
              "factorial_accepted_correct_shapley_sum": kvas,
              "timings": {key: latency(values) for key, values in timings.items()},
              "runtime_receipts": receipts, "runtime_pin_comparison": pin_check, "panel_receipt": panel,
              "source_aware_cause_support_nonexclusive": layout_observed,
              "scope": "historical stratified panel; not a population estimate or independent capability result",
              "observability": "generated refers to observed before-root-beam pool; sampled/local generation has separate budgets",
              "private_pair_index_sha256": sha(args.output / "GRAPH_INTERVENTION_EVIDENCE.jsonl")}
    write_json(args.output / "GRAPH_INTERVENTIONS.json", output)
    print(json.dumps({"totals": all_stats, "cause_support": layout_observed}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
