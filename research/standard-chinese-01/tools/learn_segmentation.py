"""Codex, 2026-12-03. Optimize real bounded lattice alternatives with inherited SparseAdaGrad."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gzip_open
from hashlib import sha256
from math import exp, log, sqrt
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import digest, line, local_assets, read, rows, save, sha
from stcn.lexical import Lexicon
from stcn.runtime import open_runtime
from stcn.segment import DEFAULT_WEIGHTS, segment


def domain(text,tokens,lexicon,weights,k):
    want = tuple((t["start"],t["end"]) for t in tokens)
    paths = segment(text,lexicon,weights=weights,k=k)
    labels = [tuple((t["start"],t["end"]) for t in candidate["tokens"]) == want for candidate in paths]
    return paths,labels


def objective(paths, labels):
    if not any(labels):
        return None
    shift = max(row["score"] for row in paths)
    masses = [exp(row["score"]-shift) for row in paths]
    joint = sum(masses)
    positive = sum(weight for weight,flag in zip(masses,labels) if flag)
    if not positive:
        return None
    grads = Counter()
    for value,row,flag in zip(masses,paths,labels):
        coefficient = value/joint - (value/positive if flag else 0.)
        for key, count in row["features"].items():
            grads[key] += coefficient*count
    return log(joint/positive),{k:v for k,v in grads.items() if abs(v)>1e-14}


def membership(data, limit):
    return sorted(data,key=lambda row:sha256(row["id"].encode()).digest())[:limit]


def run(args):
    started = perf_counter()
    args.out.mkdir(parents=True,exist_ok=False)
    input_rows = membership(list(rows(args.inputs)),args.limit)
    old = read(args.previous) if args.previous else {}
    with open_runtime(local_assets(args.build)) as (engine, assets, upstream, sockets):
        from sl01.params import SparseAdaGrad
        # The inherited optimizer operates on offsets around the original feature weights.
        optimizer = SparseAdaGrad.restore(old) if old else SparseAdaGrad(lr=.11,l2=.025,bound=1.6)
        changed = defaultdict(float)
        metrics = Counter()
        loss = 0.
        lex = Lexicon(engine=engine,ud_index=args.ud_index)
        weights = dict(DEFAULT_WEIGHTS)
        for key,value in optimizer.weights.items():
            weights[key] = DEFAULT_WEIGHTS.get(key,0.) + value
        with gzip_open(args.out/"SAMPLES.private.jsonl.gz","xt",encoding="utf8",newline="\n") as file:
            for item in input_rows:
                # Labels are used here, in the supervised optimizer, never in the predictor.
                tokens = item["tokens"]
                paths, labels = domain(item["text"],tokens,lex,weights,args.k)
                metrics["cases"] += 1
                metrics["top1"] += labels[0] if labels else False
                metrics["in_domain"] += any(labels)
                refs = {(x["start"],x["end"]) for x in tokens}
                pred = {(x["start"],x["end"]) for x in paths[0]["tokens"]} if paths else set()
                metrics["tp_spans"]+=len(refs & pred)
                metrics["ref_spans"]+=len(refs)
                metrics["pred_spans"]+=len(pred)
                evaluated = objective(paths,labels)
                if evaluated is None:
                    line(file,{"case":item["id"],"status":"NO_GOLD_IN_DOMAIN","paths":len(paths)})
                    continue
                value, grad = evaluated
                loss += value
                metrics["nonzero"] += bool(grad)
                for key,g in grad.items():
                    changed[key] += g
                line(file,{"case":item["id"],"status":"LOSS_COMPUTED","paths":len(paths),
                           "loss":value,"gradient":grad,"gradient_l2":sqrt(sum(g*g for g in grad.values())),
                           "positive_positions":[i for i,v in enumerate(labels) if v],
                           "feature_paths_sha256":digest([p["features"] for p in paths])})
        if args.update:
            den = max(1,metrics["in_domain"])
            gradient = {key:g/den for key,g in changed.items() if abs(g)>1e-14}
            before = dict(optimizer.weights)
            if gradient:
                optimizer.update(gradient)
            final = optimizer.snapshot()
            model = {**DEFAULT_WEIGHTS, **{key:DEFAULT_WEIGHTS.get(key,0.)+value for key,value in optimizer.weights.items()}}
            save(args.out/"MODEL.json",model)
            save(args.out/"OPTIMIZER.json",final)
            metrics["changed_weights"] = sum(before.get(k,0.)!=v for k,v in optimizer.weights.items())
        if sockets:
            raise ValueError("Local boundary learning attempted a socket")
    summary = {"cases":len(input_rows),"metrics":metrics,"objective_sum":loss,
               "mean_observed_nll":loss/metrics["in_domain"] if metrics["in_domain"] else None,
               "span_f1":2*metrics["tp_spans"]/(metrics["pred_spans"]+metrics["ref_spans"]),
               "seconds":perf_counter()-started,"configured_k":args.k,"updated":args.update,
               "inputs_sha256":sha(args.inputs),"initial_optimizer_sha256":sha(args.previous) if args.previous else None,
               "sample_file_sha256":sha(args.out/"SAMPLES.private.jsonl.gz"),"assets":assets,
               "pin_lex_train_overlay":sha(args.ud_index)}
    if args.update:
        summary["parameter_sha256"] = sha(args.out/"MODEL.json")
        summary["optimizer_sha256"] = sha(args.out/"OPTIMIZER.json")
    save(args.out/"RECEIPT.json",summary)
    print(dict(metrics),round(summary["span_f1"],5),summary["mean_observed_nll"])


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    for flag in ("build","ud-index","inputs","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    p.add_argument("--previous",type=Path)
    p.add_argument("--update",action="store_true")
    p.add_argument("--limit",type=int,default=360)
    p.add_argument("--k",type=int,default=16)
    run(p.parse_args())
