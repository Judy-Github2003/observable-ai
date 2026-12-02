"""Codex, 2026-12-02. Measure actual E3 operations before isolated opportunity analysis."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import nullcontext
from gzip import open as gzip_open
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter
import json
import sys

TASK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK))
from fda3.execution import OPERATIONS, opportunities
from fda3.opportunities import digest


def inherited(path):
    spec = spec_from_file_location("fda02_frozen_runner", path / "tools/semantic_replay.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def execute(engine, ctx, old, args, case, turns, mode):
    from adapters.live import observe
    from fda.core import RunContext
    from tools.run_live import projection, portable_detail, memory_state

    input_context = RunContext(digest(turns), ctx["runtime_hash"], ctx["assets"],
                               {"route": args.route, "beam": args.beam, "budget": args.budget}, release=args.arm)
    context = (nullcontext(None) if mode == "off" else observe(
        engine, input_context, "counters" if mode == "counters" else "full",
        args.cap, run_id=args.run_id + "/" + mode, case_id=case))
    durations, views = [], []
    planned = frozenset(OPERATIONS) | {"work", "input"}
    with context as capture:
        if capture is not None and mode == "targeted":
            emit = capture.event

            def selected(stage, *values, **fields):
                if stage in planned:
                    return emit(stage, *values, **fields)
                return None

            capture.event = selected
        session = engine.session(args.route, args.budget) if len(turns) > 1 else None
        for text in turns:
            start = perf_counter()
            raw = (session.turn(text, trace=True) if session else engine.parse(
                text, args.route, args.budget, trace=True, beam=args.beam, diagnostic=True))
            durations.append((perf_counter() - start) * 1000)
            views.append(portable_detail(projection(raw)))
        memory = memory_state(session)
    function = {"id": case, "turns": [old.lean(view) for view in views], "memory": memory,
                "functional": digest([views, memory])}
    record = None
    if capture is not None and mode != "counters":
        receipt = capture.receipt()
        record = opportunities(args.run_id + "/" + case + "/" + mode, receipt, function, budget=args.budget,
                               beam=args.beam, cap=args.cap, mode=mode, min_score=engine.min_score)
        # Store exact observed references and relevant scope facts in the private stream.
        ids = {ref for item in record["records"] for ref in item["evidence_refs"]}
        record["source_observations"] = [event for event in receipt["recorder"]["events"] if event["event_id"] in ids]
        record["source_details"] = {key: value for key, value in receipt["private_detail"].items() if key in ids}
    return function, record, durations


def report_times(values):
    from statistics import median
    from math import ceil
    seq = sorted(values)
    return {"n": len(values), "p50_ms": median(seq), "p95_ms": seq[ceil(len(seq) * .95) - 1],
            "p99_ms": seq[ceil(len(seq) * .99) - 1]}


def run(args):
    old = inherited(args.fda02)
    frozen, assets, manifest = old.pins(args)
    from sl02.runtime import open_engine, deny_network
    from tools.run_live import rss

    network = deny_network()
    args.out.mkdir(parents=True, exist_ok=False)
    modes = ("off", "counters", "targeted", "full") if args.paired else (args.mode,)
    times = {mode: [] for mode in modes}
    complete_times = {mode: [] for mode in modes}
    counts, stages, dropped = Counter(), Counter(), Counter()
    opts = {key: getattr(args, key) for key in ("source", "overlay", "context_overlay", "source_overlay")}
    param = old.read_json(args.weights) if args.arm == "E3" else {}
    ctx = {"runtime_hash": manifest["runtime_hash"], "assets": assets}
    start = perf_counter()
    function_path = args.out / "NATURAL.private.jsonl.gz"
    ledger_path = args.out / "OPPORTUNITY_LEDGER.private.jsonl.gz"
    with open_engine(frozen, arm="" if args.arm == "stock" else "ABCD", **opts,
                     event_weights=param.get("event_weights"), role_weights=param.get("role_weights"),
                     root_weights=param.get("root_weights")) as engine, gzip_open(
        function_path, "xt", encoding="utf8", newline="\n", compresslevel=3
    ) as predictions, gzip_open(ledger_path, "xt", encoding="utf8", newline="\n", compresslevel=3) as ledger:
        cases = list(old.cases(args.inputs, args.shard, args.shards, args.limit))
        if args.warm:
            for case, turns in cases[:args.warm]:
                for mode in modes:
                    execute(engine, ctx, old, args, case, turns, mode)
        for order, (case, turns) in enumerate(cases):
            case_hashes = {}
            case_func = None
            for mode in modes[order % len(modes):] + modes[:order % len(modes)]:
                case_start = perf_counter()
                functional, evidence, runtimes = execute(engine, ctx, old, args, case, turns, mode)
                if case_func is None or mode == "off":
                    case_func = functional
                times[mode].extend(runtimes)
                case_hashes[mode] = functional["functional"]
                if evidence:
                    old.write_line(ledger, {"id": case, "mode": mode, **evidence})
                    counts.update(row["status"] for row in evidence["records"])
                    stages.update(evidence["stage_calls"])
                    dropped.update(evidence["capture_dropped"])
                complete_times[mode].append((perf_counter() - case_start) * 1000)
            if len(set(case_hashes.values())) != 1:
                case_func["mode_differences"] = case_hashes
                counts["functional_differences"] += 1
            old.write_line(predictions, case_func)
            counts["cases"] += 1
            counts["turns"] += len(turns)
    receipt = {"counts": counts, "stage_calls": stages, "dropped": dropped, "modes": list(modes),
               "runtime": manifest["candidate_commit"], "timing": {m: report_times(times[m]) for m in modes},
               "request_and_journal_ms_by_case": {m: report_times(complete_times[m]) for m in modes},
               "source_hashes": assets, "arm": args.arm, "policy": {"budget": args.budget, "beam": args.beam,
                  "route": args.route, "cap": args.cap, "warmup": args.warm},
               "socket_attempts": network, "input_sha256": old.checksum(args.inputs),
               "prediction_sha256": old.checksum(function_path), "ledger_sha256": old.checksum(ledger_path),
               "ledger_bytes": ledger_path.stat().st_size, "wall_seconds": perf_counter() - start, **rss()}
    (args.out / "RECEIPT.json").write_bytes((json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode())
    print(json.dumps(receipt, ensure_ascii=False))
    return bool(counts["functional_differences"] or network)


def parser():
    p = ArgumentParser(description=__doc__)
    for name in ("build-root", "fda", "sl02-app", "release-manifest", "weights", "source", "overlay",
                 "context-overlay", "source-overlay", "fda02", "inputs", "out"):
        p.add_argument("--" + name, type=Path, required=name in {"fda02", "inputs", "out"})
    p.add_argument("--arm", choices=("stock", "E0", "E3"), default="E3")
    p.add_argument("--mode", choices=("off", "counters", "targeted", "full"), default="targeted")
    p.add_argument("--paired", action="store_true")
    p.add_argument("--run-id", default="fda03")
    p.add_argument("--route", choices=("a", "b", "joint"), default="b")
    for name, default in (("cap", 300), ("budget", 2048), ("beam", 16), ("warm", 0),
                          ("shard", 0), ("shards", 1), ("limit", 0)):
        p.add_argument("--" + name, type=int, default=default)
    return p


if __name__ == "__main__":
    raise SystemExit(run(parser().parse_args()))
