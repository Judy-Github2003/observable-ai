"""Codex, 2026-12-02. Paired benchmark over the unchanged SS02 performance cohort."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter, process_time
import json
import sys


ROOT = Path(__file__).resolve().parents[2]
SS02 = ROOT / "semantic-solver-02"
for module in ("semantic-learning-01", "semantic-solver-02", "semantic-solver-01", "semantic-conversion-02"):
    sys.path.insert(0, str(ROOT / module))

ARMS = ("baseline", "candidate", "weight-only", "contract-only")


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def frozen_module(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runtime_hashes():
    return {name: digest(Path(module.__file__)) for name, module in sorted(sys.modules.items())
            if name.split(".", 1)[0] in {"scvc02", "solver01", "solver02", "sl01"}
            and getattr(module, "__file__", None)}


def deny_sockets():
    attempts = Counter()

    def listen(event, _):
        if event.startswith("socket."):
            attempts[event] += 1
            raise RuntimeError("local benchmark denied a socket call")

    sys.addaudithook(listen)
    return attempts


def make_engine(args):
    from solver02.engine import GradedEngine

    opts = {"source_path": args.source, "overlay": args.overlay, "context_overlay": args.context_overlay}
    if args.arm == "baseline":
        return GradedEngine(**opts, mode="hybrid")
    from sl01.live import LearningEngine

    use_weights = args.arm in {"candidate", "weight-only"}
    if use_weights and args.weights is None:
        raise ValueError("the frozen SL01 sparse weight file is required for this arm")
    learned = json.loads(args.weights.read_bytes())["weights"] if use_weights else None
    return LearningEngine(**opts, learned=learned, knowledge=args.arm in {"candidate", "contract-only"})


def input_options(parser):
    for name in ("source", "overlay", "context-overlay", "weights", "output"):
        parser.add_argument("--" + name, type=Path, required=name != "weights")
    parser.add_argument("--arm", required=True, choices=ARMS)


def measure(args):
    legacy = frozen_module("ss02_performance", SS02 / "evaluation/performance.py")
    cohort_sha = legacy.stable_sha(legacy.CASES)
    if len(legacy.CASES) != 22 or cohort_sha != "401e49040b2f7f12acc42380a4207e6655c73a89cb8f9251f9c1a3529d306888":
        raise ValueError("SS02 benchmark cohort differs from its published hash")
    sockets = deny_sockets()
    started = perf_counter()
    engine = make_engine(args)
    initialization_ms = (perf_counter() - started) * 1000
    first = runtime_hashes()
    rounds, hashes, work, statuses = [], [], Counter(), Counter()
    source_queries = {"first_pass": Counter(), "warm": Counter()}
    for name in ("parent", "overlay"):
        connection = getattr(engine.sources, name, None)
        if connection is not None:
            if connection.execute("PRAGMA query_only").fetchone()[0] != 1:
                raise RuntimeError("source database is not query-only")
            connection.set_trace_callback(lambda _, source=name: source_queries[phase].update((source,)))
    try:
        cpu, clock = process_time(), perf_counter()
        for repeat in range(6):
            phase = "warm" if repeat else "first_pass"
            timings, outputs = [], []
            for text in legacy.CASES:
                start = perf_counter()
                result = engine.parse(text, "b", 2048)
                timings.append((perf_counter() - start) * 1000)
                if repeat:
                    counts, accepted = legacy.observed(result)
                    work.update(counts)
                    work["accepted_rows"] += bool(accepted)
                    statuses[result["status"]] += 1
                outputs.append((result["status"], result.get("graph"),
                                [(row["graph"], row["score"]) for row in result["candidates"]]))
            rounds.append(timings)
            hashes.append(legacy.stable_sha(outputs))
        cpu, clock = process_time() - cpu, perf_counter() - clock
        peak = legacy.peak_rss()
        last = runtime_hashes()
        warm = [time for series in rounds[1:] for time in series]
        report = {
            "arm": args.arm, "route": "b", "budget": 2048, "cohort_sha256": cohort_sha,
            "warm_requests": len(warm), "first_pass_requests": len(rounds[0]), "init_ms": initialization_ms,
            "warm_p50_p95_p99_ms": legacy.distribution(warm),
            "first_pass_p50_p95_p99_ms": legacy.distribution(rounds[0]),
            "peak_process_rss_bytes": peak, "cpu_seconds": cpu, "wall_seconds": clock,
            "cpu_to_wall": cpu / clock, "query_only_assets": True, "query_counts": source_queries,
            "work": work, "statuses": statuses, "socket_attempts": sockets,
            "warm_deterministic": len(set(hashes[1:])) == 1, "warm_output_sha256": hashes[1],
            "warm_by_case_p50_ms": [legacy.distribution(list(samples))[0] for samples in zip(*rounds[1:])],
            "known_limits": ["No OS cache flushing", "Host contention not controlled", "Python socket audit"],
            "weights_sha256": digest(args.weights) if args.arm in {"candidate", "weight-only"} else None,
            "ss02_weights_sha256": digest(SS02 / "solver02/weights.json"),
            "runtime_module_sha256": last,
            "changed_modules_during_run": [name for name in first if first[name] != last.get(name)],
        }
    finally:
        engine.sources.close()
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")
    print(json.dumps({key: report[key] for key in ("arm", "warm_p50_p95_p99_ms", "peak_process_rss_bytes")}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    input_options(parser)
    measure(parser.parse_args())
