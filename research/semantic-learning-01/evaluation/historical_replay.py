"""Codex, 2026-12-02. Label-free replay and independent scoring for exposed historical cases."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import json
import sys

from performance import SS02, deny_sockets, digest, input_options, make_engine, runtime_hashes


INPUT_SHA = "33dd57a2ac98d9ef5c034e3313a7195684abc165fb3260bea71e107f1058894a"
REFERENCE_SHA = "a04ed24391c679ce4b00e5de93a678e74457c6be3555df447d48499024446887"


def records(path):
    with path.open(encoding="utf-8-sig") as file:
        return [json.loads(row) for row in file if row.strip()]


def write(path, record):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(record, file, indent=2, ensure_ascii=False)
        file.write("\n")


def capture(args):
    input_sha = digest(args.input)
    inputs = records(args.input)
    if input_sha != INPUT_SHA or len(inputs) != 600 or any(len(row["turns"]) != 1 for row in inputs):
        raise ValueError("only the exact frozen 600-case exposed single-turn challenge is accepted")
    sockets = deny_sockets()
    engine = make_engine(args)
    initial_hashes = runtime_hashes()
    statuses = Counter()
    for name in ("parent", "overlay"):
        source = getattr(engine.sources, name)
        if source is not None and source.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RuntimeError("source database is not query-only")
    started = perf_counter()
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            for task in inputs:
                start = perf_counter()
                result = engine.parse(task["turns"][0], "b", 2048, diagnostic=True)
                elapsed = 1000 * (perf_counter() - start)
                trace = result["trace"]
                visible = result.get("interpretations", trace.get("pre_display", result["candidates"]))
                top = result.get("best") or (visible[0] if visible else None)
                branches = trace.get("branches", ())
                decision = result.get("decision", {})
                row = {
                    "status": result["status"], "graph": result.get("graph"), "top1": top["graph"] if top else None,
                    "result_score": top.get("score") if top else None, "margin": decision.get("margin"),
                    "accepted": decision.get("accepted", result["status"] == "RESOLVED"),
                    "search_limited": decision.get("search_limited", bool(trace.get("budget_exhausted"))),
                    "strict_proof": trace.get("strict_reference_status", result["status"]),
                    "elapsed_ms": elapsed, "retained": [item["graph"] for item in visible],
                    "candidates": [item["graph"] for item in result["candidates"]],
                    "generated": [item["graph"] for branch in branches for item in branch.get("root_before_beam", ())],
                    "trace": {"root_instrumented": any("root_before_beam" in b for b in branches)},
                }
                statuses[row["status"]] += 1
                file.write(json.dumps({"id": task["id"], "turns": [row]}, ensure_ascii=False,
                                      separators=(",", ":")) + "\n")
        last_hashes = runtime_hashes()
    finally:
        engine.sources.close()
    receipt = {"arm": args.arm, "route": "b", "budget": 2048, "cases": sum(statuses.values()),
               "statuses": statuses, "seconds": perf_counter() - started, "input_sha256": input_sha,
               "answer_sha256": digest(args.output), "socket_attempts": sockets, "query_only_assets": True,
               "weights_sha256": digest(args.weights) if args.arm in {"candidate", "weight-only"} else None,
               "ss02_weights_sha256": digest(SS02 / "solver02/weights.json"),
               "runtime_module_sha256": last_hashes,
               "changed_modules_during_run": [name for name in initial_hashes if initial_hashes[name] != last_hashes.get(name)]}
    write(args.output.with_suffix(".run.json"), receipt)
    print(json.dumps({"arm": args.arm, "statuses": statuses, "seconds": receipt["seconds"]}))


def score(args):
    sys.path.insert(0, str(SS02 / "evaluation"))
    from metrics import match, summarize

    if digest(args.reference) != REFERENCE_SHA:
        raise ValueError("historical reference hash mismatch")
    refs = {row["id"]: row for row in records(args.reference)}
    if len(refs) != 600:
        raise ValueError("exactly 600 distinct historical references required")
    old_report = json.loads((SS02 / "evidence/LEGACY17_FROZEN_A7.json").read_bytes())
    old_hashes = [row["old_case_id_sha256"] for row in old_report["observations"]]
    old_ids = {sha256(case.encode()).hexdigest(): case for case in refs if sha256(case.encode()).hexdigest() in old_hashes}
    if len(old_ids) != len(old_hashes) or len(old_ids) != 17:
        raise ValueError("unable to verify exact historical17 membership")
    arms, paired_rows = {}, {}
    for prediction in args.predictions:
        receipt = json.loads(prediction.with_suffix(".run.json").read_bytes())
        if receipt["input_sha256"] != INPUT_SHA or receipt["answer_sha256"] != digest(prediction):
            raise ValueError("historical prediction receipt mismatch")
        predictions = records(prediction)
        report = summarize(refs, predictions)
        outputs = {row["id"]: row["turns"][0] for row in predictions if row["id"] in old_ids.values()}
        outcomes = {}
        for row in predictions:
            observed, = row["turns"]
            target = refs[row["id"]]["reference"]["graph"]
            selected = ("accepted_correct" if match(target, observed["graph"]) else "accepted_wrong") if (
                observed["accepted"]) else "abstained"
            outcomes[row["id"]] = (match(target, observed["top1"]), selected)
        rows = []
        for key in old_hashes:
            identity = old_ids[key]
            observed = outputs[identity]
            target = refs[identity]["reference"]["graph"]
            accepted = observed["accepted"]
            correct = match(target, observed["graph"])
            rows.append({"old_case_id_sha256": key, "status": observed["status"],
                         "correct_top1": match(target, observed["top1"]),
                         "correct_generated": any(match(target, graph) for graph in observed["generated"]),
                         "correct_retained": any(match(target, graph) for graph in observed["retained"]),
                         "correct_accept": accepted and correct, "wrong_accept": accepted and not correct})
        report.pop("curve")  # The public result contains aggregates, plus the 17 already-published SHA identities.
        report["historical_17"] = {"cases": len(rows), "totals": {key: sum(row[key] for row in rows)
                                    for key in ("correct_top1", "correct_generated", "correct_retained",
                                                "correct_accept", "wrong_accept")}, "observations": rows}
        report["run"] = receipt
        if receipt["arm"] in arms:
            raise ValueError("duplicate historical arm")
        arms[receipt["arm"]] = report
        paired_rows[receipt["arm"]] = outcomes
    baseline = paired_rows.get("baseline", {})
    paired = {}
    for arm, outcomes in paired_rows.items():
        if arm == "baseline" or not baseline:
            continue
        top1, decision = Counter(), Counter()
        for case, (was_correct, old_decision) in baseline.items():
            is_correct, new_decision = outcomes[case]
            top1[f"{int(was_correct)}→{int(is_correct)}"] += 1
            decision[f"{old_decision}→{new_decision}"] += 1
        paired[arm] = {"forced_top1_correctness": top1, "acceptance_decision": decision}
    write(args.output, {"scope": "exposed SCVC02 legacy challenge, exact SS02 v1 projection; not a new holdout",
                        "reference_sha256": REFERENCE_SHA, "input_sha256": INPUT_SHA, "arms": arms,
                        "baseline_paired_transitions": paired})
    print(json.dumps({arm: report["population"] for arm, report in arms.items()}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("capture")
    input_options(run)
    run.add_argument("--input", required=True, type=Path)
    judge = sub.add_parser("score")
    judge.add_argument("--reference", required=True, type=Path)
    judge.add_argument("--output", required=True, type=Path)
    judge.add_argument("predictions", nargs="+", type=Path)
    arguments = parser.parse_args()
    (capture if arguments.action == "capture" else score)(arguments)
