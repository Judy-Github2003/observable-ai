"""Codex, 2026-12-02: same-input development cost for lexical lookup policies."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from scvc02.engine import Engine, canonical


def sample(path, quota=40):
    observed = Counter()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        case = json.loads(line)
        if observed[case["group"]] >= quota:
            continue
        observed[case["group"]] += 1
        yield case


def measure(engine, cases):
    lengths, all_ms, signature = defaultdict(list), [], []
    wall = perf_counter()
    for case in cases:
        session = engine.session("b") if len(case["turns"]) > 1 else None
        for text in case["turns"]:
            begin = perf_counter()
            result = session.turn(text) if session else engine.parse(text, "b")
            elapsed = 1000 * (perf_counter() - begin)
            band = "0-15" if len(text) <= 15 else "16-40" if len(text) <= 40 else "41+"
            lengths[band].append(elapsed)
            all_ms.append(elapsed)
            signature.append((result["status"], canonical(result["graph"]), result.get("answer"),
                              result.get("state")))
    def times(values):
        values = sorted(values)
        return {"n": len(values), "p50_ms": median(values),
                "p95_ms": values[ceil(.95 * len(values)) - 1], "p99_ms": values[ceil(.99 * len(values)) - 1]}
    return {"seconds": perf_counter() - wall, "latencies": times(all_ms),
            "bands": {k: times(v) for k, v in lengths.items()}}, signature


def run(args):
    cases = list(sample(args.inputs))
    results, outputs = {}, []
    for label, eager in (("prefetch", True), ("indexed_on_demand", False)):
        engine = Engine(args.parent, overlay=args.overlay, lexical_prefetch=eager)
        results[label], observed = measure(engine, cases)
        outputs.append(observed)
        engine.sources.close()
    return {"dataset_sha256": hashlib.sha256(args.inputs.read_bytes()).hexdigest(), "scope": "legacy dev only",
            "units": len(cases), "turns": len(outputs[0]), "results": results,
            "identical_outputs": sum(a == b for a, b in zip(*outputs))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("inputs", "parent", "overlay", "out"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    args = parser.parse_args()
    report = run(args)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "dataset_sha256"}))
