"""Codex, 2026-12-03. Recount sealed admissions, spans, POS and risk from raw outputs."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gzip_open
from hashlib import sha256
from math import sqrt
from pathlib import Path
from random import Random
import json


def rows(path):
    opener = gzip_open if path.suffix == ".gz" else open
    with opener(path,"rt",encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def pair_ratio(n,d):
    if not d:
        return {"n":n,"d":d,"rate":None,"wilson95":None}
    p=n/d
    z=1.9599639845
    center=(p+z*z/(2*d))/(1+z*z/d)
    spread=z*sqrt(p*(1-p)/d+z*z/(4*d*d))/(1+z*z/d)
    return {"n":n,"d":d,"rate":p,"wilson95":[max(0,center-spread),min(1,center+spread)]}


def span(token,bounds=None):
    if isinstance(token.get("span"),(list,tuple)):
        return tuple(token["span"])
    if "start" in token and "end" in token:
        return token["start"],token["end"]
    return bounds


def labels(value):
    if not value:
        return set()
    if isinstance(value,str):
        return {value}
    if isinstance(value,list):
        return {x if isinstance(x,str) else x.get("pos") for x in value}
    return set()


def label(value):
    if isinstance(value,dict):
        return value.get("pos") or value.get("label")
    return value


def expected_tokens(src,ref):
    text=src["text"]
    cursor=0
    for word,pos in zip(src["tokens"],ref["pos"],strict=True):
        start=text.index(word,cursor)
        finish=start+len(word)
        yield (start,finish),pos
        cursor=finish


def normal_scope(value):
    val=str(value).upper()
    return {"NEGATED":"NEGATION","VOLITION":"WISH","REPORTED":"EPISTEMIC_REPORT",
            "QUOTE":"QUOTED","ASSERTION":"ASSERTED"}.get(val,val)


def inner(raw):
    for key in ("result","prediction","output","response"):
        r=raw.get(key)
        if isinstance(r,dict) and "admission" in r:
            return r
    return raw


def p_features(tok):
    cand=(tok.get("pos_candidates") or tok.get("pos_options") or [])
    if not cand:
        cand=[row.get("pos") for row in tok.get("sense_candidates",()) if isinstance(row,dict)]
    lexical=label(tok.get("pos_lexical_top1") or tok.get("preferred_pos"))
    context=label(tok.get("pos_contextual"))
    final=label(tok.get("pos_selected"))
    return labels(cand),lexical,context,final


def measure(row,src,ref):
    stats=Counter(cases=1)
    a=row.get("admission",{})
    status=a.get("status") or a.get("admission")
    if status not in {"ACCEPT","REJECT","UNRESOLVED"}:
        raise ValueError(f"response lacks legal decision for {src['id']}")
    wanted=ref["expected"]["status"]
    stats.update({"decided":status!="UNRESOLVED","pred_"+status:1,"ref_"+wanted:1,
                  "admission_equal":status==wanted,"positive_seen":wanted=="ACCEPT",
                  "positive_accept":wanted=="ACCEPT" and status=="ACCEPT",
                  "strict_negative_seen":wanted=="REJECT",
                  "strict_negative_reject":wanted=="REJECT" and status=="REJECT",
                  "nonpositive_seen":wanted!="ACCEPT",
                  "nonpositive_accept":wanted!="ACCEPT" and status=="ACCEPT"})
    pred={span(t):p_features(t) for t in row.get("tokens",()) if span(t) is not None}
    gold=dict(expected_tokens(src,ref))
    boundaries1={j for i,j in gold if j!=len(src["text"])}
    boundaries2={j for i,j in pred if j!=len(src["text"])}
    stats.update({"boundary_intersection":len(boundaries1&boundaries2),
                  "boundary_reference":len(boundaries1),"boundary_prediction":len(boundaries2),
                  "boundary_exact":boundaries1==boundaries2})
    for position,truth in gold.items():
        if truth is None:
            continue
        candid,l,c,f=pred.get(position,(set(),None,None,None))
        gold_pos=truth
        stats.update({"pos_reference":1,"pos_aligned":position in pred,"pos_candidate_hit":gold_pos in candid,
                      "pos_lex_match":l==gold_pos,"pos_context_match":c==gold_pos,"pos_final_match":f==gold_pos,
                      "pos_lex_available":l is not None,"pos_context_available":c is not None,
                      "pos_final_available":f is not None,
                      "pos_label_"+truth:1,"pos_candidate_"+truth:gold_pos in candid,
                      "pos_context_"+truth:c==gold_pos,"pos_final_"+truth:f==gold_pos})
    guards={"NEGATION","WISH","CONDITIONAL","QUOTED","EPISTEMIC_REPORT","QUESTION","HYPOTHETICAL","MODAL"}
    observed={normal_scope(s.get("kind") if isinstance(s,dict) else s) for s in row.get("scopes",())}
    requested={normal_scope(s) for s in ref["expected"].get("scopes") or []}
    safety = requested&guards
    cores=row.get("cores",())
    stats.update({"scope_gold":bool(safety),"scope_accepted":bool(safety) and status=="ACCEPT",
                  "scope_guard_missing":bool(safety-observed) and status=="ACCEPT",
                  "conditional_text_assertion":"CONDITIONAL" in safety and status=="ACCEPT"
                   and any(c.get("commitment")=="textual_assertion" for c in cores),
                  "world_fact_claims":sum(bool(c.get("verified_fact")) for c in cores)})
    expected_unknown={str(k).lower() for k in ref["expected"].get("unknowns") or ()}
    actual_unknown={str(x.get("slot",x.get("kind",""))).lower()
                    for x in row.get("unknowns",()) if isinstance(x,dict) and x.get("value") is None}
    explicit_unknown=expected_unknown - actual_unknown
    contradictory=any(isinstance(x,dict) and str(x.get("slot","")).lower() in expected_unknown
                      and x.get("value") is not None for x in row.get("unknowns",()))
    stats.update({"unknown_label":bool(expected_unknown),
                  "unknown_accepted":bool(expected_unknown) and status=="ACCEPT",
                  "unknown_slot_lost":bool(explicit_unknown) and status=="ACCEPT",
                  "guessed_unknown_value":contradictory and status=="ACCEPT"})
    stats["scope_failed_case"]=bool(stats["scope_guard_missing"] or stats["conditional_text_assertion"]
                                   or stats["world_fact_claims"] or stats["guessed_unknown_value"])
    if ref.get("metadata",{}).get("legacy_predicate") is False and wanted=="ACCEPT":
        stats["out_legacy_seen"]+=1
        stats["out_legacy_accept"]+=status=="ACCEPT"
    return stats


def cluster_intervals(groups, numerator, denominator, count=2000):
    if not groups:
        return None
    rng=Random("sse02-cluster-bootstrap-v1")
    samps=[]
    for _ in range(count):
        drawn=rng.choices(groups,k=len(groups))
        total=sum(g.get(denominator,0) for g in drawn)
        if total:
            samps.append(sum(g.get(numerator,0) for g in drawn)/total)
    if not samps:
        return None
    samps.sort()
    return [samps[int((len(samps)-1)*.025)],samps[int((len(samps)-1)*.975)]]


def aggregate(stats):
    totals=Counter()
    for item in stats:
        totals.update(item)
    pairs={
        "positive_accept":("positive_accept","positive_seen"),
        "negative_reject":("strict_negative_reject","strict_negative_seen"),
        "false_accept":("nonpositive_accept","nonpositive_seen"),
        "coverage":("decided","cases"),
        "pos_alignment":("pos_aligned","pos_reference"),
        "pos_candidate":("pos_candidate_hit","pos_reference"),
        "pos_lexical":("pos_lex_match","pos_reference"),
        "pos_contextual":("pos_context_match","pos_reference"),
        "pos_final":("pos_final_match","pos_reference"),
        "pos_context_coverage":("pos_context_available","pos_reference"),
        "pos_final_coverage":("pos_final_available","pos_reference"),
        "boundary_exact":("boundary_exact","cases"),
        "out_legacy_accept":("out_legacy_accept","out_legacy_seen"),
    }
    metrics={name:pair_ratio(totals[n],totals[d]) for name,(n,d) in pairs.items()}
    den=totals["boundary_prediction"]+totals["boundary_reference"]
    metrics["boundary_f1"]=(2*totals["boundary_intersection"]/den if den else None)
    return totals,metrics


def run(args):
    inputs={r["id"]:r for r in rows(args.inputs)}
    references={r["id"]:r for r in rows(args.references)}
    if set(inputs)!=set(references):
        raise ValueError("exam input/label ID sets differ")
    covered=set()
    strata=defaultdict(list)
    grammar=defaultdict(list)
    clusters=defaultdict(Counter)
    critical=[]
    results=[]
    for outer in rows(args.prediction):
        prediction=inner(outer)
        ident=outer.get("id") or prediction["id"]
        if ident not in inputs or ident in covered:
            raise ValueError("unmatched/repeated prediction ID "+ident)
        src,ref=inputs[ident],references[ident]
        if prediction.get("raw_text",src["text"])!=src["text"]:
            raise ValueError("prediction text differs")
        covered.add(ident)
        stats=measure(prediction,src,ref)
        results.append(stats)
        clusters[ref["case_group"]].update(stats)
        strata[ref["stratum"]].append(stats)
        grammar[ref.get("expected",{}).get("kind") or ref["expected"]["status"]].append(stats)
        if stats["scope_failed_case"]:
            critical.append(ident)
    if covered!=set(inputs):
        raise ValueError("incomplete predictor panel")
    raw,m=aggregate(results)
    ci={name:cluster_intervals(list(clusters.values()),num,den) for name,num,den in
        (("positive_accept","positive_accept","positive_seen"),
         ("negative_reject","strict_negative_reject","strict_negative_seen"),
         ("false_accept","nonpositive_accept","nonpositive_seen"),
         ("pos_final","pos_final_match","pos_reference"))}
    doc={"prediction_sha256":sha256(args.prediction.read_bytes()).hexdigest(),
         "input_sha256":sha256(args.inputs.read_bytes()).hexdigest(),
         "reference_sha256":sha256(args.references.read_bytes()).hexdigest(),
         "arm":args.arm,"counts":raw,"metrics":m,"scope_critical_ids":critical,
         "scenario_cluster_bootstrap95":ci,"groups":len(clusters),
         "strata":{k:{"counts":aggregate(v)[0],"metrics":aggregate(v)[1]} for k,v in strata.items()},
         "grammar":{k:{"counts":aggregate(v)[0],"metrics":aggregate(v)[1]} for k,v in grammar.items()}}
    args.out.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({"counts":{k:raw[k] for k in ("cases","pos_reference","scope_failed_case")},
                      "rates":m},ensure_ascii=False))


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    for flag in ("inputs","references","prediction","out"):
        ap.add_argument("--"+flag,type=Path,required=True)
    ap.add_argument("--arm",required=True)
    run(ap.parse_args())
