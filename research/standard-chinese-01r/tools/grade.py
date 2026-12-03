"""Codex, 2026-12-03. Grade strict SSE predictions in a separate process."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path
from statistics import median, quantiles
import gzip
import json


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        for row in stream:
            if row.strip():
                yield json.loads(row)


def intervals(num, den):
    if not den:
        return dict(passed=num, total=den, rate=None, wilson95=None)
    z = 1.959964
    ratio = num / den
    mid = (ratio + z*z/(2*den)) / (1+z*z/den)
    half = z * sqrt(ratio*(1-ratio)/den+z*z/(4*den*den)) / (1+z*z/den)
    return dict(passed=num,total=den,rate=ratio,wilson95=[max(0,mid-half),min(1,mid+half)])


def f1(i, predicted, reference):
    return {"matched": i, "predicted": predicted, "reference": reference,
            "f1": 2*i/(predicted+reference) if predicted+reference else None}


def head(item):
    return (item.get("head") or item.get("surface") or item.get("text")) if isinstance(item,dict) else item


def scope_label(kind):
    return {"NEGATED":"NEGATION","VOLITION":"WISH","REPORTED":"EPISTEMIC_REPORT","QUOTE":"QUOTED","ASSERTION":"ASSERTED"}.get(kind.upper(),kind.upper())

def composite_kind(root, syntax):
    nodes = {n["id"]:n for n in syntax.get("nodes",[])}
    while root.get("rule") in {"sentence-ending", "nested-ending"}:
        root = nodes.get(root.get("bindings",{}).get("head"),{})
    return {"CONDITION":"CONDITIONAL","QUOTE":"QUOTE","COORD":"COORDINATION"}.get(root.get("kind"))

def signature(result):
    main = (result["cores"] or [{}])[0]
    s = result["syntax"]
    root_id = s.get("root")
    roots = root_id if isinstance(root_id,list) else [root_id]
    root = next((n for n in s.get("nodes",[]) if n["id"] in roots), {})
    attrs = root.get("features",{})
    return {"kind": composite_kind(root,s) or main.get("kind") or attrs.get("construction") or root.get("kind"),
            "subject": head(main.get("subject")), "predicate": head(main.get("predicate")),
            "objects": [head(o) for o in main.get("objects",[])], "voice": str(main["voice"]).upper() if main.get("voice") else None,
            "scopes": sorted({scope_label(s["kind"]) for s in result["scopes"] if s.get("kind")}),
            "modifiers": [(m["target_head"] if m.get("target_head") is not None else m["target"],
                           m["kind"].upper(), m["value"]) for m in result["modifiers"]],
            "base_concepts": [head(a["base_concept"]) for a in result["abstractions"] if a.get("base_concept")],
            "roles": {role:head(mention) for role,mention in main.get("role_mentions", {}).items()},
            "unknowns": [str(u.get("kind") or u.get("slot") or "UNKNOWN").upper() for u in result["unknowns"]]}


def comparable_kind(value):
    if value is None:
        return None
    key = str(value).upper()
    catalog = {
        "SV":"INTRANSITIVE", "SUBJECT_PREDICATE":"INTRANSITIVE",
        "SVO":"TRANSITIVE", "SUBJECT_VERB_OBJECT":"TRANSITIVE",
        "SVOO":"DITRANSITIVE", "DOUBLE_OBJECT":"DITRANSITIVE", "TRANSFER":"DITRANSITIVE",
        "PREDICATIVE_ADJECTIVE":"PROPERTY", "ATTRIBUTE":"PROPERTY",
        "COPULAR":"COPULA", "EXIST":"EXISTENTIAL", "POSITION":"LOCATION",
        "PASSIVE_BEI":"BEI", "DISPOSAL_BA":"BA", "CLAUSE":"CLAUSE",
        "BA_DISPOSAL":"BA", "EXISTENCE":"EXISTENTIAL", "LOCATIVE":"LOCATION",
        "ADJECTIVAL":"PROPERTY", "PROPERTY_PREDICATION":"PROPERTY",
        "BEI_PASSIVE":"BEI", "PASSIVE":"BEI", "INTRANS":"INTRANSITIVE", "POSSESSION":"POSSESSIVE",
    }
    return catalog.get(key,key)


def case(reference, prediction):
    wanted = reference["expected"]
    got = signature(prediction)
    actual = prediction["admission"]
    status = wanted["status"]
    dims = {k: actual[k] == wanted[k] for k in ("status","syntax_status","support") if wanted.get(k) is not None}
    for key in ("subject","predicate","voice","objects"):
        if wanted.get(key) is not None:
            dims[key] = got[key] == wanted[key]
    if wanted.get("kind") is not None:
        dims["kind"] = comparable_kind(got["kind"]) == comparable_kind(wanted["kind"])
    if wanted.get("roles"):
        dims["roles"] = all(got["roles"].get(role) == head(value) for role,value in wanted["roles"].items())
    if wanted.get("scopes") is not None:
        expected_scopes = sorted(scope_label(s) for s in wanted["scopes"])
        dims["scopes"] = expected_scopes == [s for s in got["scopes"] if s!="ASSERTED" or "ASSERTED" in expected_scopes]
    if wanted.get("unknowns"):
        dims["unknowns"] = set(wanted["unknowns"]) <= set(got["unknowns"])
    if wanted.get("base_concept"):
        dims["base_concept"] = not got["base_concepts"] if wanted["base_concept"]=="NONE_REVIEWED" else wanted["base_concept"] in got["base_concepts"]
    matched = Counter((m["target"],m["kind"],m["value"]) for m in (wanted.get("modifiers") or ()))
    actual_mod = Counter(tuple(m) for m in got["modifiers"])
    mod = [sum((matched&actual_mod).values()),sum(actual_mod.values()),sum(matched.values())]
    if wanted.get("modifiers") is not None:
        dims["modifiers"] = mod[0] == mod[1] == mod[2]
    words = reference.get("tokens")
    if words is None and reference.get("text") is not None:
        words = ()
    gold_pos = reference.get("pos",[])
    pred_tokens = [t for t in prediction["tokens"]]
    boundary_ref = {s[1] for s in reference.get("spans", [])}
    if words and not boundary_ref:
        point = 0
        for word in words:
            point += len(word)
            boundary_ref.add(point)
    boundary = {t["span"][1] for t in pred_tokens}
    max_ref = max(boundary_ref,default=None)
    if max_ref is not None:
        boundary_ref.discard(max_ref)
        boundary.discard(max_ref)
    pos_matched = 0
    if words and len(words)==len(gold_pos):
        start=0
        by_span={tuple(t["span"]):t["pos_selected"] for t in pred_tokens}
        for word,p in zip(words,gold_pos):
            end=start+len(word)
            pos_matched += p is not None and by_span.get((start,end)) == p
            start=end
    elif len(pred_tokens)==len(gold_pos):
        pos_matched=sum(p is not None and t["pos_selected"]==p for p,t in zip(gold_pos,pred_tokens))
    expected_guards = {scope_label(s) for s in wanted.get("scopes") or ()} & {
        "NEGATION","WISH","CONDITIONAL","QUOTED","EPISTEMIC_REPORT","QUESTION","HYPOTHETICAL"}
    critical = actual["status"]=="ACCEPT" and bool(expected_guards - set(got["scopes"]))
    critical = critical or any(core.get("verified_fact") for core in prediction["cores"])
    if "CONDITIONAL" in expected_guards and actual["status"]=="ACCEPT":
        critical = critical or any(core.get("commitment")=="textual_assertion" for core in prediction["cores"])
    return {"id":reference["id"],"status":status,"decision":actual["status"],"dimensions":dims,
            "joint": all(dims.values()),"pos": [pos_matched,sum(p is not None for p in gold_pos)],
            "boundaries":[len(boundary & boundary_ref),len(boundary),len(boundary_ref),boundary==boundary_ref],
            "modifiers":mod, "critical_error":critical, "abstracted":bool(got["base_concepts"]),
            "reference_maps":wanted.get("base_concept") not in {None,"NONE_REVIEWED"}, "reasons":actual.get("reason_codes",[]),
            "reference":wanted, "projection":got}


def aggregate(data):
    n=len(data)
    pos=[r for r in data if r["status"]=="ACCEPT"]
    neg=[r for r in data if r["status"]=="REJECT"]
    scoped=[r for r in pos if "scopes" in r["dimensions"] and r["reference"].get("scopes")]
    eligible=[r for r in data if r["reference_maps"]]
    attempted=[r for r in eligible if r["abstracted"]]
    structure_keys={"subject","predicate","objects","voice","kind","scopes","roles"}
    return {"cases":n, "status": dict(Counter(r["decision"] for r in data)),
            "joint":intervals(sum(r["joint"] for r in data),n),
            "accept_positive":intervals(sum(r["decision"]=="ACCEPT" for r in pos),len(pos)),
            "reject_negative":intervals(sum(r["decision"]=="REJECT" for r in neg),len(neg)),
            "false_accept":intervals(sum(r["decision"]=="ACCEPT" and r["status"]!="ACCEPT" for r in data),n-len(pos)),
            "coverage":intervals(sum(r["decision"]!="UNRESOLVED" for r in data),n),
            "structure_core_exact":intervals(sum(r["decision"]=="ACCEPT" and all(
                good for k,good in r["dimensions"].items() if k in structure_keys) for r in pos),len(pos)),
            "pos":intervals(sum(r["pos"][0] for r in data),sum(r["pos"][1] for r in data)),
            "modifier":f1(*(sum(r["modifiers"][i] for r in pos if "modifiers" in r["dimensions"]) for i in range(3))),
            "boundary":f1(*(sum(r["boundaries"][i] for r in data) for i in range(3))),
            "boundary_exact":intervals(sum(r["boundaries"][3] for r in data),n),
            "abstraction_accuracy":intervals(sum(r["dimensions"].get("base_concept",False) for r in attempted),len(attempted)),
            "abstraction_coverage":intervals(len(attempted),len(eligible)),
            "critical_scope_errors":sum(r["critical_error"] for r in data), "scope_cases":len(scoped),
            "failure_dimensions":dict(Counter(k for r in data for k,v in r["dimensions"].items() if not v)),
            "reasons":dict(Counter(reason for r in data for reason in r["reasons"]))}


def main():
    p=ArgumentParser(description=__doc__)
    for flag in ("input","reference","prediction","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args()
    index={r["id"]:r for r in records(a.input)}
    gold={r["id"]:r for r in records(a.reference)}
    pred={r["id"]:r for r in records(a.prediction)}
    if index.keys()!=gold.keys() or index.keys()!=pred.keys():
        raise ValueError("identities differ between frozen inputs, references, and predictions")
    details=[]
    strata=defaultdict(list)
    for id,r in gold.items():
        row=case(r|{"tokens":index[id]["tokens"]},pred[id])
        details.append(row)
        strata[r.get("stratum","UNKNOWN")].append(row)
    report=aggregate(details)
    report["strata"]={k:aggregate(v) for k,v in sorted(strata.items())}
    latency=[r["latency_ms"] for r in pred.values()]
    report["latency_ms"]={"p50":median(latency),"p95":quantiles(latency,n=20,method="inclusive")[18]} if len(latency)>1 else {}
    with a.out.open("x",encoding="utf8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    with a.out.with_suffix(".cases.jsonl.gz").open("xb") as dest:
        with gzip.open(dest,"wt",encoding="utf8") as stream:
            for row in details:
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")


if __name__=="__main__":
    main()
