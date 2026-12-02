"""Codex, 2026-12-02. Label-free frozen SL01 and SS02 session replay."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
import sys
from time import perf_counter

ARM_NAMES = ("baseline", "candidate", "training-only", "contracts-only")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def json_lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def start_engine(args):
    for branch in ("semantic-conversion-02","semantic-solver-01","semantic-solver-02","semantic-learning-01"):
        sys.path.insert(0, str(args.research / branch))
    opts = {"source_path": args.source, "overlay": args.overlay,
            "context_overlay": args.context_overlay, "disabled": args.disable}
    if args.arm == "baseline":
        from solver02.engine import GradedEngine
        return GradedEngine(mode="hybrid", **opts)
    from sl01.live import LearningEngine
    from sl01.params import SparseAdaGrad
    snapshot = SparseAdaGrad.restore(json.loads(args.checkpoint.read_bytes())) if args.checkpoint else SparseAdaGrad()
    if args.arm != "contracts-only" and args.checkpoint is None:
        raise ValueError("candidate requires the staged frozen checkpoint")
    return LearningEngine(
        learned={} if args.arm == "contracts-only" else snapshot.weights,
        knowledge=args.arm != "training-only",
        capture=False,
        **opts,
        **{"learn_"+name: name not in args.disable_learn for name in ("role", "span", "join", "root")},
    )


def result_view(result, elapsed, diagnostic):
    trace = result.get("trace") or {}
    branches = trace.get("branches", ())
    rows = result.get("interpretations", trace.get("pre_display", result.get("candidates", ()))) or ()
    display = result.get("candidates", ()) or ()
    top = result.get("best") or (rows[0] if rows else {})
    record = {"status":result["status"],"graph":result.get("graph"),"top1":top.get("graph"),
              "result_score":top.get("score"),"margin":result.get("decision",{}).get("margin"),
              "accepted":result.get("decision",{}).get("accepted",result["status"]=="RESOLVED"),
              "answer":result.get("answer"),"state":result.get("state"),
              "candidates":[row["graph"] for row in display],"retained":[row["graph"] for row in rows],
              "search_limited":result.get("decision",{}).get("search_limited",
                  bool(trace.get("budget_exhausted"))),
              "strict_proof":trace.get("strict_reference_status",result["status"]),"elapsed_ms":elapsed}
    root_branches = [row["root_before_beam"] for row in branches if "root_before_beam" in row]
    record["trace"] = {"root_instrumented": bool(root_branches)}
    if root_branches:
        record["generated"]=[row["graph"] for group in root_branches for row in group]
    if diagnostic:
        roles = [{"stage":item.get("stage"),"span":item.get("span")}
                 for branch in branches for item in branch.get("trace", ())
                 if item.get("stage") in {"predicate_anchor","nominal"}]
        record["trace"]["branches"]=[{"trace":roles}]
        memory = trace.get("memory") or {}
        record["trace"]["memory"]={key:memory[key] for key in ("question","assertion_attempts") if key in memory}
    return record


def run(args):
    events = Counter()

    def deny(event, _):
        if event.startswith("socket."):
            events[event] += 1
            raise RuntimeError("Host replay denies socket activity")

    sys.addaudithook(deny)
    engine = start_engine(args)
    inputs = list(json_lines(args.input))
    if (not inputs or any(set(row) != {"id","turns"} or not row["turns"]
                           or not all(isinstance(turn,str) for turn in row["turns"]) for row in inputs)
            or len({row["id"] for row in inputs}) != len(inputs)):
        raise ValueError("Prediction receives only unique prompt IDs and text turns")
    counters = Counter()
    start = perf_counter()
    try:
        with args.output.open("x",encoding="utf-8",newline="\n") as stream:
            for case in inputs:
                session = engine.session(args.route,args.budget) if len(case["turns"]) > 1 else None
                views = []
                for text in case["turns"]:
                    begin=perf_counter()
                    actual = (session.turn(text,trace=args.trace) if session else
                              engine.parse(text,args.route,args.budget,trace=args.trace,diagnostic=True))
                    elapsed=1000*(perf_counter()-begin)
                    views.append(result_view(actual,elapsed,args.trace))
                    counters[actual["status"]] += 1
                stream.write(json.dumps({"id":case["id"],"turns":views},ensure_ascii=False,
                                        allow_nan=False,separators=(",",":"))+"\n")
    finally:
        if engine.sources:
            engine.sources.close()
    receipt = {"arm":args.arm,"route":args.route,"budget":args.budget,"cases":len(inputs),
               "turns":sum(counters.values()),"statuses":dict(counters),"seconds":perf_counter()-start,
               "input_sha256":digest(args.input),"answer_sha256":digest(args.output),
               "weights_sha256":digest(args.checkpoint) if args.checkpoint else None,
               "network_events":dict(events),"trace":args.trace,"machine_isolation":"Python socket audit; host process"}
    path=args.output.with_suffix(".run.json")
    path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False))


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ("research","input","output","source","overlay","context-overlay","checkpoint"):
        parser.add_argument("--"+name,type=Path,required=name in {"research","input","output"})
    parser.add_argument("--arm",choices=ARM_NAMES,required=True)
    parser.add_argument("--route",choices=("a","b","joint"),default="b")
    parser.add_argument("--budget",type=int,default=2048)
    parser.add_argument("--disable",action="append",default=[])
    parser.add_argument("--disable-learn",choices=("role","span","join","root"),action="append",default=[])
    parser.add_argument("--trace",action="store_true")
    run(parser.parse_args())


if __name__=="__main__":
    main()
