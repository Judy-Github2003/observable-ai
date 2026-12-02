"""Codex, 2026-12-02. Same-input upstream intervention on authored Mandarin probes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter

from solver01.engine import SolverEngine
from solver02.construction import ConstructionAnalysis, attach_knowledge
from solver02.search import GradedAnalysis


POSITIVES = (
    ("later", "小王买了一本书，后来送给小李", ("args", 1), "sequence", "gift",
     {"agent": "小王", "theme": "书", "recipient": "小李"}),
    ("stated-actor", "小王买了书，后来小张把书送给小李", ("args", 1), "sequence", "gift",
     {"agent": "小张", "theme": "书", "recipient": "小李"}),
    ("later-variant", "小李买了苹果，过一会儿送给小王", ("args", 1), "sequence", "gift",
     {"agent": "小李", "theme": "苹果", "recipient": "小王"}),
    ("additive", "小王不仅买了书，而且把书给了小李", ("args", 1), "and", "give",
     {"agent": "小王", "theme": "书", "recipient": "小李"}),
    ("rectification", "不是小王买书，而是小李买书", ("args", 1), "contrast", "buy",
     {"agent": "小李", "theme": "书"}),
    ("relay", "小王把材料交给老师，老师转给学生", ("args", 1), "sequence", "give",
     {"agent": "老师", "theme": "材料", "recipient": "学生"}),
    ("perception", "小王看见小李拿着书", ("roles", "content"), None, "hold-in-hand",
     {"agent": "小李", "theme": "书"}),
    ("inherited", "小王买书，然后小李吃梨", ("args", 1), "sequence", "eat",
     {"agent": "小李", "theme": "梨"}),
)
NEGATIVES = (
    ("different-identity", "小王把书交给老师，小张转给学生", ("args", 1), "sequence", "give",
     {"agent": "小张", "theme": "书", "recipient": "学生"}),
    ("negated-antecedent", "小王没买书，后来送给小李", ("args", 1), "sequence", "gift",
     {"agent": "小王", "theme": "书", "recipient": "小李"}),
)


class ResearchProbe(SolverEngine):
    def __init__(self, analysis, *args, quiet=(), **kwargs):
        super().__init__(*args, **kwargs, disabled=("recovery", *quiet))
        self.analysis = analysis
        if analysis is ConstructionAnalysis:
            attach_knowledge(self)

    def _work(self, args, forest):
        return super()._work(args, forest) if self.analysis is None else self.analysis(*args, forest=forest)


class FixedCapacityProbe(ResearchProbe):
    def _capacity(self, beam, budget):
        return beam


def weight_intervention(options):
    """Observe weighted retention under the same intentionally narrow beam."""
    texts = ("小王买苹果", "我看苹果", "小王吃苹果", "小王吃书", "老师买书", "小王把苹果放进盒子",
             "小王把纸交给小李", "小李送给了小张书", "我买了电话", "我打电话", "我坐火车",
             "小王读书，接着小李吃苹果", "小王不买苹果", "先小王买书，再小李去学校", "苹果被小李拿走",
             "小王去银行", "我在银行", "小王看银行", "小李住学校", "苹果在盒子里")
    weights = ({"role": 1.8, "lexical": .8}, {"role": 0.0, "lexical": 6.0})
    arms = []
    for factors in weights:
        runtime = FixedCapacityProbe(GradedAnalysis, options.source, overlay=options.overlay,
                                     context_overlay=options.context_overlay)
        runtime.upstream_weights = factors
        retained = []
        for text in texts:
            result = runtime.parse(text, route="b", budget=512, beam=1, diagnostic=True)
            retained.append([row["graph"] for row in result["trace"]["pre_display"]])
        arms.append(retained)
        if runtime.sources:
            runtime.sources.close()
    cases = [{"text": text, "retained": [before, after]}
             for text, before, after in zip(texts, *arms) if before != after]
    return {"inputs": len(texts), "beam": 1, "budget": 512, "weights": weights,
            "changed": len(cases), "changed_cases": cases}


def target(graph, spec):
    case, _, path, operation, predicate, names = spec
    if graph.get("operator") != operation:
        return False
    if case == "rectification" and graph["args"][0].get("operator") != "negation":
        return False
    if case == "perception" and graph.get("predicate") != "see-event":
        return False
    try:
        for key in path:
            graph = graph[key]
    except (KeyError, IndexError, TypeError):
        return False
    return (graph.get("predicate") == predicate
            and {k: item.get("name") for k, item in graph.get("roles", {}).items()} == names)


def evaluate(outcome, spec):
    held = outcome["trace"]["pre_display"]
    before = outcome["trace"]["branches"][0].get("root_before_beam", [])
    return {"root": any(target(row["graph"], spec) for row in before),
            "retained": any(target(row["graph"], spec) for row in held),
            "top1": bool(held) and target(held[0]["graph"], spec),
            "status": outcome["status"], "usage": outcome["trace"]["used"],
            "retained_total": len(held)}


def compare(runtime, route):
    result = {}
    for spec in (*POSITIVES, *NEGATIVES):
        outcome = runtime.parse(spec[1], route=route, diagnostic=True)
        result[spec[0]] = evaluate(outcome, spec)
    positives = [result[row[0]] for row in POSITIVES]
    negatives = [result[row[0]] for row in NEGATIVES]
    trouble = runtime.parse("小王吃书", route=route, diagnostic=True)
    verdict = trouble["trace"]["pre_display"]
    result["selectional_conflict"] = {
        "retained_eat_hypotheses": sum(item["graph"].get("predicate") == "eat" for item in verdict),
        "strict_proof": trouble["trace"]["proof_status"],
    }
    return {"positives": {key: sum(row[key] for row in positives) for key in ("root", "retained", "top1")},
            "negative_hits": sum(row["retained"] for row in negatives), "details": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for label in ("source", "overlay", "context-overlay", "output"):
        cli.add_argument("--" + label, type=Path)
    args = cli.parse_args()
    controls = {"frozen": (None, ()), "weighted": (GradedAnalysis, ()),
                "hard-type-ablation": (GradedAnalysis, ("soft-role",)),
                "new-constructions": (ConstructionAnalysis, ()),
                "construction-ablation": (ConstructionAnalysis, ("new-construction",)),
                "propagation-ablation": (ConstructionAnalysis, ("propagation",)),
                "diversity-ablation": (ConstructionAnalysis, ("diverse-retention",))}
    network = Counter()

    def audit(event, _):
        if event.startswith("socket."):
            network[event] += 1
            raise RuntimeError("network is outside this offline probe")

    sys.addaudithook(audit)
    results = {}
    for arm, (analysis, disabled) in controls.items():
        runtime = ResearchProbe(analysis, args.source, overlay=args.overlay,
                                context_overlay=args.context_overlay, quiet=disabled)
        start = perf_counter()
        results[arm] = {route: compare(runtime, route) for route in ("a", "b")}
        results[arm]["wall_ms"] = (perf_counter() - start) * 1000
        if runtime.sources:
            runtime.sources.close()
    response = {"audited_socket_events": dict(network), "basis": "authored mechanism controls",
                "source_backed": args.source is not None, "route_ablation": results,
                "weight_intervention": weight_intervention(args)}
    data = json.dumps(response, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(data, encoding="utf-8")
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
