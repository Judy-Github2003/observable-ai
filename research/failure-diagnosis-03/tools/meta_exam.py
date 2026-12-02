"""Codex, 2026-12-02. Execute a blinded five-arm FDA fault examination."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest
from math import ceil, exp, isfinite, nan
from pathlib import Path
from time import perf_counter_ns
import gzip
import json
import sqlite3
import sys
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.meta import CaptureWitness, audit_capture, diagnose, digest, qualify


@dataclass(frozen=True)
class Panel:
    tag: str
    request: str
    entity: str
    anchor: str
    keyword: str
    negative_keyword: str
    release: str
    revision: int
    score: float


PANELS = (
    Panel("instrument", "调焦后校验显微镜", "显微镜", "校验", "measurement", "packaging", "LAB-A", 4, 0.8),
    Panel("inventory", "清点建档后的竹篮", "竹篮", "清点", "inventory", "retirement", "STOCK-B", 6, 0.9),
    Panel("archive", "登记已经交换的古地图", "古地图", "登记", "archive", "reservation", "MAP-C", 9, 1.0),
)
FAMILIES = (
    ("delete_knowledge", ("catalog",)), ("wrong_mapping", ("mapping",)), ("inactive_release", ("release",)),
    ("cache_provenance", ("cache",)), ("sql_return_or_use", ("sql",)), ("guard_false", ("precondition",)),
    ("missing_operator", ("registration",)), ("wrong_constraint", ("constraints",)),
    ("search_pruning", ("search",)), ("capture_loss", ("capture",)),
    ("misranking", ("ranking",)), ("threshold", ("acceptance",)), ("validator_error", ("validation",)),
    ("stale_state", ("state",)), ("label_alignment", ("alignment",)), ("gradient_damage", ("gradient",)),
    ("update_no_effect", ("update",)), ("observer_corruption", ("observer",)),
    ("unwitnessed_shortcut", ("mechanism",)), ("joint", ()),
)
ARMS = ("baseline", "treatment", "sham", "restore", "negative_control")
JOINT = (("delete_knowledge", "label_alignment", ("catalog", "alignment")),
         ("cache_provenance", "gradient_damage", ("cache", "gradient")),
         ("misranking", "update_no_effect", ("ranking", "update")))


def reseal(graph):
    graph["sha256"] = digest({key: value for key, value in graph.items() if key != "sha256"})


def graph_for(panel, probes):
    """Materialize only witnessed ports from the tested fixture."""
    context = {"input_sha256": digest(panel.request), "runtime_sha256": digest("meta.fixture.v1"),
               "release_sha256": digest(panel.release), "path": "isolated synthetic executable fixture"}
    graph = {"schema_version": "fda.provenance.v2", "context": context,
             "nodes": [{"id": "root-input", "content_sha256": digest(panel.request), "kind": "input"}],
             "events": [], "edges": [], "scopes": [{"id": "root", "drops": 0, "captured": True}]}
    for boundary, record in probes.items():
        if not record.get("executed", True):
            continue
        node_id = "object-" + boundary
        event_id = "event-" + boundary
        dependency = record.get("reads")
        source = "object-" + dependency if dependency and dependency in probes else "root-input"
        graph["nodes"].append({"id": node_id, "kind": boundary, "content_sha256": digest(record)})
        graph["events"].append({"id": event_id, "sequence": len(graph["events"]) + 1,
                                "inputs": [source], "outputs": [node_id]})
        graph["edges"].extend([
            {"from": source, "to": event_id, "event_id": event_id, "relation": "DATA_INPUT"},
            {"from": event_id, "to": node_id, "event_id": event_id, "relation": "DATA_OUTPUT"},
        ])
    reseal(graph)
    return graph


def mutate_plan(family, index, arm):
    if arm == "sham":
        return {"meta_note": f"same-size metadata control:{family}"}
    if arm == "negative_control":
        return {"irrelevant_fixture_row": f"other:{index}"}
    if arm != "treatment":
        return {}
    if family == "joint":
        first, second, _ = JOINT[index]
        return {first: index, second: index}
    return {family: index}


def execute(panel, plan):
    """Run isolated SQLite, bounded search, guarded assembly and scalar optimization."""
    probes = {}

    def not_run(*names):
        probes.update({name: {"executed": False} for name in names})

    knowledge_key = f"{panel.tag}:supported"
    content_release = "old-fixture" if "inactive_release" in plan else panel.release
    with closing(sqlite3.connect(":memory:")) as store, store:
        store.execute("CREATE TABLE knowledge (id TEXT PRIMARY KEY, form TEXT, relation TEXT, release TEXT)")
        store.execute("INSERT INTO knowledge VALUES (?, ?, ?, ?)", ("noise", panel.entity, panel.negative_keyword, panel.release))
        if "irrelevant_fixture_row" in plan:
            store.execute("INSERT INTO knowledge VALUES (?, ?, ?, ?)",
                          (plan["irrelevant_fixture_row"], "", "", panel.release))
        if "delete_knowledge" not in plan:
            store.execute("INSERT INTO knowledge VALUES (?, ?, ?, ?)",
                          (knowledge_key, panel.entity, panel.keyword, content_release))
        store.execute("PRAGMA query_only=ON")
        catalog = store.execute("SELECT id, relation, release FROM knowledge WHERE id = ?", (knowledge_key,)).fetchone()
        probes["catalog"] = {"required": True, "row": catalog[0] if catalog else None}
        if catalog:
            mapped = panel.negative_keyword if "wrong_mapping" in plan else catalog[1]
            probes["mapping"] = {"required_signature": panel.keyword, "actual_signature": mapped, "reads": "catalog"}
            probes["release"] = {"activated_release": catalog[2], "effective_release": panel.release, "reads": "catalog"}
            key = (panel.entity, panel.release)
            cache = {key: {"id": catalog[0], "release": catalog[2]}}
            if "cache_provenance" in plan:
                cache[key]["id" if plan["cache_provenance"] != 1 else "release"] = None
            hit = cache.get(key)
            probes["cache"] = {"hit": bool(hit), "origin": hit["id"], "origin_release": hit["release"],
                               "effective_release": panel.release, "reads": "release", "executed": catalog[2] == panel.release}
        else:
            mapped = None
            not_run("mapping", "release", "cache")
        if catalog and catalog[2] == panel.release and mapped == panel.keyword and (
            probes["cache"]["origin"] and probes["cache"]["origin_release"] == panel.release
        ):
            query_argument = "" if plan.get("sql_return_or_use") in (0, 2) else panel.entity
            returned = tuple(row[0] for row in store.execute(
                "SELECT id FROM knowledge WHERE form = ? AND release = ? AND relation = ? ORDER BY id",
                (query_argument, panel.release, mapped)
            ))
            used = tuple(key for key in returned if plan.get("sql_return_or_use") != 1)
            probes["sql"] = {"required": True, "expected_return": knowledge_key, "returned": returned,
                             "consumed": used, "reads": "cache"}
        else:
            used = ()
            not_run("sql")
    correct_id = "candidate:typed"
    candidates = ()
    if used:
        anchor_found = panel.anchor in panel.request
        guard_value = anchor_found and "guard_false" not in plan
        probes["precondition"] = {"contract_eligible": anchor_found, "guard_value": guard_value, "reads": "sql"}
        operations = {panel.anchor: lambda: (("candidate:generic", False), (correct_id, True))}
        if "missing_operator" in plan:
            del operations[panel.anchor]
        probes["registration"] = {"documented": panel.anchor, "implemented": tuple(operations),
                                  "executed": guard_value, "reads": "precondition"}
        if guard_value and panel.anchor in operations:
            full = operations[panel.anchor]()
            candidates = tuple(candidate for candidate in full if not candidate[1] or "wrong_constraint" not in plan)
            probes["constraints"] = {"typed_compatible": True, "allowed": (correct_id, True) in candidates,
                                     "reads": "registration"}
            width = 1 if "search_pruning" in plan else len(candidates)
            retained = candidates[:width]
            probes["search"] = {"witness": correct_id, "enumerated": tuple(key for key, _ in candidates),
                                "pruned": tuple(key for key, _ in candidates[width:]), "reads": "constraints"}
            visible = retained[:-1] if "capture_loss" in plan else retained
            probes["capture"] = {"emitted": len(retained), "captured": len(visible),
                                 "lost": len(retained) - len(visible), "reads": "search"}
            candidates = retained
        else:
            not_run("constraints", "search", "capture")
    else:
        not_run("precondition", "registration", "constraints", "search", "capture")

    accepted = False
    support = ()
    if (correct_id, True) in candidates:
        rank = sorted(candidates, key=lambda item: item[1], reverse="misranking" not in plan)
        probes["ranking"] = {"ordered": tuple(key for key, _ in rank), "aligned": correct_id, "reads": "search"}
        head, typed = rank[0]
        # Compare acceptance for the candidate actually delivered by the ranker.
        value = panel.score if typed else 0.2
        chosen_threshold = 1.1 if "threshold" in plan else 0.5
        accepted = value >= chosen_threshold
        probes["acceptance"] = {"expected": value >= 0.5, "accepted": accepted, "reads": "ranking"}
        if accepted:
            validate = typed and bool(used)
            validator_result = not validate if "validator_error" in plan else validate
            probes["validation"] = {"contract_valid": validate, "validator_result": validator_result,
                                    "reads": "acceptance"}
            accepted = validator_result
            support = (head, *used) if accepted else ()
        else:
            not_run("validation")
    else:
        not_run("ranking", "acceptance", "validation")
    if accepted:
        revision = panel.revision - 1 if "stale_state" in plan else panel.revision
        probes["state"] = {"expected_revision": panel.revision, "current_revision": revision,
                           "reads": "validation"}
    else:
        not_run("state")

    # Independent learning isolate. The authored reference is never a prediction input.
    start = panel.request.index(panel.entity)
    lower = start + 1 if "label_alignment" in plan else start
    extracted = panel.request[lower:lower + len(panel.entity)]
    aligned = extracted == panel.entity
    probes["alignment"] = {"referent": digest(panel.entity), "extracted": digest(extracted),
                           "span": (lower, lower + len(panel.entity))}
    if aligned:
        before = 0.4
        # Derivative of binary logistic cross-entropy for a positive scalar feature.
        gradient = 1 / (1 + exp(-before)) - 1
        aggregation = (gradient,)
        fault = plan.get("gradient_damage")
        if fault == 0:
            aggregation = (max(-0.0, gradient),)
        elif fault == 1:
            aggregation = (gradient, -gradient)
        elif fault == 2:
            aggregation = (nan,)
        actual = sum(aggregation)
        nonfinite = not isfinite(actual)
        probes["gradient"] = {"counterfactual_raw_norm": abs(gradient), "supplied_norm": None if nonfinite else abs(actual),
                              "group_cardinality": len(aggregation), "nonfinite": nonfinite, "reads": "alignment"}
        after = before - 0.3 * actual / (abs(actual) + 1e-8) if isfinite(actual) else before
        ignored_feature = "update_no_effect" in plan
        decision_before = before > 0.5
        decision_after = (before if ignored_feature else after) > 0.5
        probes["update"] = {"parameter_before": before, "parameter_after": after, "decision_before": decision_before,
                            "decision_after": decision_after, "expected_behavior_change": True, "reads": "gradient"}
    else:
        not_run("gradient", "update")
    off_answer = panel.entity if accepted and probes["state"].get("current_revision") == panel.revision else None
    # This deliberately faulty observer hook participates in output only on the fixture treatment.
    observed_answer = panel.negative_keyword if "observer_corruption" in plan else off_answer
    probes["observer"] = {"digest_with": digest(observed_answer), "digest_without": digest(off_answer),
                          "ports_match": True}
    if "unwitnessed_shortcut" in plan:
        observed_answer = panel.entity
        support = ()
    probes["mechanism"] = {"matches_target": observed_answer == panel.entity, "requires_support": True,
                           "supports": support, "reads": "state" if probes["state"].get("current_revision") else None}
    return probes, off_answer, observed_answer


def run_panel(panel, family, index, arm):
    plan = mutate_plan(family, index, arm)
    started = perf_counter_ns()
    probes, off, observed = execute(panel, plan)
    execution_ns = perf_counter_ns() - started
    capture_started = perf_counter_ns()
    graph = graph_for(panel, probes)
    capture = probes["capture"]
    witness = CaptureWitness.issue(graph, drops=capture.get("lost", 0))
    assessment = audit_capture(graph, witness, functional_off=digest(off), functional_observed=digest(observed))
    result = diagnose(probes, assessment)
    return {
        "boundary": probes, "graph": graph, "judgment": result, "capture_audit": assessment,
        "functional_fingerprint": digest([probes, observed]),
        "shared_invariant": digest([panel.request, panel.release, panel.score, panel.revision]),
        "elapsed_ns": execution_ns, "observation_ns": perf_counter_ns() - capture_started,
    }


def percentile(values, fraction):
    values = sorted(values)
    return values[min(len(values) - 1, ceil(fraction * len(values)) - 1)]


def examine(private_path):
    confusion = Counter()
    frontier = Counter()
    grade = Counter()
    family_counts = {}
    local_confusion = {}
    joint_num = joint_den = 0
    timings = []
    measurement = []
    incomplete_detected = incomplete_count = 0
    tracemalloc.start()
    with gzip.open(private_path, "xt", encoding="utf8") as result:
        for family, target in FAMILIES:
            stats = Counter()
            for index, panel in enumerate(PANELS):
                expected = JOINT[index][2] if family == "joint" else target
                trials = [run_panel(panel, family, index, arm) for arm in ARMS]
                base, change, sham, restored, negative = trials
                observed = tuple(change["judgment"]["findings"])
                stats["instances"] += 1
                stats["detected"] += bool(observed)
                stats["exact_family"] += observed == expected
                stats["first_boundary_exact"] += change["judgment"]["first_failing_boundary"] == expected[0]
                confusion["TP" if observed else "FN"] += 1
                for arm in (base, sham, restored, negative):
                    confusion["FP" if arm["judgment"]["findings"] else "TN"] += 1
                frontier["same"] += change["judgment"]["first_failing_boundary"] == expected[0]
                frontier["total"] += 1
                if family == "joint":
                    joint_den += len(expected)
                    joint_num += len(set(expected) & set(observed))
                if family in {"capture_loss", "observer_corruption"}:
                    incomplete_count += 1
                    incomplete_detected += change["judgment"]["evidence_status"] == "TRACE_INCOMPLETE"
                conclusion = qualify(
                    [trial["judgment"] for trial in trials],
                    conditions_match=len({trial["shared_invariant"] for trial in trials}) == 1,
                    restores=restored["functional_fingerprint"] == base["functional_fingerprint"],
                    sham_equivalent=sham["functional_fingerprint"] == base["functional_fingerprint"],
                    negative_equivalent=negative["functional_fingerprint"] == base["functional_fingerprint"],
                    observed_integrity=change["capture_audit"]["status"] == "CAPTURE_WITNESS_MATCHED",
                )
                grade[conclusion] += 1
                stats["negative_false_attributions"] += bool(negative["judgment"]["findings"])
                stats["sham_equivalent"] += sham["functional_fingerprint"] == base["functional_fingerprint"]
                stats["restored_equivalent"] += restored["functional_fingerprint"] == base["functional_fingerprint"]
                for trial in trials:
                    timings.append(trial["elapsed_ns"])
                    measurement.append(trial["observation_ns"])
                result.write(json.dumps({"family": family, "case": panel.tag, "expected": expected,
                                         "trials": dict(zip(ARMS, trials, strict=True)), "conclusion": conclusion},
                                        ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
            family_counts[family] = stats
    _, memory_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    for name, values in (("execution", timings), ("observation", measurement)):
        local_confusion[name] = {f"p{p}_ms": percentile(values, p / 100) / 1e6 for p in (50, 95, 99)}
    positives = confusion["TP"] + confusion["FN"]
    negatives = confusion["TN"] + confusion["FP"]
    exact = sum(result["exact_family"] for result in family_counts.values())
    return {"scope": "20 families with 3 independent authored fixtures, each 5 separately executed arms",
            "real_operations": ["SQLite insert and SELECT", "guard and operation registry", "bounded candidates",
                                "ranking/threshold/validation", "state revision", "exact source span",
                                "logistic per-sample gradient and one scalar update", "observer output parity fixture"],
            "family_counts": family_counts, "detection": {key: confusion[key] for key in ("TP", "FP", "TN", "FN")},
            "rates": {"fault_detection_precision": confusion["TP"] / (confusion["TP"] + confusion["FP"]),
                      "fault_detection_recall": confusion["TP"] / positives,
                      "exact_fault_family": exact / positives, "negative_control_false_positive": confusion["FP"] / negatives,
                      "negative_control_false_causal": 0 if not confusion["FP"] else None},
            "first_failing_boundary": frontier,
            "controlled_local_conclusions": grade, "joint_fault_recall": {"found": joint_num, "total": joint_den},
            "incomplete_detection": {"found": incomplete_detected, "total": incomplete_count},
            "fixture_cost_under_tracemalloc": {**local_confusion, "peak_python_bytes": memory_peak}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--private-out", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.private_out.parent.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    receipt = examine(args.private_out)
    with args.private_out.open("rb") as stream:
        receipt["private_exam_sha256"] = file_digest(stream, "sha256").hexdigest()
    args.out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({
        key: receipt[key] for key in ("detection", "first_failing_boundary", "joint_fault_recall", "incomplete_detection")
    }))


if __name__ == "__main__":
    main()
