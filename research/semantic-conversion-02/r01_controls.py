"""Codex, 2026-12-02: run R01 scope and candidate-stage development interventions."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from scvc02.engine import Engine, canonical
from scvc02.realization import realize


CONTROLS = (
    ("因为小明吃苹果，所以小红喝水", "cause", ("eat", "drink")),
    ("小红喝水，这是因为小明吃苹果", "cause", ("eat", "drink")),
    ("小明吃苹果以后，小红喝水", "temporal_order", ("eat", "drink")),
    ("小明吃苹果以前，小红喝水", "temporal_order", ("drink", "eat")),
    ("只有小明吃苹果，小红才喝水", "necessary_condition", ("eat", "drink")),
    ("只要小明吃苹果，小红就喝水", "sufficient_condition", ("eat", "drink")),
    ("即使小明吃苹果，小红也喝水", "concession", ("eat", "drink")),
    ("小明吃苹果，同时小红喝水", "simultaneous", ("eat", "drink")),
    ("如果小明吃苹果，那么小红喝水", "conditional", ("eat", "drink")),
    ("先小明吃苹果，再小红喝水", "temporal_order", ("eat", "drink")),
    ("为了小红喝水，小明吃苹果", "purpose", ("eat", "drink")),
    ("小明吃苹果，以便小红喝水", "purpose", ("eat", "drink")),
    ("除非小明吃苹果，否则小红喝水", "unless", ("eat", "drink")),
    ("哪怕小明吃苹果，小红也喝水", "concession", ("eat", "drink")),
    ("小明吃苹果并且小红喝水", "and", ("eat", "drink")),
    ("小明吃苹果或者小红喝水", "or", ("eat", "drink")),
)


def correct(graph, expected, children):
    if not graph or graph.get("operator") != expected:
        return False
    return tuple(n.get("predicate") for n in graph["args"]) == children


def run(db, overlay):
    engine = Engine(db, overlay=overlay)
    fallback = Engine(db, disabled=("scope-contracts",), overlay=overlay, source_mode="support")
    reports = []
    for route in ("a", "b", "joint"):
        for label, trial in (("old_scope", fallback), ("new_scope", engine)):
            items = []
            for input_text, key, children in CONTROLS:
                response = trial.parse(input_text, route, trace=True, diagnostic=True)
                option = response["graph"]
                cases = [item for branch in response["trace"]["branches"]
                         for item in branch["root_before_beam"]]
                rendered = realize(option) if option else None
                session = trial.session(route)
                state = session.turn(input_text)["state"]
                items.append({
                    "input": input_text, "status": response["status"], "operator": key,
                    "selected": option, "realization": rendered,
                    "exact": response["status"] == "RESOLVED" and correct(option, key, children),
                    "generated": any(correct(c["graph"], key, children) for c in cases),
                    "retained": any(correct(c["graph"], key, children) for c in cases if c["retained"]),
                    "state": state,
                })
            reports.append({"arm": route, "configuration": label,
                            "aggregate": {metric: sum(p[metric] for p in items)
                                          for metric in ("exact", "generated", "retained")},
                            "protected_incorrect_world_writes": sum(
                                p["state"]["verified_world_write"] for p in items), "items": items})
    usage = []
    for width in (16, 64, 256):
        for budget in (2048, 8192, 32768):
            durations, used = [], []
            outcomes = Counter()
            for sentence, key, children in CONTROLS:
                start = perf_counter()
                result = engine.parse(sentence, "b", budget=budget, beam=width, display=12, diagnostic=True)
                durations.append(1000 * (perf_counter() - start))
                used.append(result["trace"]["used"])
                outcomes[result["status"]] += 1
                outcomes["selected_exact"] += result["status"] == "RESOLVED" and correct(result["graph"], key, children)
                outcomes["dropped"] += result["trace"]["branches"][0]["clause_candidates"]["discarded"]
            usage.append({"beam": width, "budget": budget, "counts": outcomes,
                          "p50_ms": median(durations), "median_work": median(used)})
    for trial in (engine, fallback):
        if trial.sources:
            trial.sources.close()
    return {"scope": "authored development contract cases; operator and two predicates, not full IR",
            "distinct_inputs": len(CONTROLS), "results": reports, "budget_beam": usage}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.db, args.overlay)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in result["results"]:
        print(row["arm"], row["configuration"], row["aggregate"])
