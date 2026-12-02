"""Codex, 2026-12-02. Audit comparator behavior without touching frozen grades."""
from argparse import ArgumentParser
from collections import Counter
import importlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fda2.census import rows, sha
from fda2.core import Trace


def conjunction(children):
    return {"operator":"and","args":list(children)}


def event(predicate, actor, target):
    return {"predicate":predicate,"roles":{"agent":actor,"theme":target}}


def actual(predicate, actor, target):
    return {"predicate":predicate,"roles":{"agent":{"name":actor},"theme":{"name":target}}}


def comparison_probes(frozen):
    sys.path.insert(0,str(frozen/"research/semantic-conversion-01/benchmark"))
    comparator=importlib.import_module("score")
    buy=event("buy","甲","书")
    read=event("read","乙","图纸")
    buy_actual=actual("buy","甲","书")
    read_actual=actual("read","乙","图纸")
    hypotheses={"predicate":"buy","roles":{"agent":{"name":"甲"},"theme":{"name":"新书",
                 "type":"book","modifiers":["新"]}}}
    scores={}
    for name,wanted,observed in (
        ("identical",buy,buy_actual),
        ("pure_conjunction_order",conjunction([buy,read]),conjunction([read_actual,buy_actual])),
        ("before_argument_reverse",{"operator":"before","args":[buy,read]},
                                  {"operator":"before","args":[read_actual,buy_actual]}),
        ("mislabeled_role",event("buy","甲","图纸"),buy_actual),
        ("reference_more_than_legacy_comparator",{"predicate":"buy","roles":{"agent":"甲","theme":{"name":"新书","modifiers":["新"]}}},hypotheses),
        ("legal_alternative_with_strict_single_gold",event("read","甲","图纸"),actual("read","甲","图表")),
    ):
        try:
            strict=comparator.full(wanted,observed)
        except TypeError:
            strict=None  # Structured noun gold is outside this legacy signature.
        scores[name]={"strict":strict}
    scores["pure_conjunction_order"]["supplemental_equivalence"] = (
        comparator.full(buy,buy_actual) and comparator.full(read,read_actual))
    scores["before_argument_reverse"]["supplemental_equivalence"] = False
    scores["legal_alternative_with_strict_single_gold"]["alternative_labels"] = any(
        comparator.full(target,actual("read","甲","图表"))
        for target in (event("read","甲","图纸"),event("read","甲","图表")))
    scores["mislabeled_role"]["after_independent_reference_repair"] = comparator.full(buy,buy_actual)
    # Native UD helper consumes normalized form boundaries. This probe uses
    # unique character offsets so a repeated-word ambiguity cannot fake a hit.
    text="甲　读图册"
    token_rows=((1,"甲","NOUN",0,"root"),(2,"读","VERB",1,"dep"),(3,"图册","NOUN",2,"obj"))
    positions=comparator.ud_spans(text,token_rows)
    scores["normalized_span_is_not_raw_span"]={"compact_third":list(positions[-1]),
        "raw_third":[text.index("图册"),len(text)], "same_coordinate_frame":False}
    assert scores["identical"]["strict"] and not scores["pure_conjunction_order"]["strict"]
    assert not scores["before_argument_reverse"]["strict"] and scores["mislabeled_role"]["after_independent_reference_repair"]
    assert positions[-1]==(2,4)
    return scores,Path(comparator.__file__)


def audit(panel, frozen, out):
    cases={item["id"]:item for item in rows(panel/"references.jsonl")}
    counts=Counter((row["level"],row["reference_reliability"]) for row in cases.values())
    score,file=comparison_probes(frozen)
    t=Trace("FDA02-REFERENCE-AUDIT",{"scope":"B7 evaluator-only synthetic controls",
                                  "comparator_sha256":sha(file)})
    synthetic=t.obj("comparison_suite",tuple(score),origin="author")
    measures=t.obj("comparison_health",score,origin="grader",retain=True)
    t.event("run frozen strict comparator plus independent probes",[synthetic],[measures],
            code={"symbol":"census_reference_audit.comparison_probes","sha256":sha(Path(__file__))})
    payload={
        "status":"PARTIAL",
        "legacy_comparator_sha256":sha(file),
        "frozen_diagnostic_reference_sha256":sha(panel/"references.jsonl"),
        "diagnostic_reference_classes":[{"level":level,"class":tag,"n":n} for (level,tag),n in sorted(counts.items())],
        "synthetic_controls":score,"provenance":t.snapshot(),
        "historical_grade_changes":0,
        "limitations":["No independent full adjudication of all authored references.",
            "Potential operator, attachment and answer-projection risk remains a stratification, not a score correction.",
            "The supplemental arm permits only the predeclared pure conjunction and explicit alternate-gold probes."],
    }
    out.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(score,ensure_ascii=False))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("panel","frozen","out"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    audit(a.panel,a.frozen,a.out)
