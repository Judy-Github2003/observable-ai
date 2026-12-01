"""Exact held-out scoring with independent critical controls. Codex, 2026-12-01."""

from collections import Counter, defaultdict
from statistics import median


def require_unique(records, label):
    by_id = {row["case_id"]: row for row in records}
    if len(by_id) != len(records):
        raise ValueError(f"duplicate {label} case ID")
    return by_id


def rate(left, right):
    return round(left / right, 6) if right else None


def grade(gold, answers):
    by_case = require_unique(gold, "gold")
    responses = require_unique(answers, "answer")
    if by_case.keys() != responses.keys():
        raise ValueError(f"answer coverage mismatch ({len(by_case.keys() - responses.keys())} missing, "
                         f"{len(responses.keys() - by_case.keys())} extra)")
    families = defaultdict(Counter)
    variants = defaultdict(Counter)
    counts = Counter()
    exact_status = defaultdict(Counter)
    critical_false_accept = 0
    false_identity_merges = 0
    fixed_failure_rows = []
    elapsed = []
    for identifier, expected in by_case.items():
        actual = responses[identifier]
        status = actual.get("status")
        got = actual.get("result")
        want = expected["expected_status"]
        status_ok = status == want
        value_ok = got == expected.get("expected") and "result" in actual
        ok = status_ok and value_ok
        family = expected["family"]
        subtype = expected["notes"]
        for row in (families[family], variants[subtype], counts, exact_status[want]):
            row.update(total=1, correct=int(ok), status_correct=int(status_ok))
        protected = expected.get("critical_control", False)
        if protected and want != "ACCEPTED" and status == "ACCEPTED":
            critical_false_accept += 1
        if subtype == "same_spelling_identity" and status == "ACCEPTED" and got is True:
            false_identity_merges += 1
        if ok and want in {"ACCEPTED", "AMBIGUOUS"}:
            counts["covered_correct_verification"] += 1
            evidence = actual.get("evidence_ids", [])
            counts["with_evidence_ids"] += int(isinstance(evidence, list) and bool(evidence) and all(isinstance(x, str) for x in evidence))
        if not ok:
            fixed_failure_rows.append({
                "case_id": identifier, "family": family, "type": subtype,
                "expected_status": want, "actual_status": status,
                "status_correct_result_differs": bool(status_ok and not value_ok),
            })
        n = actual.get("elapsed_ns")
        if isinstance(n, int) and n >= 0:
            elapsed.append(n)
    dict_counts = lambda values: {
        name: {**dict(summary), "accuracy": rate(summary["correct"], summary["total"])}
        for name, summary in sorted(values.items())
    }
    report = {
        "totals": {**dict(counts), "accuracy": rate(counts["correct"], counts["total"]),
                   "evidence_presence_among_correct_supported": rate(
                       counts["with_evidence_ids"], counts["covered_correct_verification"])},
        "by_family": dict_counts(families), "by_variant": dict_counts(variants),
        "by_expected_status": dict_counts(exact_status),
        "critical_false_accepts": critical_false_accept,
        "false_identity_merges": false_identity_merges,
        "latency_samples": len(elapsed),
        "median_answer_elapsed_ns": median(elapsed) if elapsed else None,
    }
    return report, fixed_failure_rows
