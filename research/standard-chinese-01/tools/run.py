"""Codex, 2026-12-03. Label-free STCN batch runtime and paired observation receipts."""
from argparse import ArgumentParser
from collections import Counter
from gzip import open as gzip_open
from pathlib import Path
from statistics import median
from math import ceil
from time import perf_counter
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import E3, digest, line, local_assets, read, rows, save, sha
from stcn.runtime import open_runtime, predict
from stcn.lexical import Lexicon


def timing(samples):
    if not samples:
        return {}
    v = sorted(samples)
    return {"n":len(v),"p50_ms":median(v),"p95_ms":v[ceil(.95*len(v))-1],
            "p99_ms":v[ceil(.99*len(v))-1]}


def choose_assets(args):
    loc = local_assets(args.build) if args.build else {}
    for key in ("app","fda","manifest","weights","source","overlay","context_overlay","source_overlay","fda3","computation"):
        path = getattr(args,key)
        if path is not None:
            loc[key] = path
    if not {"app","fda","weights"} <= loc.keys():
        raise ValueError("Supply the frozen E3 application or local project assets")
    return loc


def run(args):
    start = perf_counter()
    loc = choose_assets(args)
    overrides = read(args.seg_weights) if args.seg_weights else None
    inputs = args.inputs.resolve(strict=True)
    if not 0 <= args.shard < args.shards:
        raise ValueError("Invalid shard configuration")
    seen = set()
    out = args.out.resolve()
    if out.exists() or out.with_suffix(out.suffix+".pending").exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    modes = ("off","counters","targeted","full") if args.paired else (args.mode,)
    if any(mode in {"targeted","full"} for mode in modes) and not loc.get("fda3"):
        raise ValueError("Observed runtime requires the frozen FDA03 study directory")
    times = {mode:[] for mode in modes}
    statuses, count, rejects, stats, mismatch, drops = Counter(),0,0,Counter(),0,Counter()
    tmp = out.with_suffix(out.suffix+".pending")
    with open_runtime(loc) as (engine, assets, upstream, sockets), gzip_open(
        tmp,"xt",encoding="utf8",newline="\n",compresslevel=3
    ) as stream:
        lexicon = Lexicon(engine=engine,ud_index=args.ud_index)
        computation_backend = None
        if loc.get("computation") and loc["computation"].is_dir():
            from stcn.computation import load_backend
            computation_backend = load_backend(loc["computation"])
        for offset,row in enumerate(rows(inputs)):
            if offset % args.shards != args.shard or (args.limit and count>=args.limit):
                continue
            if row.get("id") in seen:
                raise ValueError("Repeated case ID")
            seen.add(row.get("id"))
            output = None
            per_mode = {}
            for mode in modes[count%len(modes):] + modes[:count%len(modes)]:
                response = predict(row,engine,lexicon,weights=overrides,budget=args.budget,beam=args.beam,
                                   cap=args.cap,mode=mode,assets=assets,upstream=upstream,
                                   enabled=not args.rollback,legacy=not args.only_grammar,
                                   grammar_feedback=not args.disable_seg_feedback,
                                   computation_backend=computation_backend)
                per_mode[mode] = response["functional_sha256"]
                times[mode].append(response["latency_ms"])
                if output is None or mode == ("full" if args.paired else args.mode):
                    output = response
            if len(set(per_mode.values())) != 1:
                output["functional_mismatch"] = per_mode
                mismatch += 1
            status = output["prediction"]["status"]
            statuses[status] += 1
            rejects += status == "REJECTED_INPUT"
            state = output["prediction"].get("state") or {}
            stats["verified_world_writes"] += bool(state.get("verified_world_write"))
            stats["external_actions"] += bool(state.get("external_action"))
            stats["syntax_nodes"] += len(output.get("forest",{}).get("nodes",{}))
            stats["bridge_native_graphs"] += len(output.get("bridge",{}).get("graph_sha256",()))
            cap = (output.get("observation") or {}).get("native") or {}
            drops.update(cap.get("recorder",{}).get("dropped",{}))
            line(stream,output)
            count += 1
    if not count:
        raise ValueError("Empty prediction shard")
    if sockets or stats["verified_world_writes"] or stats["external_actions"]:
        raise RuntimeError("Unexpected side effect in student process")
    tmp.rename(out)
    from tools.run_live import rss
    receipt = {"candidate":"BASELINE_PATH" if args.rollback else "STCN01","runtime":E3,"frozen_solver":upstream,
               "cases":count,"shard":args.shard,"shards":args.shards,"input_sha256":sha(inputs),
               "prediction_sha256":sha(out),"asset_sha256":assets,
               "pos_overlay_sha256":sha(args.ud_index) if args.ud_index else None,
               "weights_sha256":sha(args.seg_weights) if args.seg_weights else None,
               "modes":list(modes),"timing":{mode:timing(values) for mode,values in times.items()},
               "mode_mismatches":mismatch,"rejects":rejects,"statuses":statuses,"telemetry":stats,
               "native_dropped":drops,"socket_attempts":sockets,"wall_seconds":perf_counter()-start,
               **rss()}
    save(out.with_name(out.name+".receipt.json"),receipt)
    print(count,dict(statuses),"mode differences",mismatch)
    return int(bool(mismatch))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("build","app","fda","manifest","weights","source","overlay","context-overlay","source-overlay",
                 "fda3","ud-index","seg-weights","computation"):
        p.add_argument("--"+name,type=Path)
    for name in ("inputs","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--mode",choices=("off","counters","targeted","full"),default="off")
    for name in ("paired","rollback","only-grammar","disable-seg-feedback"):
        p.add_argument("--"+name,action="store_true")
    for name,value in (("shard",0),("shards",1),("limit",0),("budget",2048),("beam",16),("cap",1300)):
        p.add_argument("--"+name,type=int,default=value)
    raise SystemExit(run(p.parse_args()))
