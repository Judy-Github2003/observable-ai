"""Codex, 2026-12-02: host performance for explicit routes and trace overhead."""
import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter

from scv2.engine import Engine, canonical
from study import RAW


def memory():
    if platform.system() != "Windows":
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return {"peak_rss_bytes": peak * 1024 if platform.system() == "Linux" else peak}

    class ProcessCounters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("page_faults", wintypes.DWORD),
                    *[(field, ctypes.c_size_t) for field in (
                        "peak_working_set", "working_set", "peak_paged_pool", "paged_pool",
                        "peak_nonpaged_pool", "nonpaged_pool", "pagefile", "peak_pagefile")]]
    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    lib.GetCurrentProcess.restype = wintypes.HANDLE
    lib.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessCounters), wintypes.DWORD)
    lib.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = ProcessCounters()
    counters.size = ctypes.sizeof(counters)
    if not lib.K32GetProcessMemoryInfo(lib.GetCurrentProcess(), ctypes.byref(counters), counters.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"peak_rss_bytes": counters.peak_working_set, "working_set_bytes": counters.working_set}


def benchmark(args):
    start = perf_counter()
    engine = Engine(args.parent, overlay=args.overlay)
    boot = 1000 * (perf_counter() - start)
    results = {}
    for route in ("a", "b", "joint"):
        outputs = []
        for trace in (False, True):
            samples, signatures, steps = [], [], []
            for _ in range(args.repetitions):
                for text, _ in RAW:
                    begin = perf_counter()
                    value = engine.parse(text, route, trace=trace)
                    samples.append(1000 * (perf_counter() - begin))
                    steps.append(value["trace"]["used"])
                    signatures.append((value["status"], canonical(value["graph"])))
            results[f"{route}:{'trace' if trace else 'lean'}"] = {
                "cases": len(samples), "p50_ms": median(samples),
                "p95_ms": sorted(samples)[int(0.95 * (len(samples) - 1))],
                "median_search_operations": median(steps),
                "statuses": Counter(s for s, _ in signatures)}
            outputs.append(signatures)
        if outputs[0] != outputs[1]:
            raise RuntimeError(f"{route} trace changes behavior")
    return {"platform": platform.system(), "python": platform.python_version(),
            "boot_ms": boot, "routes": results, "trace_equivalence": "PASS",
            "test_origin": "17 authored development utterances repeated; not independent accuracy units",
            "memory": memory()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=32)
    args = parser.parse_args()
    args.out.write_text(json.dumps(benchmark(args), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
