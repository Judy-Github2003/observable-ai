"""Codex, 2026-12-03. Validate a frozen independent POS model on the live audited index."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
import json

from train_pos import (PosModel, checksum, dump, measure, tune_panel)
from sse02.runtime import open_environment


def trace_parity(model, cases):
    results=[]
    for ordinal,(_,tokens,_) in enumerate(cases):
        modes=(False,True) if ordinal%2==0 else (True,False)
        timings={}
        outputs={}
        for observed in modes:
            start=perf_counter()
            out=model.analyze(tokens,observe=observed)
            timings[observed]=1000*(perf_counter()-start)
            outputs[observed]=[{k:v for k,v in t.items() if k!="pos_trace"} for t in out]
        results.append((outputs[False]==outputs[True],timings[False],timings[True]))
    if not all(row[0] for row in results):
        raise ValueError("observation changed functional POS predictions")
    return {"paired_cases":len(results),"functionally_equal":sum(row[0] for row in results),
            "method":"alternating off/on-first with token contexts recomputed",
            "median_ms_off":median(row[1] for row in results),"median_ms_on":median(row[2] for row in results),
            "median_paired_overhead_ms":median(row[2]-row[1] for row in results)}


def main():
    p=ArgumentParser(description=__doc__)
    for arg in ("build","index","model","untrained","input","reference","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    started=perf_counter()
    with open_environment(a.build,lex_index=a.index,pos_model=a.model) as env:
        candidates,excluded=tune_panel(a.input,a.reference,env.lex,set())
        model=env.model
        base=PosModel.load(a.untrained)
        if base.counts!=model.counts or base.weights:
            raise ValueError("untuned arm differs in dictionary counts or already has learned weights")
        dictionary,d0=measure(candidates,model,"dictionary",record=True)
        untuned,d1=measure(candidates,model,"untuned",record=True)
        trained,d2=measure(candidates,model,"trained",record=True)
        withdrawal,w1=measure(candidates,base,"untuned",record=True)
        restored,w2=measure(candidates,PosModel.load(a.model),"trained",record=True)
        if withdrawal!=untuned or restored!=trained or d1!=w1 or d2!=w2:
            raise ValueError("exact per-token restoration failed")
        compare=lambda old: dict(Counter(f"{x[2]}->{y[2]}" for x,y in zip(old,d2,strict=True)))
        artifact={"method":"Same authored tune cases, fixed tokenization, actual local immutable index and E3 assets. POS conjectures never authorize grammar.",
            "scope":"POS-only comparison, no examination references, weights never selected or changed here",
            "assets":env.meta,"ids_scored":len(candidates),"excluded":excluded,
            "dictionary":dictionary,"untuned":untuned,"trained":trained,
            "exact_withdrawal":True,"exact_restoration":True,
            "dictionary_transitions":compare(d0),"untuned_transitions":compare(d1),
            "trace_cost":trace_parity(model,candidates[:48]),
            "source_usage":dict(env.index.counters),"input_sha256":checksum(a.input),
            "reference_sha256":checksum(a.reference),"whole_pass_seconds":perf_counter()-started}
        if env.meta.get("network_attempts"):
            raise RuntimeError("runtime attempted a socket")
        dump(a.out,artifact)
        print(json.dumps({k:artifact[k]["sample_tokens"] for k in ("dictionary","untuned","trained")}))


if __name__=="__main__":
    main()
