"""Codex, 2026-12-02. Paired development replay for five independently removable knowledge groups."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
from statistics import fmean
import subprocess
import sys
from time import perf_counter

from replay_sl01 import digest, json_lines
from score_frozen import facets, structural_full

PLAYERS=("HowNet","COW","AS-SRL","scope-contracts","SS02-construction")
SWITCHES={"HowNet":("HowNet",),"COW":("COW",),"AS-SRL":("AS-SRL",),
          "scope-contracts":("scope-contracts","scope-constraints"),
          "SS02-construction":("new-construction",)}
PACKAGES={"semantic-conversion-02":"scvc02","semantic-solver-01":"solver01",
          "semantic-solver-02":"solver02","semantic-learning-01":"sl01"}
SETTINGS="SL01-KVA-DEVELOPMENT-v1"
TARGET_GRAPH=93
TARGET_NATIVE=7


def write_json(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(obj,out,ensure_ascii=False,indent=2,allow_nan=False)
        out.write("\n")


def write_rows(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for row in rows:
            out.write(json.dumps(row,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")


def sample(args):
    out=args.run/"cohort"
    out.mkdir(parents=True,exist_ok=False)
    labels=list(json_lines(args.labels))
    prompts={row["id"]:row["text"] for row in json_lines(args.prompts)}
    if len(labels)!=len(prompts) or set(prompts)!={row["id"] for row in labels}:
        raise ValueError("The labels and development prompts describe different membership.")
    ordered=sorted(labels,key=lambda row:sha256((SETTINGS+row["id"]).encode()).digest())
    queues=defaultdict(deque)
    for row in ordered:
        if row["references"]:
            queues[row["group"]].append(row)
    native=[row for row in ordered if row["origin"]=="AS-SRL" and row["local_labels"]
            and not row["references"]][:TARGET_NATIVE]
    chosen=[]
    keys=sorted(queues)
    while len(chosen)<TARGET_GRAPH and keys:
        for group in keys:
            chosen.append(queues[group].popleft())
            if len(chosen)==TARGET_GRAPH:
                break
        keys=[group for group in keys if queues[group]]
    if len(chosen)!=TARGET_GRAPH or len(native)!=TARGET_NATIVE:
        raise ValueError("The predeclared development sample size is unavailable.")
    chosen+=native
    write_rows(out/"inputs.jsonl",({"id":row["id"],"text":prompts[row["id"]]} for row in chosen))
    write_rows(out/"labels.jsonl",chosen)
    receipt={
        "protocol":SETTINGS,"cases":len(chosen),"strict_graph_units":TARGET_GRAPH,
        "native_partial_role_units":TARGET_NATIVE,"source_prompt_sha256":digest(args.prompts),
        "source_label_sha256":digest(args.labels),"sample_prompt_sha256":digest(out/"inputs.jsonl"),
        "sample_label_sha256":digest(out/"labels.jsonl"),
        "groups":dict(Counter(r["group"] for r in chosen)),
        "partitions":dict(Counter(r["split"] for r in chosen)),
        "source_origins":dict(Counter(r["origin"] for r in chosen)),
        "switches":SWITCHES,"new_SL01_contracts_enabled":False,
        "interpretation":"Development cohort balanced by recorded group. AS-SRL native cases are separately scored on observed role span only. No sealed prompts or receipts touch selection.",
    }
    write_json(out/"RECEIPT.json",receipt)
    print(json.dumps(receipt,ensure_ascii=False),flush=True)


def install(root):
    for research in PACKAGES:
        sys.path.insert(0,str(root/research))


def coalition(mask):
    return frozenset(name for index,name in enumerate(PLAYERS) if mask&(1<<index))


def evidence_flags(candidates):
    markers={"HowNet":("HOWNET-OPEN","HowNet KDML"),"COW":("COW-1.1","TYPE:COW:"),
             "AS-SRL":("AS-SRL","NATIVE:AS"),"scope-contracts":("scope-contract","unary-scope"),
             "SS02-construction":("OA:SS02:","SS02:","T:new-construction:")}
    records=[]
    for row in candidates:
        row={key:row.get(key) for key in ("graph","evidence","derivations")}
        blob=json.dumps(row,ensure_ascii=False)
        records.append({key for key,fragments in markers.items() if any(value in blob for value in fragments)})
    return sorted(set.union(set(),*records))


def match_options(layouts):
    values=set()
    for layout in layouts:
        for role, options in layout["domains"].items():
            for option in options:
                name=option["graph"].get("name")
                if name is not None:
                    values.add((layout["predicate"],tuple(layout["anchor"]),role,tuple(option["span"] or ()),name))
    return sorted(values)


def predict(args):
    install(args.research)
    socket=[]
    def deny(event,_):
        if event.startswith("socket."):
            socket.append(event)
            raise RuntimeError("KVA prediction denies network activity")
    sys.addaudithook(deny)

    from sl01.live import LearningEngine
    from sl01.params import SparseAdaGrad

    state=SparseAdaGrad.restore(json.loads(args.checkpoint.read_bytes()))
    prompts=list(json_lines(args.prompts))
    if any(set(row)!={"id","text"} for row in prompts):
        raise ValueError("Prediction accepts text and opaque ID only.")
    for mask in args.masks:
        active=coalition(mask)
        disabled=tuple(flag for key,flags in SWITCHES.items() if key not in active for flag in flags)
        engine=LearningEngine(args.source,overlay=args.overlay,context_overlay=args.context_overlay,
                              learned=state.weights,disabled=disabled,knowledge=False)
        answers=[]
        try:
            for prompt in prompts:
                layouts=[]
                engine.domain_observer=layouts.append
                started=perf_counter()
                result=engine.parse(prompt["text"],args.route,args.budget,diagnostic=True,beam=args.beam)
                elapsed=1000*(perf_counter()-started)
                retained=result["interpretations"]
                branches=result["trace"].get("branches",())
                observed=[branch["root_before_beam"] for branch in branches if "root_before_beam" in branch]
                generated={}
                for group in observed:
                    for item in group:
                        graph=item["graph"]
                        generated[json.dumps(graph,ensure_ascii=False,sort_keys=True)]=graph
                answers.append({"id":prompt["id"],"selected":retained[0]["graph"] if retained else None,
                                "generated":list(generated.values()) if observed else None,
                                "retained":[item["graph"] for item in retained],
                                "candidate_ids":[item["candidate_id"] for item in retained],
                                "local_options":match_options(layouts),
                                "decision_accepted":result["decision"]["accepted"],
                                "search_limited":result["decision"]["search_limited"],
                                "status":result["status"],"evidence_families":evidence_flags(retained),
                                "elapsed_ms":elapsed})
        finally:
            if engine.sources:
                engine.sources.close()
        suffix="restore" if args.restore else f"{mask:02d}"
        write_rows(args.run/f"coalition-{suffix}.jsonl",answers)
        print(json.dumps({"mask":mask,"groups":sorted(active),"cases":len(answers),
                          "socket_events":len(socket),"short_elapsed_seconds":sum(row["elapsed_ms"] for row in answers)/1000}),
              flush=True)
    if socket:
        raise RuntimeError("A runtime call attempted to use a socket.")


def freeze_runtime(source,dest):
    hashes={}
    for project,module in PACKAGES.items():
        original=source/project/module
        target=dest/project/module
        target.mkdir(parents=True,exist_ok=False)
        names=sorted(original.glob("*.py"))
        if project=="semantic-solver-02":
            names.append(original/"weights.json")
        if not names:
            raise ValueError("Missing runtime package "+project)
        for name in names:
            shutil.copyfile(name,target/name.name)
            observed=digest(target/name.name)
            if observed!=digest(name):
                raise ValueError("Runtime changed during KVA snapshot. Start a new isolated run.")
            hashes[f"{project}/{module}/{name.name}"]=observed
    return hashes


def replay(args):
    out=args.run/"replays"
    out.mkdir(exist_ok=False)
    runtime=out/"runtime"
    hashes=freeze_runtime(args.research,runtime)
    checkpoint=out/"checkpoint.json"
    shutil.copyfile(args.checkpoint,checkpoint)
    if digest(checkpoint)!=digest(args.checkpoint):
        raise ValueError("The requested W1 changed during snapshot.")
    prompts=args.run/"cohort"/"inputs.jsonl"
    expected=json.loads((args.run/"cohort"/"RECEIPT.json").read_bytes())["sample_prompt_sha256"]
    if digest(prompts)!=expected:
        raise ValueError("The development sample changed after preregistration.")
    started=perf_counter()
    options=["--research",str(runtime),"--run",str(out),"--prompts",str(prompts),
             "--checkpoint",str(checkpoint),"--route",args.route,"--budget",str(args.budget),"--beam",str(args.beam),
             "--source",str(args.source),"--overlay",str(args.overlay),"--context-overlay",str(args.context_overlay)]
    tasks=[]
    maximum=(1<<len(PLAYERS))-1
    try:
        for worker in range(args.workers):
            masks=list(range(worker,maximum+1,args.workers))
            log=(out/f"worker-{worker:02d}.log").open("x",encoding="utf-8")
            task=subprocess.Popen([shutil.which("python") or sys.executable,"-B","-X","utf8",
                                   str(Path(__file__).resolve()),"predict",*options,"--masks",*map(str,masks)],
                                   cwd=out,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            tasks.append((task,log))
        for task,_ in tasks:
            if task.wait(timeout=1200):
                raise ValueError("Coalition replay failed. See the affected worker log.")
    finally:
        for task,log in tasks:
            if task.poll() is None:
                task.kill()
                task.wait()
            log.close()
    log=out/"restore.log"
    with log.open("x",encoding="utf-8") as stream:
        subprocess.run([shutil.which("python") or sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),
                        "predict",*options,"--masks",str(maximum),"--restore"],cwd=out,stdin=subprocess.DEVNULL,
                       stdout=stream,stderr=subprocess.STDOUT,timeout=450,check=True)
    write_json(out/"REPLAY.json",{"coalition_count":maximum+1,"observed_pairs":(maximum+1)*100,
              "restore_pairs":100,"mask_players":PLAYERS,"runtime_sha256":hashes,"route":args.route,
              "budget":args.budget,"beam":args.beam,"weight_sha256":digest(checkpoint),"prompt_sha256":expected,
              "network_audit_in_prediction_processes":True,"elapsed_s":perf_counter()-started,
              "reply_sha256":{path.name:digest(path) for path in sorted(out.glob("coalition-*.jsonl"))}})
    print(json.dumps({"coalitions":maximum+1,"observed_pairs":(maximum+1)*100,"restore_pairs":100,
                      "elapsed_s":perf_counter()-started}),flush=True)


def equality(reference,got,normalize,fold):
    if not isinstance(got,dict):
        return False
    if reference.get("predicate")=="see" and "agent" in reference["roles"]:
        reference={"predicate":"see","roles":{("experiencer" if role=="agent" else role):value
                                               for role,value in reference["roles"].items()}}
    if "operator" in reference:
        expected, actual=reference["args"],got.get("args",())
        return (normalize(reference["operator"])==normalize(got.get("operator")) and len(expected)==len(actual)
                and all(equality(a,b,normalize,fold) for a,b in zip(expected,actual)))
    return structural_full(reference,got,normalize,fold)


def f1_facets(standard,observed,fold,normalize):
    actual=facets(observed,fold,normalize)
    desired=facets(standard,fold,normalize)
    active=[category for category in desired if desired[category] or actual[category]]
    return sum(2*len(desired[c]&actual[c])/(len(desired[c])+len(actual[c])) for c in active)/len(active)


def metrics(row, reference, normalize, fold):
    result={
        "elapsed_ms":row["elapsed_ms"],"limited":float(row["search_limited"]),
        "retained_count":len(row["retained"]),
    }
    for key in PLAYERS:
        result["retained_evidence:"+key]=float(key in row["evidence_families"])
    if not reference["references"]:
        options=set((pred,tuple(anchor),role,tuple(span),fold(name))
                    for pred,anchor,role,span,name in row["local_options"])
        gold=reference["local_labels"]
        result["native_role_domain_recall"]=sum((label["predicate"],tuple(label["anchor"]),label["role"],
            tuple(label["span"]),fold(label["references"][0]["name"])) in options for label in gold)/len(gold)
        return result
    expected=reference["references"]
    qualifies=lambda got: any(equality(ref,got,normalize,fold) for ref in expected)
    first=qualifies(row["selected"])
    accepted=row["decision_accepted"]
    result.update(
        forced_top1=float(first), retained_oracle=float(any(qualifies(p) for p in row["retained"])),
        accepted_correct=float(accepted and first), accepted_wrong=float(accepted and not first),
        facet_f1=max(f1_facets(ref,row["selected"],fold,normalize) for ref in expected),
        root_generation_observed=float(row["generated"] is not None),
    )
    if row["generated"] is not None:
        result["generated_oracle"]=float(any(qualifies(p) for p in row["generated"]))
    return result


def bounds(samples):
    ordered=sorted(samples)
    return [ordered[int(len(samples)*q)] for q in (.025,.975)]


def attribution(attr, measured, clusters, seed=20261202):
    masks=len(measured)
    ids=set.intersection(*(set(table) for table in measured))
    if not ids:
        return None
    result=attr(PLAYERS,{coalition(mask):fmean(measured[mask][case] for case in sorted(ids))
                          for mask in range(masks)})
    individual={case:attr(PLAYERS,{coalition(mask):measured[mask][case] for mask in range(masks)}) for case in sorted(ids)}
    grouped=defaultdict(list)
    for case in sorted(ids):
        grouped[clusters[case]].append(case)
    cluster_ids=sorted(grouped)
    randomizer=random.Random(seed)
    boot={name:[] for name in (*PLAYERS,"full_minus_empty")}
    for _ in range(1000):
        draw=[case for key in randomizer.choices(cluster_ids,k=len(cluster_ids)) for case in grouped[key]]
        for name in PLAYERS:
            boot[name].append(fmean(individual[case]["shapley"][name] for case in draw))
        boot["full_minus_empty"].append(fmean(individual[case]["gain"] for case in draw))
    return {**result,"cases":len(ids),"independent_resampling_groups":len(grouped),
            "paired_cluster_bootstrap95":{name:bounds(samples) for name,samples in boot.items()}}


def score(args):
    out=args.run/"replays"
    install(out/"runtime")
    from sl01.kva_exact import attribute

    sys.path.insert(0,str(args.benchmark))
    from score import normalize_operator
    from freeze import fold

    verify=json.loads((args.run/"cohort"/"RECEIPT.json").read_bytes())
    labels_path=args.run/"cohort"/"labels.jsonl"
    if digest(labels_path)!=verify["sample_label_sha256"]:
        raise ValueError("KVA labels changed after preregistration.")
    labels={row["id"]:row for row in json_lines(labels_path)}
    count=1<<len(PLAYERS)
    all_names=set(labels)
    reads=[]
    replay_doc=json.loads((out/"REPLAY.json").read_bytes())
    for mask in range(count):
        key=f"coalition-{mask:02d}.jsonl"
        path=out/key
        if digest(path)!=replay_doc["reply_sha256"][key]:
            raise ValueError("Coalition response changed: "+key)
        rows=list(json_lines(path))
        matching={row["id"]:row for row in rows}
        if set(matching)!=all_names or len(rows)!=len(all_names):
            raise ValueError("Coalition membership changed: "+key)
        reads.append(matching)
    restore=out/"coalition-restore.jsonl"
    if digest(restore)!=replay_doc["reply_sha256"][restore.name]:
        raise ValueError("Restoration response changed.")
    snap=lambda row:{key:value for key,value in row.items() if key!="elapsed_ms"}
    recovery={row["id"]:snap(row) for row in json_lines(restore)}
    restored=recovery=={key:snap(row) for key,row in reads[-1].items()}
    if not restored:
        raise ValueError("Clean-process restoration diverged.")
    outputs=[{key:metrics(row,labels[key],normalize_operator,fold) for key,row in read.items()} for read in reads]
    names=sorted({key for group in outputs for values in group.values() for key in values})
    all_stats={name:attribution(attribute,[{case:values[name] for case,values in group.items() if name in values}
                                           for group in outputs],{key:row["cluster"] for key,row in labels.items()})
               for name in names}
    states=[]
    final=reads[-1]
    for mask,read in enumerate(reads):
        observations=outputs[mask]
        states.append({"mask":mask,"active":sorted(coalition(mask)),
                       "candidate_set_changed_vs_full":sum(set(row["candidate_ids"])!=set(final[key]["candidate_ids"])
                                                            for key,row in read.items()),
                       "forced_identity_changed_vs_full":sum((row["candidate_ids"] or [None])[0]!=(final[key]["candidate_ids"] or [None])[0]
                                                              for key,row in read.items()),
                       "interventions":{measure:{
                              "sum":sum(one.get(measure,0) for one in observations.values()),
                              "observed":sum(measure in one for one in observations.values())}
                                 for measure in names}})
    report={"protocol":SETTINGS,"units":100,"set_count":count,"coalition_requests":count*100,
            "restore_requests":len(recovery),"restored_semantics_exactly":restored,
            "activation_eda":"retained_evidence metrics are coarse markers of retained graph/proof identity, not correctness or complete invocation counts",
            "intervention":"Frozen W1 and same text/budget. Sources are removed from candidate generation and ranking via existing switches. No refitting in this estimand.",
            "bootstrap":"1,000 paired cluster resamples of measured per-case exact Shapley values; finite fit-informed development sample, not independent validation.",
            "scope_intervention":"Disables SCVC02 scope contracts and SS01 scope constraints. The separate SS02-construction switch controls its compiled frames and recursive scope proposals. New SL01 contracts remain disabled in all arms.",
            "ranking_note":"Generated oracle restricted to the paired intersection of observable root traces, with root trace coverage separate.",
            "cohort":verify,"replay":replay_doc,"attributes":all_stats,"coalitions":states}
    write_json(args.output,report)
    core={name:{"empty":all_stats[name]["empty"],"full":all_stats[name]["full"],"shapley":all_stats[name]["shapley"]}
          for name in ("forced_top1","retained_oracle","facet_f1","native_role_domain_recall")}
    print(json.dumps({"restored":restored,"core":core},ensure_ascii=False),flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("sample","predict","replay","score"))
    for name in ("run","prompts","labels","research","checkpoint","source","overlay","context-overlay","output","benchmark"):
        parser.add_argument("--"+name,type=Path,required=name=="run")
    parser.add_argument("--masks",nargs="+",type=int,default=[])
    parser.add_argument("--route",default="b",choices=("a","b","joint"))
    parser.add_argument("--budget",default=768,type=int)
    parser.add_argument("--beam",default=16,type=int)
    parser.add_argument("--workers",default=4,type=int)
    parser.add_argument("--restore",action="store_true")
    args=parser.parse_args()
    {"sample":sample,"predict":predict,"replay":replay,"score":score}[args.stage](args)


if __name__=="__main__":
    main()
