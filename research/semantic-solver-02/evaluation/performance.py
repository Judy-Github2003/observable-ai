"""Codex, 2026-12-02. Same-input, per-process warmed solver benchmark."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter, process_time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
for path in (ROOT / "semantic-conversion-02", ROOT / "semantic-solver-01", HERE.parents[1]):
    sys.path.insert(0, str(path))

# Verbatim performance cohort from SEMANTIC-SOLVER-01, including the five
# document lengths. One initialization pass and five measured rounds.
SHORT = (
    "一旦小王买了书，小李便看见了书",
    "一旦小李买书，小王便没有看到苹果",
    "倘然小王吃苹果，小李则买书",
    "一旦小明不存在，便给苹果",
    "不论小王买书，小李仍旧看见了书",
    "小王买了书，而且交给了小李",
    "先小李买了书，随后交给了小王",
    "小王没有买书，而且交给了小李",
    "小王说“小李买书”，而且交给了老师",
    "如果小王买书，那么小李看见书，而且小王交书给小李",
    "学校召开会议",
    "学校发生事故",
    "老师鼓励小王学习",
    "老师提醒小王吃苹果",
    "老师鼓励苹果看书",
    "小王吃苹果",
    "小李将苹果交给小王",
)
LONG = tuple("小王买书，然后" + "小李买书，而且" * repeats + "小王看书"
             for repeats in (4, 9, 15, 24, 40))
CASES = (*SHORT, *LONG)
PERCENTILES = (.5, .95, .99)


def stable_sha(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def peak_rss():
    if sys.platform == "win32":
        from ctypes import Structure, WinDLL, byref, c_size_t, sizeof, wintypes

        class MemoryCounters(Structure):
            _fields_ = [("cb", wintypes.DWORD), ("page_faults", wintypes.DWORD),
                        *[(key, c_size_t) for key in ("peak_working_set", "working_set", "peak_paged",
                                                     "paged", "peak_nonpaged", "nonpaged", "pagefile",
                                                     "peak_pagefile")]]

        handle = WinDLL("kernel32", use_last_error=True).GetCurrentProcess
        handle.restype = wintypes.HANDLE
        query = WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        query.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD)
        counters = MemoryCounters()
        counters.cb = sizeof(counters)
        return counters.peak_working_set if query(handle(), byref(counters), counters.cb) else None
    from resource import getrusage, RUSAGE_SELF

    usage = getrusage(RUSAGE_SELF).ru_maxrss
    return usage if sys.platform == "darwin" else 1024 * usage


def make_engine(args):
    from scvc02.engine import Engine
    from solver01.engine import SolverEngine

    opts = {"source_path": args.source, "overlay": args.overlay,
            "context_overlay": args.context_overlay, "disabled": args.disable}
    if args.arm == "baseline":
        return Engine(**opts)
    if args.arm == "strict":
        return SolverEngine(**opts)
    from solver02.engine import GradedEngine

    fitted = json.loads(args.weights.read_bytes()) if args.weights else {}
    return GradedEngine(**opts, **fitted, mode=args.arm)


def cache_info(engine):
    return {method: getattr(engine, method).cache_info()._asdict()
            for method in ("source_lexemes", "source_frames", "source_support", "frame_contract")
            if hasattr(getattr(engine, method), "cache_info")}


def cache_change(before, after):
    return {method: {"hits": event["hits"] - before[method]["hits"],
                     "misses": event["misses"] - before[method]["misses"],
                     "currsize": event["currsize"], "maxsize": event["maxsize"]}
            for method, event in after.items()}


def observed(result):
    trace = result["trace"]
    work = Counter(generator_work=trace.get("used", 0),
                   budget_exhausted=int(bool(trace.get("budget_exhausted"))))
    for branch in trace.get("branches", ()):
        work.update({key: value for key, value in branch.get("graded", {}).items()
                     if isinstance(value, int)})
        work.update({key: value for key, value in branch.get("csp", {}).items()
                     if isinstance(value, int)})
    storage = trace.get("work_storage", {})
    for name in ("independent_validator_cache_hits", "child_alternatives_not_materialized_for_debug"):
        work[name] += storage.get(name, 0)
    accepted = result.get("decision", {}).get("accepted", result["status"] == "RESOLVED")
    return work, accepted


def distribution(values):
    ranked = sorted(values)
    return [ranked[min(len(ranked) - 1, int(q * len(ranked)))] for q in PERCENTILES]


def runtime_hashes():
    return {name: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in sorted(sys.modules.items())
            if name.split(".", 1)[0] in {"scvc02", "solver01", "solver02"}
            and getattr(module, "__file__", None)}


def run(args):
    network = Counter()

    def deny(event, _details):
        if event.startswith("socket."):
            network[event] += 1
            raise RuntimeError("network disabled during the benchmark")

    sys.addaudithook(deny)
    start = perf_counter()
    engine = make_engine(args)
    initialization = (perf_counter() - start) * 1000
    initial_hashes = runtime_hashes()
    classify = {"cold": Counter(), "warm": Counter()}
    sql = classify["cold"]
    if engine.sources:
        for name in ("parent", "overlay"):
            connection = getattr(engine.sources, name, None)
            if connection is not None:
                connection.set_trace_callback(lambda _, source=name: sql.update((source,)))

    warm = []
    cold = []
    timings_by_case = [[] for _ in CASES]
    fingerprints = []
    statuses = Counter()
    work = Counter()
    cache0 = cache_info(engine)
    total_cpu = process_time()
    total_wall = perf_counter()
    try:
        for repeat in range(6):
            replay = []
            if repeat == 1:
                sql = classify["warm"]
                cache1 = cache_info(engine)
            for index, text in enumerate(CASES):
                tick = perf_counter()
                result = engine.parse(text, args.route, args.budget)
                elapsed = (perf_counter() - tick) * 1000
                (warm if repeat else cold).append(elapsed)
                if repeat:
                    timings_by_case[index].append(elapsed)
                    statuses[result["status"]] += 1
                    counts, accepted = observed(result)
                    work.update(counts)
                    work["accepted_rows"] += bool(accepted)
                replay.append((result["status"], result.get("graph"),
                               [(row["graph"], row["score"]) for row in result["candidates"]]))
            fingerprints.append(stable_sha(replay))
        cpu = process_time() - total_cpu
        wall = perf_counter() - total_wall
        loaded_hashes = runtime_hashes()
        changed_modules = sorted(name for name, digest in initial_hashes.items()
                                 if loaded_hashes.get(name) != digest)
        result = {"arm": args.arm, "route": args.route, "task": "same cohort as SS01",
                  "budget": args.budget, "disabled": args.disable, "load_context": args.load_context,
                  "count": len(warm), "cold_count": len(cold), "cohort_sha256": stable_sha(CASES),
                  "init_ms": initialization, "p50_p95_p99_ms": distribution(warm),
                  "cold_p50_p95_p99_ms": distribution(cold), "peak_process_rss_bytes": peak_rss(),
                  "query_counts": classify, "cache_cold": cache_change(cache0, cache1),
                  "cold_scope": "First pass in fresh process; operating-system cache not flushed",
                  "query_scope": "Executed SQLite statements after engine initialization",
                  "cache_warm": cache_change(cache1, cache_info(engine)), "work": work,
                  "statuses": statuses, "replay_cpu_seconds": cpu, "replay_wall_seconds": wall,
                  "cpu_to_wall": cpu / wall, "audited_socket_events": dict(network),
                  "warm_replay_deterministic": len(set(fingerprints[1:])) == 1,
                  "warm_replay_sha256": fingerprints[1],
                  "warm_by_case": [{"index": idx, "input_length": len(text), "p50_ms": distribution(samples)[0]}
                                   for idx, (text, samples) in enumerate(zip(CASES, timings_by_case))],
                  "runtime_module_sha256": loaded_hashes, "changed_modules_during_run": changed_modules,
                  "weights_sha256": sha256(args.weights.read_bytes()).hexdigest() if args.weights else None}
        with args.output.open("x", encoding="utf-8") as out:
            out.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({k: result[k] for k in ("arm", "count", "p50_p95_p99_ms",
                                                "peak_process_rss_bytes", "cpu_to_wall")}))
    finally:
        if engine.sources:
            engine.sources.close()


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("source", "overlay", "context-overlay", "weights", "output"):
        parser.add_argument("--" + name, type=Path, required=name == "output")
    parser.add_argument("--arm", required=True)
    parser.add_argument("--route", choices=("a", "b", "joint"), default="b")
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--disable", action="append", default=[])
    parser.add_argument("--load-context", default="External contention not controlled")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
