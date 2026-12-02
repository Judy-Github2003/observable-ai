"""Codex, 2026-12-02. Label-free frozen SL01 factorial graph replay."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.graph import json_rows, sha

ARM_NAMES = ("baseline", "budget", "beam", "joint", "root_score_off", "sham", "restore")
SEMANTIC_FIELDS = ("status", "top1", "graph", "accepted", "retained", "generated", "result_score",
                   "margin", "strict_proof", "search_limited", "candidate_hash", "root_count", "used",
                   "searched_bounds")


def switch_arm(engine, arm, budget):
    # Retain the real graded decision stage. Only change explicitly assigned factors.
    engine.learn_root = arm != "root_score_off"
    return (budget * 4 if arm in {"budget", "joint"} else budget,
            48 if arm in {"beam", "joint"} else 16)


def normalized_bounds(trace):
    bounds = []
    for branch in trace.get("branches", ()):
        for entry in branch.get("trace", ()):
            if entry.get("stage") in ("search_limit", "limit"):
                bounds.append((entry.get("reason"), entry.get("span")))
    return bounds


def main():
    p = ArgumentParser(description=__doc__)
    for option in ("research", "inputs", "output", "source", "overlay", "context-overlay"):
        p.add_argument("--" + option, type=Path, required=True)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--workers", type=int, required=True)
    args = p.parse_args()
    research = args.research.resolve(strict=True)
    sl = research / "semantic-learning-01"
    sys.path.insert(0, str(sl / "evaluation"))
    from performance import deny_sockets, runtime_hashes
    from replay_sl01 import result_view, start_engine
    from scvc02.engine import canonical
    from hashlib import sha256

    events = deny_sockets()
    release = json.loads((sl / "RELEASE_MANIFEST.json").read_bytes())
    opts = SimpleNamespace(research=research, source=args.source, overlay=args.overlay,
                           context_overlay=args.context_overlay, disable=(), disable_learn=(),
                           checkpoint=sl / release["weights_file"], arm="candidate")
    if sha(opts.checkpoint) != release["weights_sha256"]:
        raise ValueError("unexpected W1 weight bytes")
    frozen = {}
    for key, path in (("SC02", args.source), ("SCV2-overlay", args.overlay), ("MiCLS", args.context_overlay)):
        frozen[key] = sha(path)
        if frozen[key] != release["assets"][key]:
            raise ValueError(f"asset hash differs: {key}")
    for name, expected in release["runtime_blob_sha256"].items():
        if sha(sl / name) != expected:
            raise ValueError(f"runtime differs: {name}")
    engines = {}
    try:
        for cohort in ("development", "historical_custody"):
            opts.arm = "training-only" if cohort == "development" else "candidate"
            engine = engines[cohort] = start_engine(opts)
            for conn in (engine.sources.parent, engine.sources.overlay):
                if conn is not None and conn.execute("PRAGMA query_only").fetchone()[0] != 1:
                    raise RuntimeError("readonly assets required")
        engines["challenge"] = engines["historical_custody"]
        versions = runtime_hashes()
        count = 0
        start = perf_counter()
        cases = set()
        with args.output.open("x", encoding="utf8", newline="\n") as output:
            for seq, case in enumerate(json_rows(args.inputs)):
                if (set(case) != {"id", "text", "cohort"} or not isinstance(case["text"], str)
                        or case["id"] in cases or case["cohort"] not in engines):
                    raise RuntimeError("expected a distinct label-free graph input")
                cases.add(case["id"])
                if seq % args.workers != args.index:
                    continue
                budget = 768 if case["cohort"] == "development" else 2048
                machine = engines[case["cohort"]]
                views = {}
                for arm in ARM_NAMES:
                    work_budget, beam = switch_arm(machine, arm, budget)
                    clock = perf_counter()
                    result = machine.parse(case["text"], "b", work_budget, beam=beam, diagnostic=True)
                    elapsed = (perf_counter() - clock) * 1000
                    view = result_view(result, elapsed, True)
                    trace = result["trace"]
                    ranks = result.get("interpretations", ())
                    view.update(candidate_hash=sha256("\n".join(
                        sorted({row["candidate_id"] for row in ranks})).encode()).hexdigest(),
                        root_count=len(view["generated"]) if "generated" in view else None,
                        used=trace.get("used"), searched_bounds=normalized_bounds(trace),
                        validation_issue_counts=dict(Counter(
                            issue["code"] for row in ranks for issue in row.get("issues", ())
                            if "code" in issue)),
                        cap=trace.get("work_storage", {}).get("retention_width"),
                        budget=work_budget, beam=beam)
                    # Rank order is the interpretation order. No reference comparison is run here.
                    view["rows"] = [{"graph": row["graph"], "features": row.get("sl01_features"),
                                     "offset": row.get("sl01_offset"), "score": row["score"]} for row in ranks]
                    view["retained_projection_hash"] = sha256(canonical(view["retained"]).encode()).hexdigest()
                    views[arm] = view
                output.write(json.dumps({"id": case["id"], "cohort": case["cohort"], "arms": views},
                                        ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
                count += 1
        later = runtime_hashes()
        if any(later.get(name) != value for name, value in versions.items()):
            raise RuntimeError("runtime code changed during probe")
    finally:
        for engine in {id(value): value for value in engines.values()}.values():
            if engine.sources:
                engine.sources.close()
    receipt = {"schema": "fda.graph-replay.v1", "rows": count, "index": args.index,
               "workers": args.workers, "arms": ARM_NAMES, "seconds": perf_counter() - start,
               "inputs_sha256": sha(args.inputs), "output_sha256": sha(args.output),
               "runtime_modules_sha256": later, "assets_sha256": frozen,
               "checkpoint_sha256": release["weights_sha256"], "socket_attempts": dict(events),
               "query_only_assets": True, "route": "b", "snapshot_policy": "fresh single-turn parse context"}
    with args.output.with_suffix(".run.json").open("x", encoding="utf8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: receipt[k] for k in ("rows", "index", "seconds", "socket_attempts")}), flush=True)


if __name__ == "__main__":
    main()
