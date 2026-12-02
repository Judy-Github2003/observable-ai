"""Codex, 2026-12-02. Original graph projection plus separate graded uses."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from json import dumps
from pathlib import Path
import sys

from replay import ROOT, digest, records

sys.path.insert(0, str(ROOT / "semantic-conversion-01" / "benchmark"))
from score import full, normalize_operator


def match(gold, actual):
    if not isinstance(gold, dict) or not isinstance(actual, dict):
        return False
    if "operator" in gold:
        want = gold["args"]
        have = actual.get("args", ())
        return (normalize_operator(actual.get("operator")) == normalize_operator(gold["operator"])
                and len(want) == len(have) and all(match(a, b) for a, b in zip(want, have)))
    if "predicate" in gold:
        return full(gold, actual)
    return "name" in gold and gold["name"] == actual.get("name")


def observations(gold):
    if "turns" in gold:
        return gold["turns"]
    if "graph" in gold or "status" in gold:
        return [gold]
    return None


def risk_curve(graded):
    ordered = sorted(graded, key=lambda x: (-x[0], -x[1], x[2]))
    curve = []
    correct = 0
    for i, (_score, _margin, _seq, exact) in enumerate(ordered, 1):
        correct += exact
        curve.append({"predictions":i, "correct":correct, "wrong":i-correct,
                      "precision":correct/i, "risk":(i-correct)/i})
    return curve


def summarize(refs, answers):
    groups = defaultdict(Counter)
    diagnostics = Counter()
    timings = []
    graded = []
    membership = set()
    for row in answers:
        ident = row["id"]
        if ident in membership or ident not in refs:
            raise ValueError("prediction/reference mismatch")
        membership.add(ident)
        reference = refs[ident]
        gold = observations(reference["reference"])
        arm = groups[reference["group"]]
        arm["cases"] += 1
        if gold and len(gold) != len(row["turns"]):
            raise ValueError(f"incompatible turn-aligned reference {ident}")
        results = row["turns"]
        for index, result in enumerate(results):
            timings.append(result["elapsed_ms"])
            arm["turns"] += 1
            arm["status_" + result["status"]] += 1
            state = result.get("state") or {}
            if state:
                arm["verified_world_writes"] += bool(state.get("verified_world_write"))
                arm["external_actions"] += bool(state.get("external_action"))
            arm["search_limited"] += bool(result.get("search_limited"))
            for step in result.get("trace", {}).get("graded", ()):
                diagnostics.update(step)
            if not gold:
                continue
            target = gold[index]
            if "graph" in target:
                graph = target["graph"]
                arm["graph_units"] += 1
                if result.get("top1") is not None:
                    exact_top = match(graph, result["top1"])
                    arm["has_top1"] += 1
                    arm["exact_top1"] += exact_top
                    score = result.get("result_score")
                    if score is not None:
                        graded.append((float(score), float(result.get("margin") or 0), len(graded), exact_top))
                else:
                    arm["missing_top1"] += 1
                if result.get("accepted"):
                    correct = match(graph, result.get("graph"))
                    arm["accepted_correct"] += correct
                    arm["accepted_wrong"] += not correct
                else:
                    arm["abstained"] += 1
                if result.get("strict_proof") == "RESOLVED":
                    arm["strict_count"] += 1
                if result.get("retained") is not None:
                    arm["oracle_seen"] += any(match(graph, got) for got in result["retained"])
                    arm["top12_seen"] += any(match(graph, got) for got in result.get("candidates", ()))
                if result.get("trace", {}).get("root_instrumented"):
                    arm["root_observed"] += 1
                    arm["root_seen"] += any(match(graph, got) for got in result.get("generated", ()))
            if "answer" in target:
                arm["answer_units"] += 1
                expected = target["answer"] if isinstance(target["answer"], list) else [target["answer"]]
                observed = result.get("answer")
                arm["answers_correct"] += observed in expected
                arm["answers_wrong"] += observed is not None and observed not in expected
                arm["answers_unknown"] += observed is None and None not in expected
    if membership != set(refs):
        raise ValueError("missing prediction rows")
    aggregate = Counter()
    for totals in groups.values():
        aggregate.update(totals)
    timings.sort()
    coverage = risk_curve(graded)
    return {"population": aggregate, "by_group": groups, "search_work": diagnostics,
            "latency_ms": {str(k):timings[min(len(timings)-1,int(k*len(timings)))] for k in (.5,.95,.99)},
            "curve": coverage}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("reference","answers","output"):
        p.add_argument("--"+name,type=Path,required=True)
    args = p.parse_args()
    data = summarize({r["id"]:r for r in records(args.reference)}, records(args.answers))
    data["hashes"] = {"reference":digest(args.reference),"answers":digest(args.answers)}
    args.output.write_text(dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
