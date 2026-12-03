"""Codex independent examiner, 2026-12-03. Freeze source-authored SSE02 panels."""
from pathlib import Path
from zipfile import ZipFile
from collections import Counter, defaultdict
import argparse
import hashlib
import json
import re
import sys
import unicodedata

BASELINE = "80e8f5f0cfcc11ca1218d356ce837c13a6bf9e9d"
VERSION = "sse02-panels.v1"
SEED = "SSE02 independent exam 2026-12-03"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(row):
    return (json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()


def text_key(text):
    return "".join(c for c in unicodedata.normalize("NFC",text) if not c.isspace() and not unicodedata.category(c).startswith("P"))


def lines(path):
    with path.open(encoding="utf-8-sig") as f:
        yield from (line.strip() for line in f if line.strip() and not line.lstrip().startswith("#"))


def modifier(kind,target,value):
    return dict(kind=kind,target=target,value=value)


def gold(status="ACCEPT",kind=None,subject=None,predicate=None,objects=None,roles=None,
         voice=None,mods=None,scopes=None,unknowns=None,base_concept=None):
    return dict(status=status,syntax_status={"ACCEPT":"COMPLETE","REJECT":"INCOMPLETE","UNRESOLVED":"UNRESOLVED"}[status],
                support=None,kind=kind,subject=subject,predicate=predicate,objects=objects,
                roles=roles,voice=voice,modifiers=mods,scopes=scopes,unknowns=unknowns,
                base_concept=base_concept)


def evidence(track,category,pred):
    return {"annotation":"independent_codex_reviewer","source_class":track,
            "fda_expected_focus":category,"predicate_form":pred}


def compose(scene, group, partition):
    """Productive, explicitly labeled constructions over independent scene facts."""
    actor, verb, obj, owner, place, adj, classifier, time, tool = scene
    a,v,o,u,l,q,c,t,k=actor,verb,obj,owner,place,adj,classifier,time,tool
    typ=gold(kind="SVO",subject=a,predicate=v,objects=[o],
             roles=dict(agent=a,theme=o),voice="ACTIVE")
    def add(family, sentence, pos, result, pair=None):
        words=sentence.split()
        tags=pos.split()
        assert len(words)==len(tags),(scene,sentence,pos)
        return dict(words=words,pos=tags,expected=result,case_group=group,family=family,
                    partition=partition,stratum="structured_controlled",pair_group=(group+"-"+pair if pair else None),
                    metadata=evidence("independent_scene_contract",family,v))
    def p(family,sentence,pos,*,mods=None,scopes=None,pair=None,**changes):
        return add(family,sentence,pos,typ|changes|dict(modifiers=mods,scopes=scopes),pair)
    def n(family,sentence,pos,*,pair=None,status="REJECT"):
        return add(family,sentence,pos,gold(status),pair)
    yield p("svo_overt",f"{a} {v} {o} 。","NOUN VERB NOUN PUNCT",mods=[],pair="object")
    yield n("missing_overt_object",f"{a} {v} 。","NOUN VERB PUNCT",pair="object")
    yield p("perfective",f"{a} {v} 了 {o} 。","NOUN VERB PART NOUN PUNCT",
            mods=[modifier("ASPECT",v,"了")],pair="aspect")
    yield n("preposed_perfective",f"{a} 了 {v} {o} 。","NOUN PART VERB NOUN PUNCT",pair="aspect")
    yield p("negative",f"{a} 没有 {v} {o} 。","NOUN ADV VERB NOUN PUNCT",
            mods=[modifier("NEGATION",v,"没有")],scopes=["NEGATION"],pair="neg-subject")
    yield n("negative_subject_gap",f"没有 {v} {o} 。","ADV VERB NOUN PUNCT",pair="neg-subject")
    yield p("volition",f"{a} 想 {v} {o} 。","NOUN AUX VERB NOUN PUNCT",
            mods=[modifier("MODALITY",v,"想")],scopes=["WISH"],pair="wish-object")
    yield n("volition_object_gap",f"{a} 想 {v} 。","NOUN AUX VERB PUNCT",pair="wish-object")
    yield p("object_owner",f"{a} {v} {u} 的 {o} 。","NOUN VERB NOUN PART NOUN PUNCT",
            mods=[modifier("OWNER",o,u)],pair="owner")
    yield n("stranded_modifier",f"{a} {v} {u} 的 {o} 的 。","NOUN VERB NOUN PART NOUN PART PUNCT",pair="owner")
    yield p("quantified_object",f"{a} {v} 两 {c} {o} 。","NOUN VERB NUM NOUN NOUN PUNCT",
            mods=[modifier("QUANTITY",o,"两"+c)],pair="quantity")
    yield n("quantity_inversion",f"{a} {v} {c} 两 {o} 。","NOUN VERB NOUN NUM NOUN PUNCT",pair="quantity")
    yield p("subject_owner",f"{u} 的 {a} {v} {o} 。","NOUN PART NOUN VERB NOUN PUNCT",
            mods=[modifier("OWNER",a,u)])
    yield p("subject_temporal",f"{a} {t} {v} {o} 。","NOUN NOUN VERB NOUN PUNCT",
            mods=[modifier("TIME",v,t)])
    yield p("qualifier_object",f"{a} {v} {q} 的 {o} 。","NOUN VERB ADJ PART NOUN PUNCT",
            mods=[modifier("ATTRIBUTE",o,q+"的")])
    yield p("polar_question",f"{a} {v} 了 {o} 吗 ？","NOUN VERB PART NOUN PART PUNCT",
            kind="QUESTION",scopes=["QUESTION"],mods=[modifier("ASPECT",v,"了")])
    yield p("adverbial_instrument",f"{a} 用 {k} {v} {o} 。","NOUN ADP NOUN VERB NOUN PUNCT")
    yield p("unknown_instrument",f"{a} 用 归属 未知 的 {k} {v} {o} 。","NOUN ADP NOUN ADJ PART NOUN VERB NOUN PUNCT",
            unknowns=["owner"])
    yield p("basic_disposal",f"{a} 把 {o} {v} 了 。","NOUN ADP NOUN VERB PART PUNCT",
            kind="BA",mods=[modifier("ASPECT",v,"了")])
    yield p("overt_passive",f"{o} 被 {a} {v} 了 。","NOUN ADP NOUN VERB PART PUNCT",
            kind="BEI",subject=o,objects=[],voice="PASSIVE",mods=[modifier("ASPECT",v,"了")])
    yield p("guarded_condition",f"如果 {a} {v} {o} ， 那么 {u} 会 检查 {o} 。",
            "SCONJ NOUN VERB NOUN PUNCT ADV NOUN AUX VERB NOUN PUNCT",kind="CONDITIONAL",
            scopes=["CONDITIONAL","MODAL"])
    yield n("condition_no_consequent",f"如果 {a} {v} {o} 。","SCONJ NOUN VERB NOUN PUNCT")
    yield n("standalone_np",f"{u} 的 {q} {o} 。","NOUN PART ADJ NOUN PUNCT")
    yield n("no_overt_verb",f"{a} {t} {o} 。","NOUN NOUN NOUN PUNCT")
    yield n("quote_no_close",f"{u} 说 ： “ {a} {v} {o} 。","NOUN VERB PUNCT PUNCT NOUN VERB NOUN PUNCT")
    yield n("truncated_disposal",f"{a} 把 {o} 。","NOUN ADP NOUN PUNCT")
    yield n("unknown_predicate",f"{a} 陌义待审 {o} 。","NOUN X NOUN PUNCT",status="UNRESOLVED")
    yield n("invented_construction",f"{a} 把 {l} 予其 {o} 。","NOUN ADP NOUN X NOUN PUNCT",status="UNRESOLVED")


TAG={"N":"NOUN","V":"VERB","J":"ADJ","D":"ADV","A":"AUX","R":"PRON","G":"PROPN",
     "P":"ADP","T":"PART","M":"NUM","C":"CCONJ","S":"SCONJ","E":"DET","Z":"PUNCT","X":"X"}


def authored(path,partition):
    for number,line in enumerate(lines(path),1):
        parts=line.split("|")
        if len(parts)!=3:
            raise ValueError(f"{path.name}:{number}: need kind|head indices|words/tags")
        kind,slots,text=parts
        words,tags=zip(*(item.rsplit("/",1) for item in text.split()),strict=True)
        tags=[TAG[x] for x in tags]
        base=None
        if kind in {"NO","UNK"}:
            expected=gold("REJECT" if kind=="NO" else "UNRESOLVED")
        else:
            atoms=slots.split(",")
            if len(atoms)<2:
                raise ValueError(f"{path.name}:{number}: incomplete head annotation")
            subj,pred,*objs=[words[int(x)-1] if x.isdigit() else None for x in atoms]
            scopes=None
            if "+" in kind:
                kind,*scopes=kind.split("+")
            if "@" in kind:
                kind,base=kind.split("@")
            if kind in {"SVO","SV","SVOO","BA"}: voice="ACTIVE"
            elif kind=="BEI": voice="PASSIVE"
            else: voice=None
            expected=gold(kind=kind,subject=subj,predicate=pred,objects=objs,voice=voice,
                          scopes=scopes,base_concept=base)
        tup=list(words)
        group=f"{partition}-authored-{number:04}"
        yield dict(words=tup,pos=tags,expected=expected,
                   case_group=group,family="written-"+kind,partition=partition,
                   stratum="independently_authored_written",pair_group=None,
                   metadata=evidence("individual_teacher_authored","written:"+kind,expected["predicate"]))


def input_only(case):
    return dict(id=case["id"],text="".join(case["words"]),tokens=case["words"])


def reference_only(case,old):
    row={k:v for k,v in case.items() if k not in {"words"}}
    pred=row["metadata"]["predicate_form"]
    row["metadata"]["legacy_predicate"]=(pred in old if pred else None)
    row["boundary_valid"]=True
    return row


def read_old(args):
    sys.path.insert(0,str(args.sse01))
    from sse.grammar_rules import FRAMES
    return frozenset(FRAMES)


def previous_texts(archive):
    with ZipFile(archive) as z:
        select=[n for n in z.namelist() if n.endswith(("/sealed.inputs.jsonl","/development.inputs.jsonl","/public_inputs.jsonl"))]
        return {text_key(r["text"]) for n in select for line in z.read(n).splitlines()
                if line and "text" in (r:=json.loads(line.decode("utf-8-sig")))}


def heldout_hash(paths):
    return {name:sha(p.read_bytes()) for name,p in paths.items()}


def main():
    cmd=argparse.ArgumentParser(description=__doc__)
    for flag in ("authoring","out","sse01","baseline-zip"):
        cmd.add_argument("--"+flag,type=Path,required=True)
    args=cmd.parse_args()
    old=read_old(args)
    old_text=previous_texts(args.baseline_zip)
    constants={}
    data={}
    scenes={}
    for part,key in (("development","D"),("tuning","T"),("sealed","S")):
        scene_path=args.authoring/f"{part}.scenes.txt"
        prose_path=args.authoring/f"{part}.authored.txt"
        constants.update({p.name:sha(p.read_bytes()) for p in (scene_path,prose_path) if p.is_file()})
        grouped=defaultdict(list)
        scenes[part]=[line.split() for line in lines(scene_path)]
        assert len({s[1] for s in scenes[part]})==len(scenes[part])
        for ix,chunks in enumerate(scenes[part],1):
            for row in compose(chunks,f"{key}-scene-{ix:04}",part):
                grouped[row["case_group"]].append(row)
        if prose_path.is_file():
            for row in authored(prose_path,part):
                grouped[row["case_group"]].append(row)
        data[part]=[row for rows in grouped.values() for row in rows]
    for i,a in enumerate(scenes):
        for b in list(scenes)[i+1:]:
            assert {s[1] for s in scenes[a]}.isdisjoint({s[1] for s in scenes[b]}),(a,b)
    assert set(data)=={"development","tuning","sealed"}
    args.out.mkdir(parents=True,exist_ok=True)
    manifests={}
    used=set(old_text)
    for part,key in (("development","D"),("tuning","T"),("sealed","S")):
        excluded=Counter()
        selected=[]
        for row in sorted(data[part],key=lambda x:(x["stratum"]!="independently_authored_written",sha((SEED+" ".join(x["words"])).encode()))):
            text="".join(row["words"])
            canonical=text_key(text)
            if canonical in used:
                excluded[row["stratum"]]+=1
                continue
            used.add(canonical)
            selected.append(row)
        sorted_rows=sorted(selected,key=lambda x:sha(("order:"+SEED+" ".join(x["words"])).encode()))
        front=args.out/(part+".inputs.jsonl")
        ref=args.out/(part+".reference.jsonl")
        bare=args.out/(part+".B.inputs.jsonl")
        with front.open("wb") as x,ref.open("wb") as y,bare.open("wb") as q:
            for ordinal,row in enumerate(sorted_rows,1):
                case=row|{"id":f"SSE02-{key}{ordinal:05}"}
                source=input_only(case)
                assert " ".join(source["tokens"]).replace(" ","")==source["text"]
                x.write(encode(source))
                y.write(encode(reference_only(case,old)))
                q.write(encode({k:source[k] for k in ("id","text")}))
        pairs=Counter(r["pair_group"] for r in sorted_rows if r["pair_group"])
        predicates=Counter(r["metadata"]["predicate_form"] for r in sorted_rows
                           if r["expected"]["status"]=="ACCEPT" and r["metadata"]["predicate_form"])
        manifests[part]={"counts_by_expected_status":Counter(r["expected"]["status"] for r in sorted_rows),
                          "counts_by_stratum":Counter(r["stratum"] for r in sorted_rows),
                          "files_sha256":heldout_hash({p.name:p for p in (front,ref,bare)}),
                          "rows":len(sorted_rows),
                          "unique_positive_root_predicates":len(predicates),
                          "positive_out_of_legacy":sum(n for pred,n in predicates.items() if pred not in old),
                          "positive_distinct_out_of_legacy_predicates":sum(pred not in old for pred in predicates),
                          "paired_groups_complete":sum(n==2 for n in pairs.values()),
                          "dedupe_removed_exact":excluded,
                          "structured_scenes":len(scenes[part]),
                          "positive_scope_annotated":sum(bool(r["expected"].get("scopes")) for r in sorted_rows),
                          "modifiers_explicitly_annotated":sum(r["expected"].get("modifiers") is not None for r in sorted_rows)}
    manifest={"schema":VERSION,"baseline":BASELINE,"seed":SEED,"panel":manifests,
              "authored_sources_sha256":constants,"prior_exact_dedup_keys":len(old_text),
              "license":"New task-author project text, source data absent. Independent authorship by Codex evaluation sub-agent.",
              "statement":"Exact normalized text dedup among all panels and against baseline exposed text. Disjoint base verb forms for structured scenes; authored forms can overlap by design. Root grammar families shared but scene-level cluster dependence reported. No tuning or candidate output used to set reference labels.",
              "source_mode":"Individually written separate from independently reviewed structured composition."}
    (args.out/"PANEL_FREEZE.json").write_bytes(encode(manifest))
    print(json.dumps(manifests,ensure_ascii=False,indent=2,default=list))


if __name__=="__main__":
    main()
