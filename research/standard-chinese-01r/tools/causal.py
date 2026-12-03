"""Codex, 2026-12-03. Controlled development interventions using FDA02, FDA03 and KVA."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from pathlib import Path
from statistics import median
from time import perf_counter
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from grade import case, signature
from sse.assets import digest, open_student, rows, save, sha
from sse.runtime import aligned, predict, token_view


def reference_tree(item):
    """Serialize the independent direct-prompt author's complete index graph."""
    named=item["object"]
    pos=item["pos"]
    def noun(i):
        return ("nominal", (i,"N",pos[i]))
    subject=noun(named["subject"])
    p=named["predicate"]
    predicate=("verbal",(p,"VERB","VERB"))
    for marker,i in named["markers"].items():
        if marker=="aspect":
            predicate=("predicate-aspect",predicate,(i,"ASP",pos[i]))
        elif marker=="neg":
            predicate=("predicate-negation",(i,"NEG",pos[i]),predicate)
        elif marker=="wish":
            predicate=("predicate-modal",(i,"MOD",pos[i]),predicate)
    if named["object"] is None:
        result=("bare-sv",subject,predicate)
    else:
        result=("nominal-vp",subject,("object",predicate,noun(named["object"])))
    for i in named["punctuation"]:
        result=("sentence-ending",result,(i,"END","PUNCT"))
    return result


def direct(items,lex,seg):
    from sse.grammar import make_reference
    receipts=[]
    for r in items:
        prompt={field:r[field] for field in ("id","text","tokens")}
        words=[token_view(t) for t in lex.annotate(aligned(r["text"],r["tokens"]))]
        try:
            syntax=make_reference(words,reference_tree(r))
        except (KeyError,ValueError,TypeError) as exc:
            receipts.append(dict(id=r["id"],reference_valid=r["valid"],compilation_error=str(exc),
                                 stage="REFERENCE_COMPILATION",search_attempts=0))
            continue
        result=predict(prompt|{"syntax_object":syntax},lex,seg,arm="D",observe=True)
        corrupted=deepcopy(syntax)
        root=next(node for node in corrupted["nodes"] if node["id"]==corrupted["root"])
        root["span"][0]+=1
        control=predict(prompt|{"syntax_object":corrupted},lex,seg,arm="D2",observe=True)
        receipts.append(dict(id=r["id"],reference_valid=r["valid"],stage="ADMISSION",
                             tested_human_tree=syntax["root"], D=result["admission"], D2=control["admission"],
                             D_search=result["observation"]["objects"]["search"],
                             D2_search=control["observation"]["objects"]["search"], D_core=signature(result)))
    return receipts


