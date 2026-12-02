"""Codex, 2026-12-02. Source and mechanism ablations on declared raw probes."""
from argparse import ArgumentParser
from collections import Counter
from json import dumps, loads
from pathlib import Path
import sys

from replay import digest
from scvc02.engine import canonical
from solver02.engine import GradedEngine

SAMPLES = (
    ("scope", "只有小王买书，小李才看见书"),
    ("concession", "虽然小王买了书，但是小李没有看见书"),
    ("role", "书被小王送给小李"),
    ("later", "小王买了一本书，后来送给小李"),
    ("quoted", "小王说小李没有看见书"),
    ("ambiguity", "小王去银行"),
    ("source", "学校发生事故"),
    ("source-control", "学校鼓励学生买书"),
    ("sense", "小王吃苹果"),
    ("conflict", "苹果把小王吃了"),
    ("nested", "如果小王买书，那么小李看见书，而且老师看见书"),
    ("handoff", "小王把材料交给老师，老师转给学生"),
)
FACTORS = (
    "AS-SRL","HowNet","COW","exact-aliases","normalization","soft-role","weighted-binding",
    "graded-retention","diverse-retention","propagation","root-order","new-construction","graded-memory",
    "compact-search","fragment-compaction","validation-cache",
)


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("source","overlay","context-overlay","weights","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    config = loads(args.weights.read_bytes())
    audit = Counter()

    def block(name, _):
        if name.startswith("socket."):
            audit[name] += 1
            raise RuntimeError(name)

    sys.addaudithook(block)
    result = {}
    for feature in ("reference",*FACTORS):
        disabled = () if feature=="reference" else (feature,)
        engine=GradedEngine(args.source,overlay=args.overlay,context_overlay=args.context_overlay,
                            mode="hybrid",disabled=disabled,**config)
        arm = {}
        for ident,text in SAMPLES:
            got=engine.parse(text,route="b")
            best=got["best"]
            arm[ident]={"status":got["status"],"preferred_graph":best["graph"] if best else None,
                        "preferred_score":best["score"] if best else None,"retained":len(got["interpretations"]),
                        "first_ids":[row["candidate_id"] for row in got["interpretations"][:12]],
                        "alias_merges":sum(len(row.get("exact_alias_alternatives",())) for row in got["interpretations"]),
                        "used":got["trace"].get("used"),"decision":got["decision"]}
        session=engine.session("b")
        turns=[session.turn(text) for text in ("小红把苹果放进盒子","盒子在教室","苹果在哪里")]
        arm["dialogue"]={"answer":turns[-1].get("answer"),"state":turns[-1].get("state")}
        result[feature]=arm
        engine.sources.close()
    comparisons={}
    for feature in FACTORS:
        first=result["reference"]; second=result[feature]
        comparisons[feature]={"different_top1":sum(canonical(a["preferred_graph"])!=canonical(second[k]["preferred_graph"])
                                     for k,a in first.items() if k!="dialogue"),
                              "different_display":sum(a["first_ids"]!=second[k]["first_ids"]
                                     for k,a in first.items() if k!="dialogue"),
                              "different_dialogue":first["dialogue"]["answer"]!=second["dialogue"]["answer"]}
    data={"frozen_weights":digest(args.weights),"authored_probes":dict(SAMPLES),"network_audit":audit,
          "comparisons":comparisons,"observations":result}
    args.output.write_text(dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
