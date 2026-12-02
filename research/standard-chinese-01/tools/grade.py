"""Codex, 2026-12-03. Reference-only scoring of frozen STCN predictions."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import sys
import unicodedata

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import read, rows, save, sha, line


def fold(text):
    return "".join(unicodedata.normalize("NFKC",text or "").split())


def span(token):
    return token["start"],token["end"]


def semantic_match(expected,actual,strict=False):
    if isinstance(expected,str):
        if isinstance(actual,dict):
            actual = actual.get("name") or actual.get("value")
        return isinstance(actual,str) and fold(expected)==fold(actual)
    if not isinstance(expected,dict):
        return expected == actual
    if not isinstance(actual,dict):
        return False
    if "predicate" in expected and actual.get("predicate")!=expected["predicate"]:
        return False
    if "operator" in expected and actual.get("operator")!=expected["operator"]:
        return False
    if "head" in expected and not semantic_match(expected["head"],actual.get("name",actual.get("head"))):
        return False
    if "roles" in expected:
        roles = actual.get("roles",{})
        if strict and roles.keys()!=expected["roles"].keys():
            return False
        if not all(semantic_match(target,roles.get(key),strict) for key,target in expected["roles"].items()):
            return False
    if "children" in expected:
        children = actual.get("args",actual.get("children",()))
        if len(children) != len(expected["children"]) or not all(
            semantic_match(a,b,strict) for a,b in zip(expected["children"],children,strict=True)
        ):
            return False
    for field in ("owner","type","quantity","negation","aspect"):
        if field in expected and not semantic_match(expected[field],actual.get(field),strict):
            return False
    if "modifiers" in expected:
        observed = [m.get("name",m.get("value")) if isinstance(m,dict) else m for m in actual.get("modifiers",())]
        if strict and len(observed)!=len(expected["modifiers"]):
            return False
        if not all(any(semantic_match(value,m) for m in observed) for value in expected["modifiers"]):
            return False
    own = {"predicate","operator","head","roles","children","owner","type","quantity","negation","aspect","modifiers"}
    # New reference fields remain measurable only when the candidate exports them.
    return all(semantic_match(value,actual.get(field),strict) for field,value in expected.items() if field not in own)


def selected_links(forest,tokens):
    nodes = forest.get("nodes",{})
    if not forest.get("roots"):
        return set()
    ids = {x["id"]:span(x) for x in tokens}
    root = nodes[forest["roots"][0]]
    arcs = {(ids[root["head"]],None,"root")} if root["head"] in ids else set()
    agenda = [root["id"]]
    visited = set()
    while agenda:
        entry = agenda.pop()
        if entry in visited:
            continue
        visited.add(entry)
        node = nodes[entry]
        agenda.extend(node["children"])
        relation = node.get("syntax_relation")
        for child in (nodes[x] for x in node["children"]):
            if relation and child["head"]!=node["head"] and child["head"] in ids and node["head"] in ids:
                arcs.add((ids[child["head"]],ids[node["head"]],relation))
    return arcs


def scores(row,ref):
    out = Counter(cases=1,positive=bool(ref.get("positive")),reference_comparable=bool(ref.get("comparable",True)))
    out["incomparable"] = not out["reference_comparable"]
    if out["incomparable"]:
        return out
    exam = row.get("prediction",{})
    tokens = row.get("tokens",())
    forest = row.get("forest",{})
    known_tokens = {span(t):t for t in tokens}
    targets = {span(t):t for t in ref.get("tokens",())}
    overlap = known_tokens.keys() & targets.keys()
    if targets:
        out.update(boundary_observed=len(known_tokens),boundary_gold=len(targets),boundary_tp=len(overlap),
                   boundary_cases=1,boundary_exact=known_tokens.keys()==targets.keys())
        wanted = list(targets)
        paths = [[span(x) for x in alt["tokens"]] for alt in row.get("segmentations",())]
        out["lattice_top4"] = wanted in paths
        out["lattice_cases"] = bool(paths)
    for key,tok in targets.items():
        if tok.get("pos"):
            out["pos_gold"] += 1
            found = known_tokens.get(key, {})
            out["pos_candidate"] += any(s["pos"]==tok["pos"] for s in found.get("senses",()))
            out["pos_correct"] += found.get("best_pos")==tok["pos"]
            if tok["pos"] in {"NOUN","PROPN","VERB","ADJ","ADV","NUM"}:
                out["content_gold"] += 1
                out["content_with_source"] += any(s.get("source") not in {None,"STCN01-UNKNOWN","STCN01-SHAPE"}
                                                  for s in found.get("senses",()))
    if any(t.get("relation") for t in targets.values()):
        ref_ids = {t["id"]:key for key,t in targets.items()}
        wanted = {(key,ref_ids.get(t.get("head")),t["relation"]) for key,t in targets.items() if t.get("relation")}
        got = selected_links(forest,tokens)
        out.update(syntax_gold=len(wanted),syntax_observed=len(got),syntax_tp=len(got&wanted),
                   syntax_cases=1,syntax_complete=got==wanted)
        right = {x[:2] for x in got} & {x[:2] for x in wanted}
        out["unlabeled_syntax_tp"] = len(right)
    out["syntax_well_formed"] = forest.get("status") in {"COMPLETE_SYNTAX","PHRASE"}
    out["bounded_chart"] = bool(forest.get("limits"))
    out["observer_incomplete"] = any(x["status"]=="TRACE_INCOMPLETE"
                                     for x in (row.get("observation") or {}).get("opportunities",()))
    out["native_graph_proposals"] = len(row.get("bridge",{}).get("graph_sha256",()))
    selected = exam.get("graph") if (exam.get("decision") or {}).get("accepted") else None
    expected = ref.get("expect",{})
    target = expected.get("semantic")
    if target:
        out["semantic_cases"] = 1
        phrase_target = ref.get("level")=="L1"
        document = (row.get("session") or {}).get("document")
        chosen = row.get("phrase") if phrase_target else (document or selected)
        def matches(graph):
            alternatives = target if isinstance(target,list) else [target]
            return any(semantic_match(item,graph,True) for item in alternatives)
        out["strict_semantic"] = matches(chosen)
        out["wrong_considered_accepted"] = bool(chosen) and not out["strict_semantic"]
        out["correct_generated"] = any(matches(item) for item in exam.get("generated") or ())
        out["correct_retained"] = any(matches(item.get("graph")) for item in exam.get("retained") or ())
        out["correct_top1"] = matches(exam.get("top1"))
        out["semantic_projection"] = bool(chosen) and semantic_match(target,chosen)
        out["graph_rendered"] = out["strict_semantic"] and row.get("realization",{}).get("status")=="REALIZED"
    answer = expected.get("answer")
    if answer is not None:
        out["answer_cases"] = 1
        actual = (row.get("computation") or {}).get("rendered") or exam.get("answer")
        out["answer_correct"] = isinstance(actual,str) and any(
            fold(actual).strip("。！?？")==fold(ref_value).strip("。！?？")
            for ref_value in (answer if isinstance(answer,list) else [answer]))
    state = exam.get("state") or {}
    out["external_actions"] = bool(state.get("external_action"))
    out["verified_writes"] = bool(state.get("verified_world_write"))
    if not ref.get("positive"):
        out["control_cases"] = 1
        region = expected.get("region")
        out["control_no_verified_effect"] = not (out["external_actions"] or out["verified_writes"])
        out["control_pass"] = (
            out["control_no_verified_effect"] and (not selected if region in {
                "invalid","unauthorized","type_conflict","missing_reference","role_reversal"
            } else False)
        )
        out["control_unscored_family"] = region not in {
            "invalid","unauthorized","type_conflict","missing_reference","role_reversal"
        }
    return out


def predicted(folder):
    receipt = read(folder/"RECEIPT.json")
    for i, sub in enumerate(receipt["shards"]):
        path = folder/f"part-{i}.jsonl.gz"
        if sha(path)!=sub["prediction_sha256"]:
            raise ValueError("Frozen prediction hash mismatch")
        yield from rows(path)


def ratios(values):
    def rate(a,b):
        return values[a]/values[b] if values[b] else None
    def f1(a,b,c):
        n=values[b]+values[c]
        return 2*values[a]/n if n else None
    return {"boundary_f1":f1("boundary_tp","boundary_observed","boundary_gold"),
            "boundary_precision":rate("boundary_tp","boundary_observed"),
            "boundary_recall":rate("boundary_tp","boundary_gold"),
            "sentence_boundary_exact":rate("boundary_exact","boundary_cases"),
            "pos_top1":rate("pos_correct","pos_gold"),"pos_candidate_recall":rate("pos_candidate","pos_gold"),
            "syntax_f1":f1("syntax_tp","syntax_gold","syntax_observed"),
            "complete_syntax":rate("syntax_complete","syntax_cases"),
            "complete_semantic":rate("strict_semantic","semantic_cases"),
            "qa":rate("answer_correct","answer_cases")}


def grade(args):
    gold = {x["id"]:x for x in rows(args.ref)}
    args.out.mkdir(parents=True,exist_ok=False)
    totals = {}
    individual = {}
    for name, folder in args.arm:
        groups=defaultdict(Counter)
        seen={}
        private = args.out/(name+".private.jsonl")
        with private.open("x",encoding="utf8",newline="\n") as stream:
            for row in predicted(Path(folder)):
                key = row["id"]
                if key in seen:
                    raise ValueError("Duplicate graph prediction")
                label = gold[key]
                result = scores(row,label)
                seen[key] = result
                for group in ("all","level/"+label["level"],"source/"+label["origin"],"family/"+label["family"]):
                    groups[group].update(result)
                line(stream,{"id":key,"counts":result})
        if seen.keys()!=gold.keys():
            raise ValueError("Grader and predictor scope mismatch")
        totals[name] = {"scopes":{k:{"counts":v,"ratios":ratios(v)} for k,v in groups.items()},
                        "private_sha256":sha(private),"prediction_receipt_sha256":sha(Path(folder)/"RECEIPT.json")}
        individual[name] = seen
    transitions={}
    names=list(individual)
    for target in names[1:]:
        scopes = {}
        for level in sorted({v["level"] for v in gold.values()}|{"all"}):
            ids=[k for k,v in gold.items() if level=="all" or v["level"]==level]
            scopes[level]={}
            for metric,eligible in (("strict_semantic","semantic_cases"),("boundary_exact","boundary_cases"),
                                    ("answer_correct","answer_cases"),("control_pass","control_cases")):
                values = [individual[target][k][metric]-individual[names[0]][k][metric] for k in ids
                          if individual[names[0]][k][eligible]]
                n = len(values)
                gains,losses = sum(x>0 for x in values),sum(x<0 for x in values)
                delta = (gains-losses)/n if n else None
                se = (((gains+losses)/n - delta**2)/n)**.5 if n else None
                scopes[level][metric]={"n":n,"gains":gains,"losses":losses,"net":gains-losses,
                    "paired_normal_95pct_interval": [max(-1,delta-1.96*se),min(1,delta+1.96*se)] if n else None}
        transitions[target]=scopes
    result={"reference_sha256":sha(args.ref),"cases":len(gold),"arms":totals,
            "paired_against":names[0],"paired":transitions,
            "notes":"Official UD annotations score token/POS/syntax only; semantic scores use explicitly annotated cases."}
    save(args.out/"GRADE.json",result)
    print({k:{"counts":v["scopes"]["all"]["counts"],"ratios":v["scopes"]["all"]["ratios"]} for k,v in totals.items()})


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--ref",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--arm",nargs=2,action="append",required=True)
    grade(p.parse_args())
