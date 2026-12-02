"""Codex, 2026-12-02. Join immutable answer, opportunity, reference and source coverage receipts."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictReader, DictWriter
from gzip import open as gz
from hashlib import file_digest
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fda3.opportunities import BOUNDARIES


def digest_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def rows(path):
    with (gz if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8-sig") as stream:
        yield from map(json.loads, stream)


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def function_equal(new, old):
    keep = ("status", "graph", "top1", "answer", "state", "decision", "retained", "generated", "budget", "support", "scores")
    return new["memory"] == old["memory"] and len(new["turns"]) == len(old["turns"]) and all(
        all(new_t[key] == old_t[key] for key in keep)
        for new_t, old_t in zip(new["turns"], old["turns"])
    )


def summarize(build, out, directory):
    private = directory / "private"
    sl = build / "semantic-learning-02/private/final-replays"
    old = {row["id"]: row for path in sorted(sl.glob("sealed-ABCD-*.jsonl.gz")) for row in rows(path)}
    score = {row["id"]: row["score"] for row in rows(sl / "SEALED_SCORE.private.jsonl") if row["arm"] == "E3"}
    if set(old) != set(score) or len(old) != 650:
        raise ValueError("frozen historical cases differ")
    branch_counts = defaultdict(Counter)
    sessions = Counter()
    all_ops = Counter()
    status = Counter()
    dropped = Counter()
    affected = set()
    coverage_scope = private / "HISTORIC_OPPORTUNITY_INDEX.private.jsonl.gz"
    full_caps = 0
    shards = []
    with gz(coverage_scope, "xt", encoding="utf8", newline="\n") as index:
        for i in range(3):
            base = private / f"historical-v2-{i}"
            recorded = read(base / "RECEIPT.json")
            answer = base / "NATURAL.private.jsonl.gz"
            ledger = base / "OPPORTUNITY_LEDGER.private.jsonl.gz"
            if recorded["prediction_sha256"] != digest_file(answer) or recorded["ledger_sha256"] != digest_file(ledger):
                raise ValueError("historical output hash differs")
            shards.append({"shard": i, "receipt_sha256": digest_file(base / "RECEIPT.json"), **recorded})
            all_ops.update(recorded["stage_calls"])
            status.update(recorded["counts"])
            dropped.update(recorded["dropped"])
            for line, (pred, obs) in enumerate(zip(rows(answer), rows(ledger), strict=True), 1):
                key = pred["id"]
                if key != obs["id"] or key in affected:
                    raise ValueError("row custody differs")
                grade = score[key]
                affected.add(key)
                equal = function_equal(pred, old[key])
                target_areas = []
                figures = Counter((r["operation_id"], r["status"]) for r in obs["records"])
                if grade.get("graph_N"):
                    target_areas.append("graph")
                    if grade.get("correct_retained"):
                        target_areas.append("correct_retained")
                    elif pred["turns"][-1]["generated"]:
                        target_areas.append("other_complete")
                    else:
                        target_areas.append("no_complete_observed")
                    if grade.get("wrong_accepted"):
                        target_areas.append("wrong_adopted")
                elif grade.get("question_positive_N"):
                    target_areas.append("dialogue_positive")
                else:
                    target_areas.append("dialogue_controls")
                any_lim = any(r["declared_domain"]["limit_reason"] for r in obs["records"])
                any_missing = bool(obs["capture_dropped"])
                full_caps += any_missing
                for area in target_areas:
                    branch_counts[area].update({"scope_with_capture_drop": int(any_missing),
                        "bounded_work": int(any_lim),
                        "empty_typed_layout_observed": int(bool(obs["counts"].get("empty_typed_layouts"))),
                        "actual_root_validation_observed": int(bool(obs["stage_calls"].get("graph_validation")))})
                    sessions[area] += 1
                index.write(json.dumps({"case_id": key, "cohorts": target_areas, "functional_matches_frozen": equal,
                    "shard": i, "line": line, "ledger_sha256": recorded["ledger_sha256"],
                    "comparison_sha256": digest_file(sl / "SEALED_SCORE.json"),
                    "opportunity_states": {"/".join(keys): n for keys, n in figures.items()}},
                    ensure_ascii=False, separators=(",", ":")) + "\n")
                sessions["functional_equal"] += equal
    if affected != set(old) or sessions["functional_equal"] != 650:
        raise ValueError("frozen agreement scope differs")
    data = {"cohort_count": sessions, "hist_status_counts": status, "historical_stage_counts": all_ops,
            "per_cohort_boundaries": branch_counts, "historical_cases_with_capture_drop": full_caps,
            "status_schema": "FDA-03 opportunities",
            "drops": dropped, "shards": shards, "private_index_sha256": digest_file(coverage_scope),
            "l6_scoped_probe": read(private / "L6-run/RECEIPT.json"),
            "new_synthetic_tight_budget": read(private / "public-tight/RECEIPT.json"),
            "limits": ["Per-operation scope counts overlap across requests and spans.",
                       "Absent roots keep UNKNOWN if no valid negative scope evidence exists.",
                       "History already exposed; L6 uses diagnostic positives, no independent new grading claim."]}
    write(out / "OPPORTUNITY_AGGREGATE.json", data)
    return data


def static_register(build, out, baseline, data):
    frozen = build / "semantic-learning-02"
    f2 = baseline / "evidence/PATH_INVENTORY.csv"
    with f2.open(encoding="utf-8-sig", newline="") as stream:
        inventory = list(DictReader(stream))
    rows_out = []
    for item in inventory:
        legacy = item["provenance"] in {"legacy_static", "prior_receipt", "source_missing"}
        is_formal = "src/main/kotlin" in item["path"]
        scope_class = "SCOPE-C" if legacy or is_formal else "SCOPE-B" if item["stage"] == "A" else "SCOPE-A"
        state = "LEGACY" if legacy and not is_formal else "ACTIVE"
        if not item["source_sha256"]:
            state = "NOT_AVAILABLE"
        rows_out.append({"scope_class": scope_class, "module": item["module_owner"], "symbol": item["symbol"],
                         "code_sha256": item["source_sha256"], "status": state, "boundary": item["inputs_or_contract"],
                         "capture_state": "FDA02_INHERITED" if not legacy and not is_formal else "STATIC_ONLY",
                         "dynamic_fda03": "NOT_CHECKED_AT_SYMBOL_LEVEL", "evidence_ref": "FDA02 PATH_INVENTORY.csv",
                         "gap": item["gap"]})
    registry = []
    for key, op in BOUNDARIES.items():
        namespace, file = op.owner.split(".")
        if namespace == "sl02":
            path = frozen / "private/release-E3/app/sl02" / (file + ".py")
        else:
            parts = {"scvc02": "semantic-conversion-02", "solver01": "semantic-solver-01",
                     "solver02": "semantic-solver-02", "sl01": "semantic-learning-01"}
            path = frozen / "ref-fda/frozen/research" / parts[namespace] / namespace / (file + ".py")
        count = data["historical_stage_counts"].get(key, 0) + data["l6_scoped_probe"]["stage_calls"].get(key, 0)
        registry.append({"operation_id": key, "symbol": f"{op.owner}.{op.symbol}", "code_sha256": digest_file(path),
                         "version": data["shards"][0]["runtime"], "preconditions": op.guards, "inputs": op.inputs,
                         "outputs": op.outputs, "witness": op.witness, "route": "B/frozen E3", "beam": 16,
                         "budget": 2048, "domain": "declared adapter hook and per-scope bound; no global exhaustion",
                         "observed_hooks": count})
        rows_out.append({"scope_class": "SCOPE-A", "module": op.owner, "symbol": op.symbol,
                         "code_sha256": registry[-1]["code_sha256"], "status": "ACTIVE", "boundary": key,
                         "capture_state": "FDA03_BOUNDED" if count else "NO_FDA03_HOOK_WITNESS",
                         "dynamic_fda03": f"{count} eligible observed hooks", "evidence_ref": "OPPORTUNITY_AGGREGATE.json",
                         "gap": "nonoccurrence only explained with a matched guard, limit or capture evidence"})
    rows_out.extend((
        {"scope_class": "SCOPE-C", "module": "Kotlin", "symbol": "formal main and production dispatch",
         "code_sha256": read(out / "BASELINE_RECEIPT.json")["other_module_pins"]["formal_cli"]["sha256"],
         "status": "ACTIVE", "boundary": "existing formal process", "capture_state": "STATIC_ONLY",
         "dynamic_fda03": "NOT_RUN", "evidence_ref": "BASELINE_RECEIPT.json",
         "gap": "no matched dynamic production harness in this isolate"},
        {"scope_class": "SCOPE-D", "module": "legacy", "symbol": "historical transformation trace edges",
         "code_sha256": "", "status": "NOT_REPRODUCIBLE", "boundary": "precursor row/version links",
         "capture_state": "HISTORICAL_PROVENANCE_GAP", "dynamic_fda03": "NOT_RUN",
         "evidence_ref": "KNOWLEDGE_LIFECYCLE_PROVENANCE.md", "gap": "complete prior row-level transformations not retained"}
    ))
    for files, table in (("COVERAGE_REGISTER.csv", rows_out), ("OPERATION_REGISTRY.csv", registry)):
        with (out / files).open("w", newline="", encoding="utf8") as sink:
            writer = DictWriter(sink, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    write(out / "COVERAGE_MATRIX.json", {"status": "PARTIAL",
          "counts": dict(Counter(row["scope_class"] + "/" + row["capture_state"] for row in rows_out)),
          "scopes": len(rows_out), "registered_active_boundaries": len(registry),
          "dynamic_observation_boundary": "FDA03 native hook evidence for selected implemented paths; inherited inventory and formal enumerations are separate.",
          "reachability_claims": "Availability computed inside the pinned operation set; undiscovered critical universe remains open."})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--output", type=Path, default=ROOT / "evidence")
    a = p.parse_args()
    directory = a.build / "failure-diagnosis-03"
    data = summarize(a.build, a.output, directory)
    static_register(a.build, a.output, directory / "baseline", data)
    print(json.dumps(data["cohort_count"]))
