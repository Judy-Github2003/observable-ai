"""Codex, 2026-12-02. Pair frozen SL01 and SS02 outcomes by case and construction family."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
import json
from pathlib import Path
import random
import sys

from score_frozen import answer_result,digest,execution_trace,graph,is_blocked_positive,rows,structural_full


def judged(reference,view,old_score,fold):
    status=bool(view["accepted"])
    if "graph" in reference:
        want=reference["graph"]
        is_strict=reference.get("legacy_projection",True)
        if is_strict:
            exact=lambda value:old_score.full(want,graph(value))
        else:
            exact=lambda value:structural_full(want,graph(value),old_score.normalize_operator,fold)
        matches_selected=exact(view["graph"])
        facts={"forced_top1":exact(view["top1"]),"retained_oracle":any(exact(p) for p in view["retained"]),
               "accepted_correct":status and matches_selected,"accepted_wrong":status and not matches_selected,
               "search_limited":view["search_limited"]}
        if "generated" in view:
            facts["generated_oracle"]=any(exact(p) for p in view["generated"])
        kind="strict_graph" if is_strict else "structural_graph"
        return {kind+"/"+field:bool(value) for field,value in facts.items()}
    if "answer" in reference:
        gold=reference["answer"]
        answer=view.get("answer")
        label, ok=answer_result(gold,answer,fold)
        state=view.get("state") or {}
        details={f"qa:{gold['mode']}/correct":ok}
        if gold["mode"]=="last_location":
            details["qa:answerable/unanswered"]=label=="unanswered_positive"
            details["qa:answerable/incorrect_answer"]=label=="wrong_positive"
            details["qa:answerable/memory_supported"]=(state.get("answer_status")=="OBSERVED_CONSENSUS" and ok)
        return details
    if "block_positive" in reference:
        attempts=execution_trace(view).get("memory",{}).get("assertion_attempts")
        result={"factivity/accepted_false_graph":is_blocked_positive(reference["block_positive"],view,fold)}
        if isinstance(attempts,list):
            result["factivity/location_projected_in_branch"]=any(
                step.get("frame") in {"located","place","contain"} and step.get("outcome")=="APPLIED"
                for world in attempts for step in world.get("asserted_paths",()))
        return result
    return {}


def paired(measured, seed):
    metrics={}
    for name, families in sorted(measured.items()):
        rows=[value for cases in families.values() for value in cases]
        total=len(rows)
        counts=Counter(rows)
        base=counts[(True,True)]+counts[(True,False)]
        follow=counts[(True,True)]+counts[(False,True)]
        terms=[(sum(b-a for a,b in values), len(values)) for values in families.values()]
        rng=random.Random(seed)
        samples=[]
        for _ in range(1600):
            draw=rng.choices(terms,k=len(terms))
            samples.append(sum(a for a,_ in draw)/sum(b for _,b in draw))
        samples.sort()
        metrics[name]={"paired_turns":total,"families":len(families),"baseline":base,"candidate":follow,
                       "improved_indicator":counts[(False,True)],"regressed_indicator":counts[(True,False)],
                       "delta_percentage_points":100*(follow-base)/total,
                       "descriptive_cluster_bootstrap95_delta_points":[100*samples[40],100*samples[1560]]}
    return metrics


def main():
    p=ArgumentParser(description=__doc__)
    for field in ("custody","legacy-benchmark","baseline","candidate","output"):
        p.add_argument("--"+field,type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.legacy_benchmark.resolve(strict=True)))
    import score as old_score
    from freeze import fold
    import score_frozen
    score_frozen.UNKNOWN_CLEAN={fold(value) for value in score_frozen.UNKNOWN}
    meta=json.loads((args.custody/"PUBLIC_CUSTODY.json").read_bytes())
    for filename, expected in meta["hashes"].items():
        if digest(args.custody/filename)!=expected:
            raise ValueError("Custody hash mismatch.")
    refs={r["id"]:r for r in rows(args.custody/"references.jsonl")}
    predictions=[]
    replay_hashes={}
    for arm in ("baseline","candidate"):
        path=getattr(args,arm)
        receipt=json.loads(path.with_suffix(".run.json").read_bytes())
        if receipt["input_sha256"]!=meta["hashes"]["inputs.jsonl"] or receipt["answer_sha256"]!=digest(path):
            raise ValueError("Replay hash mismatch.")
        if receipt["network_events"]:
            raise ValueError("A sealed prediction attempted network I/O.")
        replay_hashes[arm]=receipt["answer_sha256"]
        payload=rows(path)
        mapping={r["id"]:r for r in payload}
        if len(mapping)!=len(payload) or refs.keys()!=mapping.keys():
            raise ValueError("Paired replay membership mismatch.")
        predictions.append(mapping)
    outcomes=defaultdict(lambda:defaultdict(list))
    base, candidate=predictions
    for case_id,row in refs.items():
        reference=row["reference"]
        turns=reference.get("turns", [reference])
        a,b=base[case_id]["turns"],candidate[case_id]["turns"]
        if len(a)!=len(b) or len(a)!=len(turns):
            raise ValueError("Paired replay turn mismatch.")
        for standard,old,new in zip(turns,a,b):
            old_decision=judged(standard,old,old_score,fold)
            new_decision=judged(standard,new,old_score,fold)
            for key in old_decision.keys()&new_decision.keys():
                outcomes[key][row["group"]].append((bool(old_decision[key]),bool(new_decision[key])))
    report={"inputs_sha256":meta["hashes"]["inputs.jsonl"],"references_sha256":meta["hashes"]["references.jsonl"],
            "prediction_sha256":replay_hashes,"cases":len(refs),"confidence_method":
            "1,600 paired resamples by preregistered construction/question family, not IID turns; intervals are descriptive.",
            "indicator_note":"For accepted wrong, unanswered, limited and factivity projected outcomes a lower count is preferable.",
            "metrics":paired(outcomes,20261202)}
    with args.output.open("x",encoding="utf-8",newline="\n") as f:
        json.dump(report,f,indent=2,ensure_ascii=False)
        f.write("\n")
    print(json.dumps({key:value for key,value in report["metrics"].items()
                      if key in {"strict_graph/forced_top1","qa:last_location/correct","qa:unknown/correct"}},ensure_ascii=False))


if __name__=="__main__":
    main()
