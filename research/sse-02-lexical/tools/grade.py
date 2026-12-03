"""Codex, 2026-12-03. Grade separate SSE-02 predictions without a runtime dependency."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median, quantiles
import gzip
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent / "standard-chinese-01r"
SPEC = spec_from_file_location("_sse01_frozen_grader", PARENT / "tools/grade.py")
FROZEN_GRADE = module_from_spec(SPEC)
SPEC.loader.exec_module(FROZEN_GRADE)
FROZEN_STATUS = FROZEN_GRADE.intervals

sys.path.insert(0, str(PARENT))
from sse.grammar_rules import FRAMES as LEGACY_FRAMES


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def by_id(path):
    rows = {}
    for row in FROZEN_GRADE.records(path):
        if row["id"] in rows:
            raise ValueError("repeated evaluation ID")
        rows[row["id"]] = row
    return rows


def align(words, text):
    offset = 0
    for word in words:
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if not text.startswith(word,offset):
            raise ValueError("reference token cannot be aligned")
        end=offset+len(word)
        yield (offset,end)
        offset=end


def pos_case(prompt,reference,result):
    target=list(align(prompt["tokens"],prompt["text"]))
    labels=reference.get("pos") or []
    if not labels:
        return []
    if len(labels)!=len(target):
        raise ValueError("reference POS alignment differs")
    predicted={tuple(t["span"]): t for t in result["tokens"]}
    out=[]
    for span,tag in zip(target,labels,strict=True):
        if tag is None:
            continue
        accepted=frozenset(tag) if isinstance(tag,list) else frozenset({tag})
        row=predicted.get(span,{})
        freq=row.get("pos_frequency_train",max((s.get("frequency") or 0 for s in row.get("sense_candidates",[])),default=0))
        candidates=frozenset(row.get("pos_candidates",()))
        context=row.get("pos_contextual",row.get("preferred_pos"))
        top=row.get("pos_lexical_top1",row.get("preferred_pos"))
        final=row.get("pos_selected")
        out.append({"span":span,"tag":sorted(accepted),"aligned":bool(row),
                    "recall":bool(accepted & candidates),"lex":top in accepted,"context":context in accepted,
                    "final":final in accepted,"selected":final not in (None,"X"),
                    "context_pos":context,"final_pos":final,
                    "trusted_final":row.get("pos_final_syntax_validated",row.get("pos_selected") is not None
                                            and result["admission"]["status"]=="ACCEPT"),
                    "conf":row.get("pos_confidence"),"pos_candidates":sorted(candidates),
                    "ambiguous":len(candidates)>1,"freq":freq,
                    "origins":sorted({s.get("source","unknown") for s in row.get("sense_candidates",())})})
    return out


def score_pos(positions):
    def summarize(values):
        n=len(values)
        aligned=sum(p["aligned"] for p in values)
        result={k:FROZEN_STATUS(sum(p[k] for p in values),n)
                for k in ("aligned","recall","lex","context","final","selected","trusted_final")}
        result["aligned_only_context"]=FROZEN_STATUS(sum(p["context"] for p in values),aligned)
        return result
    groups=defaultdict(list)
    bins=defaultdict(list)
    for t in positions:
        groups["tag/"+t["tag"][0]].append(t)
        groups["frequency/"+("unattested" if not t["freq"] else "low_1_4" if t["freq"]<5 else
                              "medium_5_24" if t["freq"]<25 else "high_25_on")].append(t)
        if t["ambiguous"]:
            groups["multiple_candidates"].append(t)
        if isinstance(t["conf"],(int,float)):
            bins[min(9,max(0,int(t["conf"]*10)))].append(t)
    aggregate=summarize(positions)
    aggregate["groups"]={k:summarize(v) for k,v in sorted(groups.items())}
    aggregate["calibration"]=[{"bin":b,"n":len(bin),"mean_confidence":sum(t["conf"] for t in bin)/len(bin),
                                "observed_accuracy":sum(t["context"] for t in bin)/len(bin)} for b,bin in sorted(bins.items())]
    return aggregate


def scheme(ref,pred,request):
    expected=ref["expected"].copy()
    if expected.get("unknowns"):
        expected["unknowns"]=[value.upper() for value in expected["unknowns"]]
    row=FROZEN_GRADE.case(ref|{"tokens":request["tokens"], "expected":expected},pred)
    tags=pos_case(request,ref,pred)
    row["pos_contract"]=tags
    row["legacy_predicate"]=ref["expected"].get("predicate") in LEGACY_FRAMES
    row["predicate_scored"]=ref["expected"].get("predicate") is not None
    row["stratum"]=ref.get("stratum","UNDECLARED")
    row["family"]=ref.get("family","UNDECLARED")
    row["source"]=ref.get("source",row["stratum"])
    row["syntax_classes"]=pred["syntax"].get("rule_ids",[])
    row["validated_span_conservation"]=bool((pred.get("realization") or {}).get("valid"))
    row["world_writes"]=sum(c.get("verified_fact",False) for c in pred["cores"])
    return row


def main():
    cli=ArgumentParser(description=__doc__)
    for name in ("input","reference","prediction","out"):
        cli.add_argument("--"+name,type=Path,required=True)
    args=cli.parse_args()
    prompt,refs,answers=map(by_id,(args.input,args.reference,args.prediction))
    if prompt.keys()!=refs.keys() or refs.keys()!=answers.keys():
        raise ValueError("prediction, prompt, and evaluation identities differ")
    results=[scheme(r,answers[i],prompt[i]) for i,r in refs.items()]
    report=FROZEN_GRADE.aggregate(results)
    groups=defaultdict(list)
    for row in results:
        groups["stratum/"+str(row["stratum"])].append(row)
        groups["source/"+str(row["source"])].append(row)
        if row["status"]=="ACCEPT" and row["predicate_scored"]:
            groups["old_predicate_known" if row["legacy_predicate"] else "old_predicate_unregistered"].append(row)
        if row["decision"]=="UNRESOLVED":
            groups["actual_unresolved"].append(row)
    report["groups"]={k:FROZEN_GRADE.aggregate(group) for k,group in sorted(groups.items())}
    report["independent_pos"]=score_pos([p for row in results for p in row["pos_contract"]])
    report["literal_conservation"]={"valid":sum(r["validated_span_conservation"] for r in results),
                                    "accepted":sum(r["decision"]=="ACCEPT" for r in results)}
    report["verified_fact_writes"]=sum(row["world_writes"] for row in results)
    values=[row["latency_ms"] for row in answers.values()]
    if len(values)>1:
        report["latency_ms"]={"p50":median(values),"p95":quantiles(values,n=20,method="inclusive")[18]}
    report["sha256"]={key:sha(getattr(args,key)) for key in ("input","reference","prediction")}
    with args.out.open("x",encoding="utf8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    with gzip.open(args.out.with_suffix(".cases.jsonl.gz"),"xt",encoding="utf8") as stream:
        for row in results:
            stream.write(json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n")


if __name__=="__main__":
    main()
