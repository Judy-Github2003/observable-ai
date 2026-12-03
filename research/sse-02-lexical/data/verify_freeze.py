"""Codex, 2026-12-03. Independent verification without consulting SSE predictions."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

from freeze_panels import previous_texts, text_key


POSITIONS=frozenset("ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split())
SPLITS=("development","tuning","sealed")


def load(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(map(json.loads,f))


def verify(args):
    seal=json.loads((args.panels/"PANEL_FREEZE.json").read_bytes())
    old=previous_texts(args.baseline_zip)
    ud={}
    for fname in sorted(args.ud.glob("zh_gsdsimp-ud-*.conllu")):
        content=fname.read_bytes()
        raw=[line.partition(" = ")[2].strip() for line in content.decode("utf8").splitlines()
             if line.startswith("# text = ")]
        ud[fname.name]={"sha256":sha256(content).hexdigest(),"text_keys":{text_key(x) for x in raw},"raw_count":len(raw)}
    results={}
    seen=set()
    pair_index={}
    for part in SPLITS:
        p=args.panels
        data=seal["panel"][part]["files_sha256"]
        for name,digest in data.items():
            if sha256((p/name).read_bytes()).hexdigest()!=digest:
                raise ValueError("digest verification failed: "+name)
        a=load(p/f"{part}.inputs.jsonl")
        b=load(p/f"{part}.B.inputs.jsonl")
        g=load(p/f"{part}.reference.jsonl")
        assert len(a)==len(b)==len(g)==seal["panel"][part]["rows"]
        assert len({x["id"] for x in a})==len(a)
        texts=set()
        roles=Counter()
        label_risks=[]
        for src,raw,lab in zip(a,b,g,strict=True):
            assert set(src)=={"id","text","tokens"} and set(raw)=={"id","text"}
            assert src["id"]==lab["id"]==raw["id"] and src["text"]==raw["text"]
            assert "".join(src["tokens"])==src["text"] and len(src["tokens"])==len(lab["pos"])
            assert set(lab["pos"])<=POSITIONS
            texts.add(text_key(src["text"]))
            expected=lab["expected"]
            assert expected["status"] in {"ACCEPT","REJECT","UNRESOLVED"}
            if expected["status"]=="ACCEPT":
                roles[expected["kind"]]+=1
                head=expected["predicate"]
                if head is not None and not any(w==head and pos in {"VERB","ADJ","AUX"}
                                               for w,pos in zip(src["tokens"],lab["pos"],strict=True)):
                    label_risks.append({"id":src["id"],"warning":"predicate_head_not_VERB_ADJ_AUX"})
                if any(obj is None or obj not in src["tokens"] for obj in expected.get("objects") or []):
                    label_risks.append({"id":src["id"],"warning":"object_not_direct_token"})
            pair=lab.get("pair_group")
            if pair:
                pair_index.setdefault(pair,[]).append(expected["status"])
        assert not texts&seen and len(texts)==len(a)
        seen.update(texts)
        assert not texts & old
        results[part]={"verified_rows":len(a),"status":Counter(x["expected"]["status"] for x in g),
                      "grammar_labels_on_positive":roles,
                      "exact_overlap_by_UD_split":{k:len(texts&v["text_keys"]) for k,v in ud.items()},
                      "possible_annotation_warnings":label_risks,
                      "bounded_audit":True}
    good=sum(set(labels)=={"ACCEPT","REJECT"} and len(labels)==2 for labels in pair_index.values())
    return {"panel_freeze_sha256":sha256((args.panels/"PANEL_FREEZE.json").read_bytes()).hexdigest(),
            "prior_dedup_key_count":len(old),"no_intra_panel_exact_overlap":True,"no_exact_prior_overlap":True,
            "columns":{"A":["id","text","tokens"],"B":["id","text"]},
            "frozen_gold_changes":0,"verified_controlled_pairs":good,"splits":results,
            "ud":{k:{sub:v[sub] for sub in ("sha256","raw_count")} for k,v in ud.items()}}


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for flag in ("panels","baseline-zip","ud","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args()
    d=verify(a)
    a.out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:{x:y for x,y in v.items() if x!="possible_annotation_warnings"}|{"annotation_warning_count":len(v["possible_annotation_warnings"])} for k,v in d["splits"].items()},ensure_ascii=False))
