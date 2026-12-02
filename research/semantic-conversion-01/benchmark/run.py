"""Run student arms using only text input and write label-free answer data.

Codex, 2026-12-02. This entrypoint intentionally accepts no scorer or gold path.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter


def items(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def summarize_trace(trace):
    spans, anchors, reasons, nominal, evidence = set(), set(), Counter(), [], set()
    diagnostics = {}
    for branch in trace.get("branches", ()):
        reasons.update(branch.get("rejections", {}))
        diagnostics[branch["route"]] = branch.get("operations", {})
        for node in branch.get("trace", ()):
            span = node.get("span")
            if span:
                spans.add(tuple(span))
            if node.get("stage") == "predicate_anchor" and span:
                anchors.add((span[0], span[1], node.get("frame")))
            if node.get("stage") == "nominal" and span:
                nominal.extend((span, form, proof) for form, proof in
                               zip(node.get("forms", ()), node.get("evidence", ())))
            if node.get("stage") == "bound":
                evidence.update(node.get("evidence", ()))
    return {k: trace.get(k) for k in ("reason", "used", "budget_exhausted", "elapsed_ms")} | {
        "spans": sorted(spans), "anchors": sorted(anchors), "rejections": dict(reasons),
        "nominals": nominal[:80], "preselection_evidence": sorted(evidence), "operations": diagnostics}


def result_record(result, elapsed, realize):
    graph = result.get("graph")
    candidate = result.get("candidates", [])
    return {
        "status": result.get("status", "ERROR"), "graph": graph, "answer": result.get("answer"),
        "state": result.get("state"), "elapsed_ms": elapsed,
        "lexical_views": result.get("lexical_views", []),
        "expression": realize(graph) if (graph and realize) else None,
        "candidates": [{"graph": item["graph"], "routes": item.get("routes"),
                        "construction": item.get("construction"), "evidence": item.get("evidence", [])}
                       for item in candidate if "graph" in item],
        "trace": summarize_trace(result.get("trace") or {}),
    }


def run(module, source_path, input_path, output_path, arm, budget, *, disabled=(), overlay=None, start=0,
        count=None, trace=True):
    sys.path.insert(0, str(module))
    from scv2.engine import Engine
    try:
        from scv2.realization import realize
    except ImportError:
        realize = None
    engine = Engine(source_path=source_path, disabled=disabled, overlay=overlay)
    counts = Counter()
    began = perf_counter()
    with output_path.open("x", encoding="utf-8", newline="\n") as handle:
        for index, sample in enumerate(items(input_path)):
            if index < start:
                continue
            if count is not None and index >= start + count:
                break
            text_turns = sample["turns"]
            if sample["group"] == "dialogue_sessions":
                session = engine.session(arm, budget)
                parse = lambda text: session.turn(text, trace=trace)
            else:
                parse = lambda text: engine.parse(text, route=arm, budget=budget, trace=trace)
            responses = []
            for text in text_turns:
                started = perf_counter()
                result = parse(text)
                elapsed = round((perf_counter() - started) * 1000, 6)
                responses.append(result_record(result, elapsed, realize))
                counts[result["status"]] += 1
            handle.write(json.dumps({"id": sample["id"], "arm": arm, "turns": responses},
                                    ensure_ascii=False, separators=(",", ":")) + "\n")
    return {"arm": arm, "budget": budget, "disabled": disabled, "statuses": dict(counts),
            "seconds": round(perf_counter() - began, 3), "student_runtime_models": 0}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--module", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--source", type=Path)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arm", choices=("a", "b", "joint"), required=True)
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--disable", nargs="*", default=[])
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int)
    parser.add_argument("--no-trace", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.module, args.source, args.input, args.output, args.arm, args.budget,
                         disabled=args.disable, overlay=args.overlay, start=args.start, count=args.count, trace=not args.no_trace),
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
