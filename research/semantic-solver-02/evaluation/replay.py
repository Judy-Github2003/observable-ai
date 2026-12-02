"""Codex, 2026-12-02. Label-free graded solver execution and candidate capture."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from json import dumps, loads
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
for path in (ROOT / "semantic-conversion-02", ROOT / "semantic-solver-01", HERE.parents[1]):
    sys.path.insert(0, str(path))


def records(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield loads(line)


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def run(args):
    audit = Counter()

    def no_network(event, _):
        if event.startswith("socket."):
            audit[event] += 1
            raise RuntimeError(f"Research replay denies {event}")

    sys.addaudithook(no_network)
    from scvc02.engine import Engine
    from solver01.engine import SolverEngine
    from solver02.engine import GradedEngine
    opts = {"source_path": args.source, "overlay": args.overlay,
            "context_overlay": args.context_overlay, "disabled": args.disable}
    weights = loads(args.weights.read_bytes()) if args.weights else {}
    engine = (Engine(**opts) if args.arm == "baseline" else SolverEngine(**opts) if args.arm == "strict"
              else GradedEngine(**opts, **weights, mode=args.arm))
    start = perf_counter()
    counts = Counter()
    work = Counter()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        for case in records(args.input):
            multi = len(case["turns"]) > 1
            session = engine.session(args.route, args.budget) if multi else None
            turns = []
            for text in case["turns"]:
                tick = perf_counter()
                result = (session.turn(text, trace=args.trace) if multi else
                          engine.parse(text, args.route, args.budget, trace=args.trace, diagnostic=args.stages))
                elapsed = 1000 * (perf_counter() - tick)
                rows = result.get("interpretations", result["trace"].get("pre_display", result["candidates"]))
                top = result.get("best") or (rows[0] if rows else None)
                details = result["trace"]
                branches = details.get("branches", [])
                roots = [item["graph"] for branch in branches for item in branch.get("root_before_beam", ())]
                brief = {"status": result["status"], "graph": result.get("graph"),
                         "top1": top["graph"] if top else None,
                         "result_score": top.get("score") if top else None,
                         "margin": result.get("decision", {}).get("margin"),
                         "accepted": result.get("decision", {}).get("accepted", result["status"] == "RESOLVED"),
                         "answer": result.get("answer"), "state": result.get("state"),
                         "candidates": [item["graph"] for item in result["candidates"]],
                         "search_limited": result.get("decision", {}).get("search_limited",
                             bool(details.get("budget_exhausted"))),
                         "strict_proof": details.get("strict_reference_status", result["status"]),
                         "elapsed_ms": elapsed,
                         "trace": {"root_instrumented": any("root_before_beam" in b for b in branches),
                                   "operations": [b.get("operations") for b in branches],
                                   "graded": [{k:v for k,v in b.get("graded", {}).items() if isinstance(v, (int,float))}
                                              for b in branches]},
                }
                if args.stages:
                    brief.update(generated=roots, retained=[item["graph"] for item in rows])
                if args.fit_candidates:
                    brief["training"] = [{"graph": item["graph"], "features": item["features"]}
                                         for item in rows[:40] if not item.get("hard_rejections")]
                if args.trace:
                    brief["full_result"] = result
                for b in branches:
                    for k, v in b.get("graded", {}).items():
                        if isinstance(v, int):
                            work[k] += v
                counts[result["status"]] += 1
                turns.append(brief)
            stream.write(dumps({"id":case["id"],"turns":turns},ensure_ascii=False,separators=(",",":"))+"\n")
    if engine.sources:
        engine.sources.close()
    receipt = {"arm": args.arm, "route": args.route, "budget": args.budget, "statuses": counts,
               "seconds": perf_counter() - start, "input_sha256": digest(args.input),
               "answer_sha256": digest(args.output), "weights_sha256": digest(args.weights) if args.weights else None,
               "network_events": audit, "upstream_work": work, "disable":args.disable}
    args.output.with_suffix(".run.json").write_text(dumps(receipt,indent=2)+"\n",encoding="utf-8")
    print(dumps(receipt,indent=2))


def parser():
    p = ArgumentParser(description=__doc__)
    for name in ("input","output","source","overlay","context-overlay","weights"):
        p.add_argument("--"+name,type=Path,required=name in {"input","output"})
    p.add_argument("--arm",default="rank")
    p.add_argument("--route",choices=("a","b","joint"),default="b")
    p.add_argument("--budget",type=int,default=2048)
    p.add_argument("--disable",action="append",default=[])
    p.add_argument("--stages",action="store_true")
    p.add_argument("--fit-candidates",action="store_true")
    p.add_argument("--trace",action="store_true")
    return p


if __name__ == "__main__":
    run(parser().parse_args())