def run(args,lex,seg,meta):
    from fda2.causal import Trial, assess
    from sl01.kva_exact import attribute, subsets
    source={r["id"]:r for r in rows(args.input)}
    refs={r["id"]:r for r in rows(args.reference)}
    traces=[]
    def run(p,**kwargs):
        result=predict(p,lex,seg,**kwargs)
        traces.append({"id":p["id"],"arm":result["arm"],"trace_id":result["trace_id"],
                       "status":result["admission"],"signature":signature(result),
                       "observation":result.get("observation"),"ms":result["latency_ms"]})
        return result
    def target(r, observed):
        checks=case(r,observed)["dimensions"]
        return bool(checks["status"] and all(checks.get(k,True) for k in ("subject","predicate","objects","roles","scopes")))
    pairs=[]
    failed,success=0,0
    for ident,p in source.items():
        r=refs[ident]|{"tokens":p["tokens"]}
        if len(r.get("pos",[]))!=len(p["tokens"]) or not all(r["pos"]):
            continue
        a=predict(p,lex,seg)
        original=target(r,a)
        if original and success>=20 or not original and failed>=30:
            continue
        seen=run(p,observe=True)
        treatment=run(p|{"pos":r["pos"]},arm="C",observe=True)
        sham=run(p,disabled=("no_such_sse_rule",),observe=True)
        restored=run(p,observe=True)
        negative=run(p,observe=True,budget=1)
        invariant=dict(text=p["text"],raw_boundaries=p["tokens"],version="SSE01-1",target="admission+audited slots")
        statuses=[a, treatment, sham, restored, negative]
        cases=[Trial.observed(lab,invariant,signature(item)|{"admission":item["admission"]},
                item["trace_id"]+"/"+lab,target=target(r,item),
                safe=not item["def_invocations"]) for lab,item in zip(
                    ("baseline","treatment","sham","restore","negative"),statuses,strict=True)]
        fd=assess(*cases,cause="SUPERVISION_ALIGNMENT",local=False,
                  definition="Teacher POS substitution recovers outcome with audited surface and role fields")
        pairs.append({"id":ident,"baseline_target":original,"treatment_target":target(r,treatment),
                      "matched":fd,"trace_equal":seen["trace_id"]==a["trace_id"],
                      "baseline_ms":a["latency_ms"],"observed_ms":seen["latency_ms"],
                      "candidate_reachable":seen.get("observation",{}).get("objects",{}).get("search",{})})
        success+=original
        failed+=not original
        if success>=20 and failed>=30:
            break

    public=list(rows(args.public))
    receipt=[]
    players=("construction","mapping")
    target_cases=[p for p in public if p["id"] in {"SSE-PUB-E1","SSE-PUB-E2","SSE-PUB-E3","SSE-PUB-E4","SSE-PUB-E5"}]
    utilities={}
    for active in subsets(players):
        switches=[]
        if "construction" not in active:
            switches.extend(("nominal-vp","marked-clause"))
        if "mapping" not in active:
            switches.append("sse-reduction-v1")
        cohort=[run(r,disabled=switches,observe=True) for r in target_cases]
        utility=sum(any(m["base_concept"]=="打" for m in row["abstractions"]) for row in cohort)
        utilities[active]=utility
        receipt.append({"active":sorted(active),"utility":utility,"outputs":[r["trace_id"] for r in cohort]})
    post=[run(r,observe=True)["trace_id"] for r in target_cases]
    full=next(r for r in receipt if set(r["active"])==set(players))
    if post!=full["outputs"]:
        raise RuntimeError("real mechanism restoration failed")
    # The E reference supplies independently explicit action and role mentions,
    # with reviewed sense available in its declared head span, bypassing grammar.
    p=next(row for row in public if row["id"]=="SSE-PUB-E3")
    reference_core={"cores":[{"id":"expert-action","predicate":{"id":"expert-predicate","head":"暴打","span":[1,3],"head_index":1,"head_span":[1,3]},
                "subject":{"head":"我","span":[0,1]},"objects":[{"head":"小张","span":[4,6]}],
                "role_mentions":{"theme":{"head":"小张","span":[4,6],"semantic_types":["person"]}}}],
                "modifiers":[{"target":"expert-predicate","kind":"aspect","value":"了","source_spans":[[3,4]]}]}
    injected=run(p|{"core_object":reference_core},arm="E",observe=True)
    removed=run(p|{"core_object":reference_core},arm="E",observe=True,disabled=("sse-reduction-v1",))
    restored=run(p|{"core_object":reference_core},arm="E",observe=True)
    e={"E":injected["abstractions"],"withheld":removed["abstractions"],
       "restored":injected["trace_id"]==restored["trace_id"],"grammar_bypassed":True}
    direct_result=direct(list(rows(args.direct)),lex,seg)
    if meta["network_attempts"]:
        raise RuntimeError("network use detected")
    save(args.out/"FDA_TRACES.json",traces)
    save(args.out/"FDA_RESULTS.json",{"development_failures":failed,"development_successes":success,
        "trials":pairs,"pos_interventions":Counter(r["matched"]["grade"] for r in pairs),
        "validation_bypasses":direct_result, "isolated_concept_E":e, "kva":attribute(players,utilities),
        "kva_coalitions":receipt,"kva_restored":True,
        "trace_parity":sum(r["trace_equal"] for r in pairs),
        "latency_ms_median":{"off":median([r["baseline_ms"] for r in pairs]),
        "on":median([r["observed_ms"] for r in pairs])},
        "private_trace_sha256":sha(args.out/"FDA_TRACES.json")})


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for name in ("build","input","reference","public","direct","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True)
    sys.path.insert(0,str(args.build/"failure-diagnosis-02/worktree/research/failure-diagnosis-02"))
    with open_student(args.build) as (lex,seg,meta):
        run(args,lex,seg,meta)
