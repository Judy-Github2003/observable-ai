"""Codex, 2026-12-03. Export only audited aggregates from STCN private evaluation."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import TASK, read, rows, save, sha
from grade import ratios, predicted


def summaries(private):
    src=private/"sealed-grade"
    pub=read(src/"GRADE.json")
    gold={row["id"]:row for row in rows(private/"data-author/sealed/references.jsonl")}
    all_arms={}
    stats={}
    for name in pub["arms"]:
        who={row["id"]:row["counts"] for row in rows(src/(name+".private.jsonl"))}
        if who.keys()!=gold.keys():
            raise ValueError("Sealed score membership mismatch")
        all_arms[name]=who
        strata=defaultdict(Counter)
        for key,r in gold.items():
            polarity="positive" if r["positive"] else "negative"
            for group in (polarity,polarity+"/"+r["level"],polarity+"/origin/"+r["origin"]):
                strata[group].update(who[key])
        stats[name]={group:{"counts": counts,"ratios":ratios(counts)} for group,counts in strata.items()}
    gains={}
    for name in ("boundary_exact","strict_semantic","answer_correct","control_pass"):
        vals=[all_arms["B1"][key].get(name,0)-all_arms["B0"][key].get(name,0) for key in gold]
        gains[name]={"gains":sum(x>0 for x in vals),"losses":sum(x<0 for x in vals),"net":sum(vals)}
    return {"overall":pub,"positive_and_negative":stats,"learned_vs_untrained_pairs":gains}


def main(root,evidence):
    private=root/"private"
    origin=read(root/"operations/BASELINE_RECEIPT.json")
    freeze=read(root/"operations/SEALED_CANDIDATE_FREEZE.json")
    for file,h in freeze["runtime_sources"].items():
        if sha(TASK/file)!=h:
            raise ValueError("The independent candidate changed after freeze")
    save(evidence/"INDEPENDENT_FREEZE.json",freeze)
    save(evidence/"BASELINE_RECEIPT.json",origin)
    independent=summaries(private)
    save(evidence/"INDEPENDENT_RESULTS.json",independent)
    save(evidence/"PUBLIC_FOUR_MODE.json",read(private/"public-candidate.jsonl.gz.receipt.json"))
    save(evidence/"NATIVE_WORD_TEST.json",read(private/"native-extra-grade/GRADE.json"))
    save(evidence/"FDA90_CAUSAL.json",read(private/"fda90/CAUSAL_RECEIPT.json"))
    save(evidence/"DEVELOPMENT_V1.json",read(private/"dev-grade-v1/GRADE.json"))
    groups=("learning-pass1","learning-pass2","learning-tune0","learning-tune1","learning-tune2")
    fitted={g:read(private/g/"RECEIPT.json") for g in groups}
    save(evidence/"SEGMENTATION_LEARNING.json",{"selected":"learning-pass1","suites":fitted,
              "policy":"fit=official train hashed 360; tune=official dev hashed 240; each process regenerates candidates",
              "comparison_scope":"The selected weights were frozen before the 800-item exam and score is compared with B0."})
    print(independent["learned_vs_untrained_pairs"])


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    for arg in ("root","evidence"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    main(a.root,a.evidence)
