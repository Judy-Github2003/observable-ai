"""Codex, 2026-12-03. Execute FDA02/03 and KVA interventions on disjoint development evidence."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from hashlib import file_digest,sha256
from pathlib import Path
from statistics import median
from time import perf_counter
import gzip
import json
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.runtime import analyze_reference,open_environment,predict
from sse.assets import digest,rows,save,sha
from sse.grammar_rules import FRAMES
from grade import FROZEN_GRADE,scheme


def prompt(row):
    return {k:row[k] for k in ("id","text","tokens")}


def comparable(ref,result,example):
    record=scheme(ref,result,example)
    key_fields={"kind","subject","predicate","objects","roles","scopes","unknowns"}
    target=record["dimensions"]["status"] and all(ok for k,ok in record["dimensions"].items() if k in key_fields)
    return bool(target),record


def typed_ref(row):
    obj=row["object"]
    labels=row["pos"]
    def nominal(i):
        return ("nominal",(i,"N",labels[i]))
    i=obj["predicate"]
    predicate=("verbal",(i,"VERB","VERB"))
    for marker,k in obj["markers"].items():
        if marker=="aspect":
            predicate=("predicate-aspect",predicate,(k,"ASP","PART"))
        elif marker=="neg":
            predicate=("predicate-negation",(k,"NEG","ADV"),predicate)
        elif marker=="wish":
            predicate=("predicate-modal",(k,"MOD","AUX"),predicate)
        else:
            raise ValueError("undeclared reference marker")
    s=nominal(obj["subject"])
    if obj["object"] is None:
        tree=("bare-sv",s,predicate)
    else:
        tree=("nominal-vp",s,("object",predicate,nominal(obj["object"])))
    for k in obj["punctuation"]:
        tree=("sentence-ending",tree,(k,"END","PUNCT"))
    return tree


def jsonl(fp,record):
    fp.write(json.dumps(record,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")


def run(args,env,fp):
    from fda2.causal import Trial,assess
    from sl01.kva_exact import attribute,subsets
    source={r["id"]:r for r in rows(args.input)}
    refs={r["id"]:r for r in rows(args.reference)}
    selection=json.loads(args.panel.read_bytes())
    phases={kind:[source[item["id"]] for item in selection[kind]]
            for kind in ("failure","success","negative")}
    profiles=("L0","L1","L2","L3","L4","L5")
    counts=defaultdict(Counter)
    opportunity_blocks=Counter()
    treatment_causes=Counter()
    timing=[{},{}]
    care=[]

    def evaluate(row, label, **options):
        result=predict(row,env,**options)
        value={"case_id":row["id"],"label":label,"trace_id":result["trace_id"],
            "admission":result["admission"],"latency_ms":result["latency_ms"],
            "structure":FROZEN_GRADE.signature(result),"trace":result.get("observation")}
        jsonl(fp,value)
        return result

    for k,cohort in phases.items():
        for row in cohort:
            ref=refs[row["id"]]
            arms={}
            for profile in profiles:
                result=evaluate(row,profile,profile=profile,observe=True)
                good,judged=comparable(ref,result,row)
                arms[profile]=(result,good,judged)
                counts[profile].update({k+"/cases":1,k+"/target":good,k+"/accept":result["admission"]["status"]=="ACCEPT",
                  k+"/reject":result["admission"]["status"]=="REJECT",k+"/checked_pos":len(judged["pos_contract"]),
                  k+"/correct_context_pos":sum(t["context"] for t in judged["pos_contract"]),
                  k+"/candidate_pos":sum(t["recall"] for t in judged["pos_contract"])})
                if profile=="L5" and not good:
                    opportunity_blocks.update(result["admission"]["reason_codes"])
            opened=arms["L5"][0]
            chart=opened.get("observation",{}).get("objects",{}).get("stage_chart",{})
            if isinstance(chart,dict):
                opportunity_blocks["L5_selected_by_validator"]+=bool(chart.get("selected"))
                opportunity_blocks["L5_chart_truncated"]+=bool(chart.get("truncated"))
            if k=="failure":
                before=arms["L3"][0]
                sham=evaluate(row,"sham",profile="L3",observe=True,disabled=("unregistered-sham-switch",))
                restored=evaluate(row,"restore",profile="L3",observe=True)
                negative=evaluate(row,"budget-negative",profile="L5",observe=True,budget=1)
                baseline="same sentence, aligned boundaries and reference target under license switch"
                invariant={"id":row["id"],"input":digest(row),"definition":baseline}
                variants=[before,opened,sham,restored,negative]
                trials=[
                    Trial.observed(label,invariant,result["trace_id"],result["trace_id"]+"/"+label,
                         target=comparable(ref,result,row)[0],safe=not any(c.get("verified_fact") for c in result["cores"]))
                    for label,result in zip(("baseline","treatment","sham","restore","negative"),variants,strict=True)]
                causal=assess(*trials,cause="KNOWLEDGE_NOT_ACTIVATED",local=False,definition=baseline)
                treatment_causes[causal["grade"]]+=1
                whole=None
                if not arms["L0"][1] and arms["L5"][1]:
                    old=arms["L0"][0]
                    blind=evaluate(row,"joint-sham",profile="L0",observe=True,disabled=("unregistered-sham-switch",))
                    again=evaluate(row,"joint-restore",profile="L0",observe=True)
                    joint=[old,opened,blind,again,negative]
                    joint_trials=[Trial.observed(label,invariant,result["trace_id"],result["trace_id"]+"/joint/"+label,
                                      target=comparable(ref,result,row)[0],safe=not any(c.get("verified_fact") for c in result["cores"]))
                                  for label,result in zip(("baseline","treatment","sham","restore","negative"),joint,strict=True)]
                    whole=assess(*joint_trials,cause="COMPOSITION_FAILURE",local=False,
                                 definition="joint lexical, POS and valency intervention; no single-factor claim")
                    treatment_causes["JOINT_"+whole["grade"]]+=1
                care.append({"id":row["id"],"L3_to_L5_candidate_and_permission":causal,"L0_to_L5_joint":whole})
                explore=evaluate(row,"exploratory-no-open-permission",profile="L5",observe=True,valency_mode="explore")
                counts["EXPLORE"].update(cases=1,target=comparable(ref,explore,row)[0],
                                         accepted=explore["admission"]["status"]=="ACCEPT")
            order=(False,True) if sha256(row["id"].encode()).digest()[0]%2==0 else (True,False)
            parity={}
            for ix,observe in enumerate(order):
                z=predict(row,env,profile="L5",observe=observe)
                parity[observe]=z
                timing[ix].setdefault("on" if observe else "off",[]).append(z["latency_ms"])
            counts["PARITY"]["equivalent"]+=parity[False]["trace_id"]==parity[True]["trace_id"]
            counts["PARITY"]["cases"]+=1

    # Matched, independently specified V / C+V conditions. Independent reference
    # contracts specify only a form and valency family, never a correct tree.
    diagnostics=Counter()
    for row in rows(args.valency_probes):
        request=prompt(row)
        review=row["teacher_valency"]
        key={review["form"]:review["family"]}
        ref={"id":row["id"],"expected":row["expected"],"pos":row["pos"]}
        for label,options in (("A",{}),("C",{"arm":"C"}),("V",{"review":key}),("C+V",{"arm":"C","review":key})):
            example=request|({"pos":row["pos"]} if options.get("arm")=="C" else {})
            result=evaluate(example,label,profile="L5",observe=True,**options)
            good,_=comparable(ref,result,request)
            diagnostics.update({label+"/cases":1,label+"/target":good,label+"/"+row["tag"]+"/target":good,
                                label+"/"+row["tag"]+"/accept":result["admission"]["status"]=="ACCEPT"})

    from sse02.grammar import make_reference
    valid=Counter()
    direct_rows=[("new_independent",row) for row in rows(args.direct)]
    if args.known_direct:
        direct_rows.extend(("exposed_independent_known",row) for row in rows(args.known_direct))
    for cohort,row in direct_rows:
        valid[cohort+"/cases"]+=1
        request=prompt(row)
        try:
            tokens,provider=analyze_reference(request,env)
            syntax=make_reference(tokens,typed_ref(row),provider=provider)
        except (KeyError,ValueError,TypeError,IndexError) as exc:
            valid.update({"projection_failure":1,"expected_valid_projection_failure":row["valid"],cohort+"/projection_failure":1})
            jsonl(fp,{"case_id":row["id"],"label":"D_PROJECT","projected":False,"error":str(exc)})
            continue
        d=evaluate(request|{"syntax_object":syntax},"D",arm="D",observe=True)
        broken=json.loads(json.dumps(syntax))
        root=next(n for n in broken["nodes"] if n["id"]==broken["root"])
        root["span"][0]+=1
        d2=evaluate(request|{"syntax_object":broken},"D2",arm="D2",observe=True)
        stage=d["observation"]["objects"]["stage_chart"]
        valid.update({"projected":1,cohort+"/projected":1,"admission_accepted":d["admission"]["status"]=="ACCEPT",
                      "admission_rejected":d["admission"]["status"]=="REJECT",
                      "bypassed_search":bool(stage.get("bypassed_search")) and not stage.get("attempts",0),
                      "mutated_rejected":d2["admission"]["status"]=="REJECT"})
    probes={x["id"]:x for x in rows(args.public)}
    example=next((p for p in probes.values() if p["text"]=="我暴打了小张"),None)
    e={}
    if example:
        authored={"cores":[{"id":"expert-event","predicate":{"id":"expert-predicate","head":"暴打",
                  "span":[1,3],"head_index":1,"head_span":[1,3]},"subject":{"head":"我","span":[0,1]},
                  "objects":[{"head":"小张","span":[4,6]}],
                  "role_mentions":{"theme":{"head":"小张","span":[4,6],"semantic_types":["person"]}}}],
                  "modifiers":[{"target":"expert-predicate","kind":"aspect","value":"了","source_spans":[[3,4]]}]}
        mapped=evaluate(example|{"core_object":authored},"E",arm="E",observe=True)
        disabled=evaluate(example|{"core_object":authored},"E-disabled",arm="E",observe=True,
                          disabled=("sse-reduction-v1",))
        restored=evaluate(example|{"core_object":authored},"E-restored",arm="E",observe=True)
        e={"mapping":mapped["abstractions"],"disabled":disabled["abstractions"],"restored":mapped["trace_id"]==restored["trace_id"]}
    morphology=Counter()
    for row in phases["failure"]:
        active=predict(row,env,profile="L5")
        if not any(s["source"]=="SSE02-COMPOSITION" for t in active["tokens"] for s in t["sense_candidates"]):
            continue
        absent=evaluate(row,"nominal-formation-disabled",profile="L5",observe=True,disabled=("sse02-nominal-formation",))
        restored=evaluate(row,"nominal-formation-restored",profile="L5",observe=True)
        yes=comparable(refs[row["id"]],active,row)[0]
        was=comparable(refs[row["id"]],absent,row)[0]
        morphology.update(cases=1,enabled_target=yes,disabled_target=was,
                          rescued=bool(yes and not was),restoration=active["trace_id"]==restored["trace_id"])
    # Exact KVA on this prespecified representative subset and observed runs.
    chosen=phases["failure"][:24]+phases["success"][:12]+phases["negative"][:12]
    mechanisms=("lex","trained","valency")
    utility={}
    coalition_stats=[]
    for subset in subsets(mechanisms):
        records=[]
        for row in chosen:
            result=predict(row,env,profile="L5",switches=subset)
            yes,_=comparable(refs[row["id"]],result,row)
            records.append((result["trace_id"],yes))
        utility[subset]=sum(x[1] for x in records)
        coalition_stats.append({"mechanisms":sorted(subset),"utility":utility[subset],
                                "functional_receipt":digest(records),"cases":len(records)})
    report={"cohorts":{k:len(v) for k,v in phases.items()},
            "profile_counts":counts,"nonrecovery_codes":opportunity_blocks,
            "controlled_assessment":treatment_causes,"trial_summary":care,
            "valency_POS_factorial_teacher_only":diagnostics,"D_D2_teacher_only":valid,"E_isolated_reduction_teacher_only":e,
            "nominal_formation_ablation":morphology,"kva_coalitions":coalition_stats,"kva":attribute(mechanisms,utility),
            "paired_timing_ms":{str(i+1):{k:{"n":len(v),"median":median(v)} for k,v in d.items()} for i,d in enumerate(timing)},
            "network_attempts":env.meta["network_attempts"]}
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("build","input","reference","public","direct","valency-probes","panel","out","lex-index","pos-model","valency"):
        cli.add_argument("--"+name,type=Path,required=True)
    cli.add_argument("--known-direct",type=Path)
    args=cli.parse_args()
    args.out.mkdir(parents=True)
    sys.path.insert(0,str(args.build/"failure-diagnosis-02/worktree/research/failure-diagnosis-02"))
    with open_environment(args.build,lex_index=args.lex_index,pos_model=args.pos_model,valency=args.valency) as env:
        trace=args.out/"FDA_TRIALS.jsonl.gz"
        with gzip.open(trace,"xt",encoding="utf8",compresslevel=4) as fp:
            report=run(args,env,fp)
        report["trace_sha256"]=sha(trace)
        save(args.out/"FDA_RESULTS.json",report)
