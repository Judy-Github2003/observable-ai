"""Codex, 2026-12-03. Evidence-side strata from exact local train-only UD witnesses."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import csv
import json

from independent_recount import rows


def bins(n):
    if n==0: return "unseen"
    if n<=2: return "low_1_2"
    if n<=9: return "mid_3_9"
    return "high_10_plus"


def sentences(path):
    with path.open("r",encoding="utf-8-sig") as stream:
        state=[]
        for line in stream:
            if line.startswith("#"):
                continue
            if not line.strip():
                if state:
                    yield state
                    state=[]
                continue
            cells=line.split("\t")
            if len(cells)!=10 or not cells[0].isdigit() or not cells[6].isdigit():
                continue
            state.append(tuple(cells))
        if state:
            yield state


def load_training(paths):
    cnt=Counter()
    tally=Counter()
    patterns=Counter()
    sources={}
    for path in paths:
        if not path.name.endswith("-ud-train.conllu"):
            raise ValueError("reference strata only accept train partition")
        sources[path.name]=sha256(path.read_bytes()).hexdigest()
        for sent in sentences(path):
            cnt["sentences"]+=1
            children={}
            for item in sent:
                index,form,lemma,pos,*_,head,dep,deps,misc=item
                cnt["tokens"]+=1
                tally[form,pos]+=1
                children.setdefault(head,[]).append(dep.split(":")[0])
            for item in sent:
                index,form,lemma,pos,*_,head,dep,deps,misc=item
                if pos not in {"VERB","AUX","ADJ"}:
                    continue
                cnt["eligible_verb_adj_aux"]+=1
                roles=children.get(index,())
                patterns[(form,"overt-subject")]+= "nsubj" in roles
                patterns[(form,"transitive")]+= "nsubj" in roles and "obj" in roles
                patterns[(form,"intransitive")] += "nsubj" in roles and not ({"obj","iobj","xcomp","ccomp","obl"} & set(roles))
                patterns[(form,"transfer")] += "nsubj" in roles and "obj" in roles and "iobj" in roles
                patterns[(form,"clausal-complement")] += "nsubj" in roles and "ccomp" in roles
    return tally,patterns,sources,cnt


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--train",type=Path,action="append",required=True)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    tally,patterns,sources,cnt=load_training(args.train)
    strata=Counter()
    combos=Counter()
    summary={"covered":"Exact spelling only. Absence in listed train artifacts does not prove missing skill.",
             "counts":cnt,"source_sha256":sources,
             "disclaimer":"Constructions are corpus observations. A direct object observation cannot establish an obligatory slot."}
    form_count=Counter()
    for (form,pos),count in tally.items(): form_count[form]+=count
    for row in rows(args.reference):
        expectation=row["expected"]
        meta=row.get("metadata") or {}
        if expectation["status"]!="ACCEPT" or not (pred:=meta.get("predicate_form")):
            continue
        seen=bins(form_count[pred])
        scope="legacy" if meta.get("legacy_predicate") else "out_of_legacy"
        contains_verb=tally[pred,"VERB"]>0
        strata[(scope,seen,"verb_witness" if contains_verb else "no_verb_witness")]+=1
        family={"SVO":"transitive","SVOO":"transfer","SV":"intransitive",
                "BA":"transitive","BEI":"transitive","QUOTE":"clausal-complement"}.get(expectation.get("kind"))
        if family:
            combos[(scope,expectation.get("kind"),"seen" if patterns[pred,family] else "not_observed")]+=1
    summary["positive_reference_strata"]=[{"legacy_group":scope,"raw_form_frequency":seen,"verb_witness":verb,"requests":n}
                                         for (scope,seen,verb),n in sorted(strata.items())]
    summary["matched_train_construction_observations"]=[{"legacy_group":scope,"gold_family":family,"observed":ob,"requests":n}
                                                        for (scope,family,ob),n in sorted(combos.items())]
    args.out.write_text(json.dumps(summary, ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(summary,ensure_ascii=False))
