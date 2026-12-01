"""Codex, 2026-12-01: audit curated public development cases against the frozen chart."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .aes import digest, file_digest
from .catalogue import write_json
from .inject import InjectionRelease
from .runtime import Session
from .runtime_rules import entries
from .teacher_annotations import CASES


# Repair cases need an actual earlier commitment. This context is an authored fixture.
REPAIR_CONTEXT = ["小王读书"]
CLARIFICATION_CONTEXT = ["小王给小李书", "他读书"]
ELLIPSIS_CONTEXT = {
    "event-transitive-object-gap": ["小王拿书"],
    "event-transitive-aspect-gap": ["小王读书"],
    "event-transfer-ellipsis": ["小张递给小赵钢笔"],
    "event-transfer-aspect-ellipsis": ["小张递给小赵钢笔"],
}


def outcome(rule_id, text, native_root, release, context=()):
    student = Session(native_root, released=release)
    for turn in context:
        student.analyze(turn)
    answer = student.analyze(text)
    trace = answer["trace"]
    chart = trace["chart"]
    final = chart["trace"][-1] if chart else {}
    complete_ancestry = set(final.get("complete_ancestry", ()))
    best_ancestry = set(final.get("best_ancestry", ()))
    applied = [event for event in chart["trace"]
               if event.get("event") == "construction_applied"
               and event.get("construction_id") == rule_id] if chart else []
    forest = {node["id"]: node for node in chart["forest"]} if chart else {}
    proofs = [
        {"node": event["node"], "span": event["span"], "class": event["python_class"],
         "output_category": event["category"],
         "value_kind": forest[event["node"]]["value"]["data"].get("kind"),
         "bindings": event["daughter_feature_proofs"], "effects": event["allowed_effects"],
         "selected": event["node"] in best_ancestry}
        for event in applied if event["node"] in complete_ancestry
    ]
    return {
        "text": text, "context": list(context), "status": answer["status"],
        "rule_applied": bool(applied),
        "rule_contributed_complete_derivation": any(event["node"] in complete_ancestry for event in applied),
        "rule_on_selected_path": rule_id in trace["grammar_ids_used"],
        "symbolic_output": answer["semantic_ir"], "reason": trace.get("reason"),
        "construction_proofs": proofs,
        "evidence_ids": trace["evidence_ids"], "model_calls": answer["model_calls"],
        "runtime_trace_sha256": digest(trace),
    }


def attest(native_root, em01_root=None):
    release = InjectionRelease.compile(em01_root=em01_root)
    observations = []
    chosen_ids = {record["grammar_id"] for record in release.rules}
    for entry in entries():
        rule_id = entry["grammar_id"]
        short = rule_id.rsplit(":", 1)[-1]
        if rule_id not in chosen_ids or short not in CASES:
            continue
        positive, negative, feature = CASES[short]
        context = REPAIR_CONTEXT if entry["operation"] == "repair" else (
            CLARIFICATION_CONTEXT if entry["operation"] == "clarify" else ELLIPSIS_CONTEXT.get(short, ())
        )
        pos = outcome(rule_id, positive, native_root, release, context)
        neg = outcome(rule_id, negative, native_root, release, context)
        if short == "attitude":
            first, second = pos["symbolic_output"] or {}, neg["symbolic_output"] or {}
            negative_contrast = first.get("factivity") == "PRESUPPOSED" and second.get("factivity") == "UNCOMMITTED"
            effect = "factivity_projections_differ"
        else:
            negative_contrast = not neg["rule_on_selected_path"]
            effect = "negative_does_not_select_target_rule"
        observations.append({"grammar_id": rule_id, "family": entry["family"],
                             "feature": feature, "positive": pos, "contrast": neg,
                             "selected_positive": pos["rule_on_selected_path"],
                             "negative_contrast": negative_contrast, "contrast_check": effect})
    summary = {
        "release_id": release.receipt["release_id"],
        "code_pins": release.receipt["code"],
        "released_rules": len(release.rules),
        "governance_engine": release.receipt["governance"]["engine"],
        "audit_kind": "authored development control, not independent linguistic review",
        "checking_code_sha256": file_digest(Path(__file__)),
        "counts": {
            "rule_pairs_tested": len(observations),
            "rule_pairs_missing": len(release.rules) - len(observations),
            "unique_input_texts": len({row[slot]["text"] for row in observations for slot in ("positive", "contrast")}),
            "positives_target_rule_applied": sum(row["positive"]["rule_applied"] for row in observations),
            "positives_target_rule_complete_derivation": sum(row["positive"]["rule_contributed_complete_derivation"]
                                                             for row in observations),
            "positives_target_rule_selected": sum(row["selected_positive"] for row in observations),
            "positives_selected_and_resolved": sum(row["selected_positive"] and row["positive"]["status"] == "RESOLVED"
                                                   for row in observations),
            "positive_resolved_and_contrast": sum(row["selected_positive"] and row["positive"]["status"] == "RESOLVED"
                                                  and row["negative_contrast"] for row in observations),
            "negative_contrasts_met": sum(row["negative_contrast"] for row in observations),
            "positive_status_distribution": dict(Counter(row["positive"]["status"] for row in observations)),
            "both_selected_positive_and_contrast": sum(row["selected_positive"] and row["negative_contrast"]
                                                       for row in observations),
            "model_calls": sum(row[slot]["model_calls"] for row in observations for slot in ("positive", "contrast")),
        },
        "observations": observations,
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart-root", type=Path, required=True)
    parser.add_argument("--em01-root", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    summary = attest(args.chart_root, args.em01_root)
    write_json(args.report, summary)
    print(json.dumps(summary["counts"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
