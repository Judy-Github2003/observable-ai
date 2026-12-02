"""Codex, 2026-12-02. Prepare fixed development inputs and separately scoped labels."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from json import dumps
from pathlib import Path
from unicodedata import normalize
import sys

RESEARCH = Path(__file__).resolve().parents[2]
for location in (RESEARCH/"semantic-solver-01",RESEARCH/"semantic-conversion-02", RESEARCH/"semantic-learning-01"):
    sys.path.insert(0,str(location))
from solver01.native_frames import PREDICATE_PROJECTIONS
from sl01.capture import records, file_hash

SEED = "sl01-development-families-v1"
LAYERS = ("scope","predicate","role","value")
MAP = {projection.form:projection for projection in PREDICATE_PROJECTIONS}


def compact(text):
    return "".join(normalize("NFKC",text).split())


def partition(group):
    integer=int(sha256((SEED + "|" + group).encode()).hexdigest()[:8],16)%100
    return "fit" if integer<68 else "tune" if integer<84 else "calibration"


def projected_native(reference, text):
    source=compact(text)
    labels=[]
    rejected=Counter()
    for pred in reference.get("frames",()):
        projection=MAP.get(pred["pred"])
        if projection is None:
            rejected["unmapped_predicate"]+=1
            continue
        start,stop=pred["position"]
        anchor=[start-1,stop]
        if not 0<=anchor[0]<anchor[1]<=len(source) or source[anchor[0]:anchor[1]]!=compact(pred["pred"]):
            rejected["native_anchor_unaligned"]+=1
            continue
        roles={slot.label:slot for slot in projection.role_projection}
        for arg in pred["arguments"]:
            role=roles.get(arg["role"])
            if role is None:
                rejected["unmapped_role"]+=1
                continue
            start,stop=arg["position"]
            span=[start-1,stop]
            side="left" if stop<=anchor[0] else "right" if span[0]>=anchor[1] else "overlap"
            if (side!=role.position or not 0<=span[0]<span[1]<=len(source)
                    or source[span[0]:span[1]]!=compact(arg["value"])):
                rejected["native_role_unaligned"]+=1
                continue
            labels.append({"kind":"role","anchor":anchor,"span":span,"predicate":projection.identity,
                           "role":role.semantic.name,"references":[{"name":compact(arg["value"])}],
                           "observed_layers":["value"],"contract":projection.teacher_id,"origin":"AS-SRL native"})
    return labels,rejected


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",nargs=2,action="append",type=Path,required=True)
    parser.add_argument("--native",nargs=2,type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    rows=[]
    labels=[]
    origins=Counter()
    duplicates=Counter()
    sources=[]
    seen=set()
    for input_path,label_path in args.bundle:
        prompts={item["id"]:item for item in records(input_path)}
        counts=Counter()
        for item in records(label_path):
            if item.get("split","dev") not in {"dev","main_dev","development"}:
                raise ValueError("non-development reference supplied")
            ref=item["reference"]
            graph=ref.get("graph")
            if not graph:
                counts["no_graph"]+=1
                continue
            utterances=prompts[item["id"]]["turns"]
            if len(utterances)!=1:
                counts["not_a_single_aligned_turn"]+=1
                continue
            text=utterances[0]
            flat=compact(text).strip("。！？?!")
            if flat in seen:
                duplicates["exact_normalized"]+=1
                continue
            seen.add(flat)
            origin="prior_main_development" if item.get("source") else "prior_controlled"
            ident=origin+":"+item["id"]
            cluster="|".join(str(field) for field in (origin,item["group"],item.get("source","teacher"),
                            item.get("stratum","authored"),graph.get("predicate") or graph.get("operator") or "other"))
            split=partition(cluster)
            rows.append({"id":ident,"text":text,"local":False})
            labels.append({"id":ident,"cluster":cluster,"group":item["group"],"split":split,"origin":origin,
                           "references":[graph],"observed_layers":LAYERS,"local_labels":[]})
            counts["eligible_graph_reference"]+=1
            origins[origin]+=1
        sources.append({"prompts_sha256":file_hash(input_path),"references_sha256":file_hash(label_path),"counts":counts})
    assert sum(origins.values())==4004 or duplicates,"unexpected inherited development membership"
    if args.native:
        native_prompts,native_refs=args.native
        prompts={item["id"]:item for item in records(native_prompts)}
        audit=Counter()
        for item in records(native_refs):
            if item.get("split")!="dev" or item["reference"].get("mode")!="as_srl":
                continue
            audit["as_srl_candidates"]+=1
            text=prompts[item["id"]]["turns"][0]
            flat=compact(text).strip("。！？?!")
            if flat in seen:
                audit["duplicates"]+=1
                continue
            local,reject=projected_native(item["reference"],text)
            audit.update(reject)
            if not local:
                continue
            seen.add(flat)
            cluster="AS-SRL|"+local[0]["predicate"]
            ident="local:"+item["id"]
            rows.append({"id":ident,"text":text,"local":True})
            labels.append({"id":ident,"cluster":cluster,"group":"native_role","split":partition(cluster),
                           "origin":"AS-SRL","references":[],"observed_layers":[],
                           "local_labels":local})
            audit["local_units"]+=1
            audit["role_labels"]+=len(local)
        sources.append({"prompts_sha256":file_hash(native_prompts),"references_sha256":file_hash(native_refs),"counts":audit})
    for key,values in (("prompts",rows),("labels",labels)):
        with (args.out/(key+".jsonl")).open("x",encoding="utf-8",newline="\n") as stream:
            for row in values:
                stream.write(dumps(row,ensure_ascii=False,separators=(",",":"))+"\n")
    receipt={"source_bundles":sources,"origins":origins,"duplicates":duplicates,
             "partition_counts":Counter(row["split"] for row in labels),"seed":SEED,
             "prompts_sha256":file_hash(args.out/"prompts.jsonl"),"labels_sha256":file_hash(args.out/"labels.jsonl"),
             "separation":"normalized exact utterance deduplication, source/grammar/predicate families held together"}
    (args.out/"MANIFEST.json").write_text(dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(dumps(receipt,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
