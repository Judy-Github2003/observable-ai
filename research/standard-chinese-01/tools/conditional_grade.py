"""Codex, 2026-12-03. Grade distinct conditioned diagnostic and rewrite panels after prediction freeze."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import rows, save, sha
from grade import predicted, scores, ratios


def conditioned(private,out):
    bank=private/"data-author"
    gold={x["id"]:x for x in rows(bank/"sealed/references.jsonl")}
    result={}
    for name in ("condition-C","condition-D","condition-D-noPOS"):
        total=Counter()
        observed_ids=set()
        cues=Counter()
        for pred in predicted(private/name):
            key=pred["id"]
            if key in observed_ids:
                raise ValueError("Duplicated diagnostic prediction")
            observed_ids.add(key)
            total.update(scores(pred,gold[key]))
            receipt=pred.get("forest",{}).get("hint_receipt",{})
            cues["provided"]+=receipt.get("provided",0)
            cues["matched"]+=sum(receipt.get("matched",{}).values())
            cues["pos_supplied"]+=sum("pos" in token for token in pred.get("tokens",()))
        if len(observed_ids)!=200:
            raise ValueError("Conditioned scope incomplete")
        baseline=Counter()
        for pred in predicted(private/"sealed-A"):
            if pred["id"] in observed_ids:
                baseline.update(scores(pred,gold[pred["id"]]))
        result[name]={"scores":total,"ratios":ratios(total),"base_a_same_members":baseline,
                      "base_a_ratios":ratios(baseline),"hint_evidence":cues,"independent_credit":False}
    file=bank/"diagnostic-F/references.jsonl"
    f_refs={row["id"]:row for row in rows(file)}
    rewrite={}
    for name in ("F-A","F-B"):
        totals=defaultdict(Counter)
        for row in predicted(private/name):
            ref=f_refs[row["id"]]
            version=ref.get("version",ref.get("family","not_indicated"))
            totals[version].update(scores(row,ref))
            totals["all"].update(scores(row,ref))
        if totals["all"]["cases"]!=len(f_refs):
            raise ValueError("F arm scope differs")
        rewrite[name]={k:{"counts":v,"rates":ratios(v)} for k,v in totals.items()}
    save(out,{"conditional_c_d":result,"rewrite_F":rewrite,"rewrite_ref_sha256":sha(file),
              "reference_sha256":sha(bank/"sealed/references.jsonl"),
              "interpretation":"Only existing comparable native syntax/lexical labels score C/D. F spans differ by version. No A/B credit."})
    print({key:{"cases":value["scores"]["cases"],"hints":value["hint_evidence"]} for key,value in result.items()},
          {name: data["all"]["counts"]["cases"] for name,data in rewrite.items()})


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--private",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    conditioned(a.private,a.out)
