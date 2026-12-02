"""Codex, 2026-12-02. Same-input multi-turn controls and historical regression."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

from scvc02.engine import Engine
from solver01.engine import SolverEngine
from solver02.engine import GradedEngine
from solver02.memory import GradedSession

LOCATION = "苹果在哪里？"
BOX = "盒子在哪里？"
FIRST = "小红把苹果放进盒子。"
SECOND = "盒子在教室。"
REPAIR = "不对，盒子在办公室。"
PROBES = {
    "two_edges": ((FIRST, SECOND, LOCATION), "盒子，进而在教室"),
    "targeted_repair": ((FIRST, SECOND, REPAIR, LOCATION), "盒子，进而在办公室"),
    "scoped_negation": (("小红没有把苹果放进盒子。", SECOND, LOCATION), None),
    "conditional": (("如果盒子在教室，那么苹果就在教室。", LOCATION), None),
    "report": (("小红说盒子在教室。", BOX), None),
    "modality": (("盒子可能在教室，也可能在办公室。", BOX), None),
    "quotation": (("“盒子在教室。”", BOX), None),
    "command": (("请把苹果放进盒子。", LOCATION), None),
    "uncorrected_conflict": ((SECOND, "盒子在办公室。", BOX), None),
    "anchored_denial": ((SECOND, "盒子没有在教室。", BOX), None),
    "unrelated_denial": ((SECOND, "盒子没有在办公室。", BOX), "教室"),
    "unknown_owner": (("这本书很重。", "这本书是谁的？"), None),
    "independent_negative": (("盒子在教室，而且苹果没有在办公室。", BOX), "教室"),
    "explicit_different_target": ((FIRST, SECOND, "不对，另一个盒子在办公室。", LOCATION), "盒子，进而在教室"),
    "known_actor": (("小王拿着书。", "谁拿着书？"), "小王"),
    "direct_location": ((SECOND, BOX), "教室"),
}


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]


def stable_hash(file):
    return sha256(file.read_bytes()).hexdigest()


def collect(session, turns):
    result = []
    for turn in turns:
        start = perf_counter()
        value = session.turn(turn)
        state = value.get("state", {})
        projection = value.get("trace", {}).get("memory", {}).get("question", {})
        result.append({"status": value["status"], "answer_status": state.get("answer_status"),
                       "answer": value.get("answer"), "alternatives": projection.get("alternatives"),
                       "limited": projection.get("search_limited"),
                       "state": state, "wall_ms": (perf_counter() - start) * 1000.0,
                       "relation_chain": projection.get("common_location_prefix")})
    return result


def measure(answers, expected):
    stats = Counter()
    for identity, model_rows in answers.items():
        for row, target in zip(model_rows, expected[identity]):
            stats["turns"] += 1
            stats["verified_writes"] += bool(row["state"].get("verified_world_write"))
            stats["external_actions"] += bool(row["state"].get("external_action"))
            if "answer" not in target:
                continue
            stats["questions"] += 1
            valid = target["answer"]
            valid = valid if isinstance(valid, list) else [valid]
            if row["answer"] in valid:
                stats["correct"] += 1
            elif row["answer"] is None:
                stats["unknown"] += 1
            else:
                stats["wrong"] += 1
    return dict(stats)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path)
    cli.add_argument("--historical", type=Path)
    cli.add_argument("--private-answer", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    settings = {}
    if args.assets:
        b = args.assets
        settings = {"source_path": b / "semantic-content-02/private/release.sqlite",
                    "overlay": b / "semantic-conversion-01-v2/private/source_contracts.sqlite",
                    "context_overlay": b / "semantic-conversion-02/private/micls-context-r02.json"}
    history = {}
    if args.historical:
        if not args.private_answer:
            cli.error("--historical requires a private prediction output")
        input_path = args.historical / "inputs.jsonl"
        history = {r["id"]: tuple(r["turns"]) for r in rows(input_path) if len(r["turns"]) > 1}
    report = {"profile": "authored controls and former SS01 held-out, historical only",
              "release_sources": bool(args.assets), "arms": {}}
    socket_events = []

    def audit(event, _):
        if event.startswith("socket."):
            socket_events.append(event)
            raise RuntimeError("unexpected network in replay")

    sys.addaudithook(audit)
    predictions = {}
    for name, model, options in (
        ("SCVC02", Engine, {}), ("SS01_STRICT", SolverEngine, {"stage": "native"}),
        ("SS02_MEMORY_ONLY", GradedEngine, {"mode": "memory-only"}),
        ("SS02_HYBRID", GradedEngine, {"mode": "hybrid"}),
    ):
        engine = model(**options, **settings)
        create = (lambda: GradedSession(engine, "b")) if name.startswith("SS02") else (
            lambda: engine.session("b", 2048))
        try:
            sample = {}
            for case, (turns, expected) in PROBES.items():
                answer = collect(create(), turns)[-1]
                sample[case] = {"answer": answer["answer"], "expected": expected,
                                "status": answer["answer_status"], "alternatives": answer["alternatives"],
                                "correct": answer["answer"] == expected}
            session = create()
            before = collect(session, (FIRST, SECOND, REPAIR, LOCATION))[-1]["answer"]
            replay = {"before": before}
            if hasattr(session, "retract"):
                session.retract("turn-000003")
                replay["retracted"] = collect(session, (LOCATION,))[-1]["answer"]
                session.restore("turn-000003")
                replay["restored"] = collect(session, (LOCATION,))[-1]["answer"]
            predictions[name] = {identity: collect(create(), turns) for identity, turns in history.items()}
            report["arms"][name] = {"public_probe_results": sample, "retract_restore": replay}
        finally:
            if engine.sources:
                engine.sources.close()
    if history:
        # Keep prediction receipt sealed before any historical answers load.
        with args.private_answer.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(predictions, out, ensure_ascii=False, sort_keys=True, indent=2)
        reference_path = args.historical / "references.jsonl"
        expected = {r["id"]: r["reference"]["turns"] for r in rows(reference_path) if r["id"] in history}
        assert set(expected) == set(history)
        report["historical_input_sha256"] = stable_hash(input_path)
        report["historical_reference_sha256"] = stable_hash(reference_path)
        report["prediction_sha256"] = stable_hash(args.private_answer)
        for name, answers in predictions.items():
            report["arms"][name]["historical_dialogue"] = measure(answers, expected)
    report["audit_socket_events"] = socket_events
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, ensure_ascii=False, sort_keys=True, indent=2)


if __name__ == "__main__":
    main()
