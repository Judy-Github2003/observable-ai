"""Codex, 2026-12-02. Label-separated contract replay against prior challenge.

Inputs and individual predictions remain in the private build directory.
Scores adopt the frozen SS02 answer rules. Run capture for each arm, then score
with the historical labels in a separate process.
"""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter
import hashlib
import json
import sys


ROOT = Path(__file__).resolve().parents[2]
for module in ("semantic-learning-01", "semantic-solver-02", "semantic-solver-01", "semantic-conversion-02"):
    sys.path.insert(0, str(ROOT / module))


def records(path):
    with Path(path).open(encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def digest(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def capture(args):
    from sl01.contracts import PREFIX, configure_contracts
    from solver02.engine import GradedEngine

    events = []

    def audit(event, _):
        if event.startswith("socket."):
            events.append(event)
            raise RuntimeError("offline contract probe: socket access denied")

    sys.addaudithook(audit)
    engine = GradedEngine(args.source, overlay=args.overlay, context_overlay=args.context_overlay,
                          disabled=tuple(args.disable))
    if args.contracts:
        configure_contracts(engine)
    stats = Counter()
    start = perf_counter()
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            for row in records(args.inputs):
                turns = []
                session = engine.session(args.route)
                for raw in row["turns"]:
                    result = session.turn(raw)
                    state = result["state"]
                    query = result["trace"]["memory"]["question"]
                    stats["turns"] += 1
                    stats["verified_world_writes"] += state["verified_world_write"]
                    stats["external_actions"] += state["external_action"]
                    turns.append({
                        "answer": result["answer"],
                        "answer_status": state["answer_status"],
                        "answer_alternatives": query["alternatives"] if query["status"] == "AMBIGUOUS" else None,
                        "question_retained": any(c["graph"].get("operator") == "question"
                                                 for c in result["interpretations"]),
                        "question_top": result.get("best") is not None and
                        result["best"]["graph"].get("operator") == "question",
                        "contract_refs": sorted({ref for c in result["interpretations"] for ref in c["evidence"]
                                                 if ref.startswith(PREFIX)}),
                    })
                file.write(json.dumps({"id": row["id"], "turns": turns}, ensure_ascii=False) + "\n")
    finally:
        if engine.sources:
            engine.sources.close()
    args.output.with_suffix(".receipt.json").write_text(json.dumps({
        "inputs_sha256": digest(args.inputs), "answers_sha256": digest(args.output),
        "contracts": args.contracts, "disabled": args.disable, "route": args.route,
        "scope": "source-backed replay with Python socket audit",
        "socket_attempts": events, "elapsed_seconds": perf_counter() - start, **stats,
    }, indent=2) + "\n", encoding="utf-8")


def score(args):
    # Import the frozen answer scorer only in the separate evaluator process.
    sys.path.insert(0, str(ROOT / "semantic-solver-02" / "evaluation"))
    sys.path.insert(0, str(ROOT / "semantic-conversion-01" / "benchmark"))
    from score_frozen import answer_result
    from score import fold

    references = {row["id"]: row for row in records(args.references)}
    reports = {}
    for arm in args.answer_files:
        by_task = defaultdict(Counter)
        trials = Counter()
        predictions = records(arm)
        if len(predictions) != len(references) or {row["id"] for row in predictions} != set(references):
            raise ValueError("predictions must cover every historical input exactly once")
        for row in predictions:
            expected = references[row["id"]]
            for trial, observed in zip(expected["reference"]["turns"], row["turns"], strict=True):
                rule = trial.get("answer")
                if not rule:
                    continue
                mode = rule["mode"]
                answer = observed["answer"]
                if answer is None and mode == "unknown_or_alternatives":
                    answer = observed["answer_alternatives"]
                status, correct = answer_result(rule, answer, fold)
                for group in (mode, mode + ":" + expected["group"]):
                    by_task[group].update(total=1, correct=int(correct), question_retained=observed["question_retained"],
                                          question_top=observed["question_top"])
                    by_task[group][status] += 1
                trials.update(observed["contract_refs"])
        receipt = json.loads(arm.with_suffix(".receipt.json").read_text(encoding="utf-8"))
        if receipt["answers_sha256"] != digest(arm):
            raise ValueError("raw predictions differ from their capture receipt")
        reports[arm.stem] = {"answers": by_task, "query_contract_occurrences": trials, "run": receipt}
    if len({report["run"]["inputs_sha256"] for report in reports.values()}) != 1:
        raise ValueError("every arm must use the same hashed inputs")
    args.output.write_text(json.dumps({
        "benchmark": "historical SS02, previously exposed and evaluated, never a new holdout",
        "reference_sha256": digest(args.references), "arms": reports,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="command")
    run = sub.add_parser("capture")
    for name in ("inputs", "output", "source", "overlay", "context-overlay"):
        run.add_argument("--" + name, type=Path, required=True)
    run.add_argument("--contracts", action="store_true")
    run.add_argument("--disable", action="append", default=[])
    run.add_argument("--route", choices=("a", "b", "joint"), default="b")
    evaluate = sub.add_parser("score")
    evaluate.add_argument("--references", required=True, type=Path)
    evaluate.add_argument("--output", required=True, type=Path)
    evaluate.add_argument("answer_files", nargs="+", type=Path)
    arguments = parser.parse_args()
    (capture if arguments.command == "capture" else score)(arguments)
