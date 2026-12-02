"""Codex, 2026-12-02. Measure a single arm with repeatable trace-free requests."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "semantic-conversion-02"))

from mechanisms import CASES
from scvc02.engine import Engine
from solver01.engine import SolverEngine


def peak_rss():
    if sys.platform == "win32":
        from ctypes import Structure, WinDLL, byref, c_size_t, sizeof, wintypes

        class MemoryCounters(Structure):
            _fields_ = [("cb", wintypes.DWORD), ("page_faults", wintypes.DWORD),
                        *[(key, c_size_t) for key in ("peak_working_set", "working_set", "peak_paged",
                           "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")]]
        handle = WinDLL("kernel32", use_last_error=True).GetCurrentProcess
        handle.restype = wintypes.HANDLE
        psapi = WinDLL("psapi", use_last_error=True)
        query = psapi.GetProcessMemoryInfo
        query.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD)
        counters = MemoryCounters()
        counters.cb = sizeof(counters)
        return counters.peak_working_set if query(handle(), byref(counters), counters.cb) else None
    from resource import getrusage, RUSAGE_SELF

    usage = getrusage(RUSAGE_SELF).ru_maxrss
    return usage if sys.platform == "darwin" else 1024 * usage


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("source", "overlay", "context-overlay", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--mode", choices=("baseline", "native"), required=True)
    args = p.parse_args()
    runtime = Engine if args.mode == "baseline" else SolverEngine
    engine = runtime(args.source, overlay=args.overlay, context_overlay=args.context_overlay)
    statements = Counter()
    for name in ("parent", "overlay"):
        db = getattr(engine.sources, name)
        if db:
            db.set_trace_callback(lambda statement, source=name: statements.update([source]))
    cases = [text for _, text in CASES]
    cases.extend(("小王买书，然后" + "小李买书，而且" * n + "小王看书") for n in (4, 9, 15, 24, 40))
    correct = []
    duration = []
    work = Counter()
    statuses = Counter()
    for index in range(6):
        replay = []
        for text in cases:
            begin = perf_counter()
            item = engine.parse(text, "b")
            took = (perf_counter() - begin) * 1000
            replay.append((item["status"], item["graph"], item["candidates"]))
            if index:
                duration.append(took)
                work["generator_work"] += item["trace"].get("used", 0)
                work["budget_exhausted"] += bool(item["trace"].get("budget_exhausted"))
                statuses[item["status"]] += 1
        correct.append(sha256(json.dumps(replay, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
    cache = engine.source_lexemes.cache_info()
    duration.sort()
    result = {"mode": args.mode, "count": len(duration),
              "p50_p95_p99_ms": [duration[min(len(duration) - 1, int(len(duration) * n))] for n in (.5, .95, .99)],
              "peak_process_rss_bytes": peak_rss(), "work": work, "statuses": statuses,
              "engine_sql_statements": statements, "source_cache": cache._asdict(),
              "replay_deterministic": len(set(correct)) == 1, "replay_sha256": correct[0]}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    engine.sources.close()


if __name__ == "__main__":
    main()
