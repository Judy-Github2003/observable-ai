"""Codex, 2026-12-02. Replay exposed SS02 and SS01 snapshots under frozen W1."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import perf_counter
import json
import sys
import unicodedata

from historical_replay import records, write
from performance import ROOT, SS02, deny_sockets, digest, input_options, make_engine, runtime_hashes


COHORTS = {
    "ss02": ("52a7b6c26ec7b1840e0ab46216ffbd5ce4bfdcbee084a58dd62bdd2c599bdcce",
             "88560fec89f1f8eb9acd0bccbd56c416ca4de7755b08efa159f3b013ccc656d3", 810, 1118),
    "ss01": ("2db30d2d1ec62bdd67c51bffad98d52952f13daf3753f03f16e969d6ebd93e61",
             "a4d8d7e3de5dae8e965fe36d0dc14554d0ec403c1bb1403cca0b27a7f6d399d4", 687, 745),
}


def capture(args):
    expected_sha, _, cases, turns = COHORTS[args.cohort]
    inputs = records(args.input)
    if digest(args.input) != expected_sha or len(inputs) != cases or sum(len(r["turns"]) for r in inputs) != turns:
        raise ValueError("historical input snapshot mismatch")
    sockets = deny_sockets()
    engine = make_engine(args)
    for db in (engine.sources.parent, engine.sources.overlay):
        if db is not None and db.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RuntimeError("historical source database must be query-only")
    counters = Counter()
    started = perf_counter()
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            for task in inputs:
                session = engine.session("b", 2048) if len(task["turns"]) > 1 else None
                rows = []
                for text in task["turns"]:
                    begin = perf_counter()
                    result = session.turn(text) if session else engine.parse(text, "b", 2048, diagnostic=True)
                    elapsed = 1000 * (perf_counter() - begin)
                    trace = result["trace"]
                    retained = result["interpretations"]
                    best = result.get("best") or (retained[0] if retained else None)
                    decision = result.get("decision", {})
                    state = result.get("state", {})
                    branches = trace.get("branches", ())
                    step = {
                        "status": result["status"], "elapsed_ms": elapsed, "graph": result.get("graph"),
                        "top1": best["graph"] if best else None, "result_score": best.get("score") if best else None,
                        "retained": [item["graph"] for item in retained],
                        "candidates": [item["graph"] for item in result["candidates"]],
                        "generated": [item["graph"] for branch in branches for item in branch.get("root_before_beam", ())],
                        "search_limited": decision.get("search_limited", bool(trace.get("budget_exhausted"))),
                        "strict_proof": trace.get("strict_reference_status", result["status"]),
                        "margin": decision.get("margin"), "accepted": decision.get("accepted", False),
                        "answer": result.get("answer"), "state": state,
                        "trace": {"root_instrumented": any("root_before_beam" in b for b in branches),
                                  "memory": trace.get("memory", {})},
                    }
                    counters[step["status"]] += 1
                    rows.append(step)
                file.write(json.dumps({"id": task["id"], "turns": rows}, ensure_ascii=False,
                                      separators=(",", ":")) + "\n")
    finally:
        engine.sources.close()
    write(args.output.with_suffix(".run.json"), {
        "arm": args.arm, "route": "b", "budget": 2048, "cases": cases, "turns": turns,
        "capture_seconds": perf_counter() - started, "input_sha256": expected_sha,
        "answer_sha256": digest(args.output), "weights_sha256": digest(args.weights) if args.weights else None,
        "socket_attempts": sockets, "query_only_assets": True,
        "statuses": counters, "runtime_module_sha256": runtime_hashes(),
    })


def score(args):
    sys.path.insert(0, str(SS02 / "evaluation"))
    sys.path.insert(0, str(ROOT / "semantic-conversion-01/benchmark"))
    import score as old_score
    from freeze import fold
    import memory_probes
    import metrics
    import score_frozen

    expected_sha, reference_sha, cases, _ = COHORTS[args.cohort]
    if digest(args.input) != expected_sha or digest(args.reference) != reference_sha:
        raise ValueError("historical score input/reference hash mismatch")
    inputs = {row["id"]: row for row in records(args.input)}
    refs = {row["id"]: row for row in records(args.reference)}
    if len(inputs) != cases or inputs.keys() != refs.keys():
        raise ValueError("historical reference membership mismatch")
    previous_name = {"ss02": "SEALED_RESULT_AGGREGATE_FINAL.json", "ss01": "FINAL_old745_A7.json"}[args.cohort]
    previous_path = SS02 / "evidence" / previous_name
    previous = json.loads(previous_path.read_bytes())
    if args.cohort == "ss02":
        previous = previous["arms"]["hybrid"]
    else:
        memory_path = SS02 / "evidence/R06_MEMORY_FROZEN_WEIGHTS.json"
        prior_memory = json.loads(memory_path.read_bytes())
        if prior_memory["historical_input_sha256"] != expected_sha or prior_memory["historical_reference_sha256"] != reference_sha:
            raise ValueError("SS01 historical39 receipt mismatch")
        previous = {**previous, "literal_historical_39": prior_memory["arms"]["SS02_HYBRID"]["historical_dialogue"],
                    "memory_receipt_sha256": digest(memory_path)}
    receipt = json.loads(args.prediction.with_suffix(".run.json").read_bytes())
    if receipt["input_sha256"] != expected_sha or receipt["answer_sha256"] != digest(args.prediction):
        raise ValueError("historical answer receipt hash mismatch")
    predictions = records(args.prediction)
    if len(predictions) != cases or {row["id"] for row in predictions} != refs.keys():
        raise ValueError("historical predictions have different membership")
    if args.cohort == "ss02":
        score_frozen.UNKNOWN_CLEAN = {fold(value) for value in score_frozen.UNKNOWN}
        candidate, _ = score_frozen.score_arm(inputs, refs, predictions, old_score, fold)
        if candidate["population"]["strict_turns"] != previous["population"]["strict_turns"]:
            raise ValueError("SS02 strict comparability count differs")
    else:
        candidate = metrics.summarize(refs, predictions)
        candidate.pop("curve")
        actual = {row["id"]: row["turns"] for row in predictions if len(inputs[row["id"]]["turns"]) > 1}
        labels = {identity: refs[identity]["reference"]["turns"] for identity in actual}
        candidate["literal_historical_39"] = memory_probes.measure(actual, labels)
        if candidate["literal_historical_39"]["questions"] != 39:
            raise ValueError("historical39 questions are not exactly aligned")
    # Retain comparable aggregates and provenance without releasing answer rows.
    comparative = {"population": previous["population"], "published_report_sha256": digest(previous_path)}
    for prop in ("literal_historical_39", "memory_receipt_sha256", "answers_sha256", "hashes"):
        if prop in previous:
            comparative[prop] = previous[prop]
    write(args.output, {"scope": "previously exposed historical snapshot", "cohort": args.cohort,
                        "historical_inputs_sha256": expected_sha, "historical_reference_sha256": reference_sha,
                        "SS02_frozen": comparative, "SL01_W1_and_contracts": candidate, "receipt": receipt})
    print(json.dumps({"cohort": args.cohort, "population": candidate["population"],
                      "literal_historical_39": candidate.get("literal_historical_39")}))


def diagnose_39(args):
    input_sha, reference_sha, _, _ = COHORTS["ss01"]
    prior = json.loads((SS02 / "evidence/R06_MEMORY_FROZEN_WEIGHTS.json").read_bytes())
    baseline_sha = digest(args.baseline_prediction)
    current_sha = digest(args.prediction)
    receipt = json.loads(args.prediction.with_suffix(".run.json").read_bytes())
    if (digest(args.input) != input_sha or digest(args.reference) != reference_sha
            or prior["prediction_sha256"] != baseline_sha or receipt["answer_sha256"] != current_sha
            or receipt["input_sha256"] != input_sha):
        raise ValueError("historical39 diagnostic input or prediction custody mismatch")
    baseline = json.loads(args.baseline_prediction.read_bytes())["SS02_HYBRID"]
    inputs = {row["id"]: row["turns"] for row in records(args.input) if row["id"] in baseline}
    refs = {row["id"]: row["reference"]["turns"] for row in records(args.reference) if row["id"] in baseline}
    current = {row["id"]: row["turns"] for row in records(args.prediction) if row["id"] in baseline}
    if len(baseline) != 39 or not baseline.keys() == inputs.keys() == refs.keys() == current.keys():
        raise ValueError("historical39 dialogue membership mismatch")

    def surface(value):
        return "".join(ch for ch in unicodedata.normalize("NFKC", value or "") if ch.isalnum())

    def outcome(answer, wanted):
        return "correct" if answer in wanted else "unknown" if answer is None else "wrong"

    transitions, diagnoses, statuses = Counter(), Counter(), Counter()
    for identity, steps in current.items():
        for index, (old, actual, expected) in enumerate(zip(baseline[identity], steps, refs[identity], strict=True)):
            if "answer" not in expected:
                continue
            gold = expected["answer"]
            gold = gold if isinstance(gold, list) else [gold]
            answer = actual["answer"]
            now = outcome(answer, gold)
            transitions[f"{outcome(old['answer'], gold)}→{now}"] += 1
            if now != "wrong" or index == 0:
                continue
            statuses[actual["state"]["answer_status"]] += 1
            normalized = surface(answer)
            gold_terms = [surface(item) for item in gold if item]
            if not any(term in normalized or normalized in term for term in gold_terms):
                diagnoses["no_normalized_surface_overlap"] += 1
            repair = inputs[identity][index - 1]
            if "说错了" in repair and "其实" in repair:
                diagnoses["explicit_repair_cues_in_preceding_turn"] += 1
            state = steps[index - 1]["state"]
            if state["revision_after"] == state["revision_before"]:
                diagnoses["unchanged_revision_in_preceding_turn"] += 1
            supports = [item["support"] for item in actual["trace"]["memory"]["question"]["hypotheses"]
                        if answer in item["values"]]
            if supports and all(chain and all(link["turn"] == "turn-000001" for link in chain)
                                for chain in supports):
                diagnoses["all_answer_support_from_first_turn"] += 1
    if transitions.total() != 39:
        raise ValueError("historical39 question alignment mismatch")
    write(args.output, {"scope": "SS01 exposed historical39, diagnostic by case-paired frozen receipts",
                        "input_sha256": input_sha, "reference_sha256": reference_sha,
                        "baseline_predictions_sha256": baseline_sha, "candidate_predictions_sha256": current_sha,
                        "literal_transition_counts": transitions, "wrong_answer_statuses": statuses,
                        "wrong_answer_diagnostics": diagnoses})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="step", required=True)
    run = subs.add_parser("capture")
    input_options(run)
    judge = subs.add_parser("score")
    for arg in ("reference", "prediction", "output"):
        judge.add_argument("--" + arg, required=True, type=Path)
    for command in (run, judge):
        command.add_argument("--input", required=True, type=Path)
        command.add_argument("--cohort", required=True, choices=COHORTS)
    diagnostic = subs.add_parser("diagnose39")
    for arg in ("input", "reference", "baseline-prediction", "prediction", "output"):
        diagnostic.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    {"capture": capture, "score": score, "diagnose39": diagnose_39}[args.step](args)
