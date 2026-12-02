"""Codex, 2026-12-02. Fit only development labels on fresh parser observations."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from json import dumps, loads
from pathlib import Path
from time import perf_counter
import sys

from capture_live import RESEARCH, file_hash, records
sys.path.insert(0,str(RESEARCH/"semantic-conversion-01"/"benchmark"))
from score import full, normalize_operator
from sl01.losses import best_reference
from sl01.objectives import Choice
from sl01.offline import capture_groups
from sl01.params import SparseAdaGrad
from sl01.training import Group, evaluate, fit_epoch
from sl01.role_forest import compile_role_forest, UnfactorableRoleForest


def strict(gold, predicted):
    if not isinstance(gold,dict) or not isinstance(predicted,dict):
        return False
    if "operator" in gold:
        left=gold["args"]
        right=predicted.get("args",())
        return (normalize_operator(gold["operator"])==normalize_operator(predicted.get("operator"))
                and len(left)==len(right) and all(strict(a,b) for a,b in zip(left,right)))
    if "predicate" in gold:
        return full(gold,predicted)
    return "name" in gold and gold["name"]==predicted.get("name")


def qualifies(case, graph):
    return any(strict(g,graph) for g in case["references"])


def local_forest(label,row):
    ref=next(iter(label["references"]),{})
    native=label["local_labels"]
    frame=ref.get("predicate") if ref else (native[0]["predicate"] if native else None)
    if not frame:
        return None
    matching=[item for item in row.get("role_layouts",()) if item["predicate"]==frame]
    if native:
        anchors={tuple(l["anchor"]) for l in native if l["predicate"]==frame}
        if len(anchors)!=1:
            return None
        matching=[item for item in matching if tuple(item["anchor"]) in anchors]
    if not matching or len({tuple(item["anchor"]) for item in matching})!=1:
        return None
    # Project attached role values only for a single observed predicate
    # occurrence. A value projection never invents role-span annotation.
    candidates=[]
    for item in matching:
        constraints={}
        for role,options in item["domains"].items():
            gold=ref.get("roles",{}).get(role)
            info=next((l for l in native if l["predicate"]==frame and l["role"]==role),None)
            if role=="experiencer" and gold is None and frame=="see":
                gold=ref.get("roles",{}).get("agent")
            if info:
                gold=info["references"][0]["name"]
            if not isinstance(gold,str):
                continue
            constraints[role]={
               option["id"] for option in options if option["graph"].get("name")==gold
               and (not info or list(option["span"] or [])==info["span"])}
        if not constraints:
            continue
        candidates.append((sum(bool(v) for v in constraints.values()),len(constraints),item,constraints))
    if not candidates:
        return None
    _,_,item,constraints=max(candidates,key=lambda choice:choice[:2])
    try:
        return compile_role_forest(item["domains"],predicate=frame,construction=item["construction"],
                                   anchor=item["anchor"],labels=constraints)
    except UnfactorableRoleForest:
        return None


def coded_features(rows, minimum):
    support=Counter()
    for group in rows:
        if group.split=="fit":
            support.update({key for choice in group.choices for key in choice.features})
    allowed={key for key,n in support.items() if n>=minimum}
    clean=[replace(group,choices=tuple(replace(c,features={k:v for k,v in c.features.items() if k in allowed})
           for c in group.choices)) for group in rows]
    return clean,support,allowed


def build(labels, path, objective):
    groups=[]
    totals=defaultdict(Counter)
    timings=[]
    per_case={}
    found=set()
    forests=[]
    for shard in sorted(path.glob("capture-*.jsonl")):
        for row in records(shard):
            ident=row["id"]
            if ident in found:
                raise ValueError("duplicated capture input")
            found.add(ident)
            label=labels[ident]
            if label["split"] not in {"fit","tune","calibration"}:
                raise ValueError("forbidden training split")
            choices=[]
            diag=totals[label["split"]]
            timings.append(row["elapsed_ms"])
            forest=local_forest(label,row)
            if forest:
                forests.append((label["split"],forest,"native_span" if label["local_labels"] else "projected_role_value"))
            if label["references"]:
                diag["targets"]+=1
                for r in row["rows"]:
                    projection=best_reference(label["references"],r["graph"],label["observed_layers"])
                    if projection:
                        good=qualifies(label,r["graph"])
                        error=0. if good else max(.04,projection["loss"])
                        choices.append(Choice(r["id"],r["features"],r["offset"],error,good))
                groups.append(Group(ident+":root",label["cluster"],label["split"],"root",
                                    tuple(choices),objective=objective))
                top=qualifies(label,row["forced_graph"])
                correct_pool=[r for r in row["retained"] if qualifies(label,r)]
                generated=row["generated"]
                root_correct=any(qualifies(label,r) for r in generated) if generated is not None else None
                diag.update(top_correct=top,oracle=bool(correct_pool),accepted=row["accepted"],
                            accepted_correct=row["accepted"] and qualifies(label,row["accepted_graph"]),
                            accepted_wrong=row["accepted"] and not qualifies(label,row["accepted_graph"]),
                            generated_seen=root_correct is not None,generated_correct=bool(root_correct),
                            root_capture_capped=row["generated_scan_capped"],search_limited=row["scope_budget_limited"],
                            missing_top=row["forced_graph"] is None)
                strongest=row["rows"][0] if row["rows"] else None
                if not top and correct_pool:
                    tied=any(q["features"]==strongest["features"] and q["offset"]==strongest["offset"]
                             and qualifies(label,q["graph"]) for q in row["rows"]) if strongest else False
                    diag["feature_offset_collision" if tied else "wrong_rank"]+=1
                elif not correct_pool:
                    reason="lost_retention" if root_correct else "generation_unobserved" if root_correct is None else "no_observed_correct_root"
                    diag[reason]+=1
                per_case[ident]={"candidate_hash":row["candidate_hash"],"top_correct":top,
                                  "best_id":row["best_id"],"oracle":bool(correct_pool)}
            else:
                parsed={"sl01_capture":row.get("sl01_capture",{}),"interpretations":[]}
                local=[group for group in capture_groups(label,parsed) if group.stage!="root"]
                groups.extend(local)
                diag["native_inputs"]+=1
                diag["native_annotations"]+=len(label["local_labels"])
                diag["native_domains"]+=len(local)
                diag["native_domains_with_gold"]+=sum(any(c.gold for c in group.choices) for group in local)
                diag["native_inputs_with_alignment"]+=bool(local)
    if found!=labels.keys():
        raise ValueError("capture and development reference membership differ")
    timings.sort()
    return groups,totals,per_case,forests,{str(q):timings[min(len(timings)-1,int(q*len(timings)))] for q in (.5,.95,.99)}


def fit_forest(forests,state,allowed):
    gradient=defaultdict(float)
    counts=Counter()
    loss=0.
    for split,forest,scope in forests:
        result=forest.evaluate_nll(state.weights)
        counts[f"{split}:{scope}:{result['status']}"]+=1
        values=result.get("gradient") or {}
        if split!="fit" or not values:
            continue
        counts["fit_with_gradient"]+=1
        loss+=float(result.get("loss",0.))
        for name,value in values.items():
            if name in allowed:
                gradient[name]+=value
    size=max(1,counts["fit_with_gradient"])
    change=state.update({k:.25*v/size for k,v in gradient.items()}) if gradient else ()
    return {"counts":counts,"fit_local_nll_sum":loss,"touched":len(change)}


def main():
    p=ArgumentParser(description=__doc__)
    for k in ("capture","labels","checkpoint-in","checkpoint-out","report","previous"):
        p.add_argument("--"+k,type=Path,required=k in {"capture","labels","report"})
    p.add_argument("--objective",choices=("nll","risk"),default="nll")
    p.add_argument("--epochs",type=int,default=1)
    p.add_argument("--min-support",type=int,default=6)
    p.add_argument("--lr",type=float,default=.0175)
    p.add_argument("--bound",type=float,default=.12)
    args=p.parse_args()
    start=perf_counter()
    labels={r["id"]:r for r in records(args.labels)}
    state=(SparseAdaGrad.restore(loads(args.checkpoint_in.read_bytes())) if args.checkpoint_in
           else SparseAdaGrad(lr=args.lr,l2=.035,bound=args.bound))
    capture=loads((args.capture/"REPLAY.json").read_bytes())
    if args.checkpoint_in and capture["frozen_checkpoint"]!=state.snapshot()["sha256"]:
        raise ValueError("input checkpoint and real parser capture disagree")
    groups,metrics,per_case,forests,timings=build(labels,args.capture,args.objective)
    groups,support,allowed=coded_features(groups,args.min_support)
    before=evaluate(groups,state.weights)
    progress=[]
    for _ in range(args.epochs):
        row=fit_epoch(groups,state,seed=20261202+state.step,batch_size=48)
        row["factored_role_updates"]=fit_forest(forests,state,allowed)
        progress.append(row)
    after=evaluate(groups,state.weights)
    output=state.snapshot()
    if args.checkpoint_out:
        with args.checkpoint_out.open("x",encoding="utf-8",newline="\n") as f:
            f.write(dumps(output,ensure_ascii=False,indent=2)+"\n")
    gain={}
    if args.previous:
        earlier=loads(args.previous.read_bytes())
        if set(earlier)!=set(per_case):
            raise ValueError("different cases across paired replays")
        for split in ("fit","tune","calibration"):
            pool=[ident for ident in per_case if labels[ident]["split"]==split]
            gain[split]={"matched":len(pool),"candidate_sets_changed":sum(earlier[ident]["candidate_hash"]!=per_case[ident]["candidate_hash"] for ident in pool),
                         "top_choice_changed":sum(earlier[ident]["best_id"]!=per_case[ident]["best_id"] for ident in pool),
                         "correct_wins":sum(per_case[ident]["top_correct"] and not earlier[ident]["top_correct"] for ident in pool),
                         "correct_losses":sum(earlier[ident]["top_correct"] and not per_case[ident]["top_correct"] for ident in pool)}
    args.report.with_suffix(".private-cases.json").write_text(dumps(per_case,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    registry={ident:{"fit_groups_observed":support[ident],"value":val} for ident,val in output["weights"].items() if ident in allowed}
    receipt={"objective":args.objective,"replayed_runtime":capture,"labels_sha256":file_hash(args.labels),
             "actual_runtime_metrics":metrics,"latency_ms":timings,"fixed_pool_before":before,
             "fixed_pool_after":after,"paired_regeneration":gain,"optimization":progress,
             "checkpoint_sha256":output["sha256"],"sparse_registry":registry,"fit_seconds":perf_counter()-start}
    args.report.write_text(dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(dumps({k:receipt[k] for k in ("actual_runtime_metrics","paired_regeneration","optimization","checkpoint_sha256")},ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
