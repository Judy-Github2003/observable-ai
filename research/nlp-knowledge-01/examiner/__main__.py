"""Freeze local-only cases or score completed arm receipts. Codex, 2026-12-01."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from .cases import DESIGN, SEED, make
from .grade import grade
from .reference import stable


def write(path, data):
    path.write_bytes(stable(data) + b"\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def queries(cases):
    # No family, label, split, evidence, source-selection reason, or answer.
    return [{key: item[key] for key in ("case_id", "query")} for item in cases]


def generate(cohort, out, lessons=None):
    if out.exists():
        raise FileExistsError("choose a new directory for an immutable exam")
    dev, heldout, plan, revocation, quotas = make(read(cohort), read(lessons) if lessons else None)
    try:
        from jsonschema import Draft202012Validator
    except ImportError as err:
        raise SystemExit("Install the frozen jsonschema validator, then rerun.") from err
    schema = Path(__file__).resolve().parents[1] / "schemas" / "eval_case.schema.json"
    validator = Draft202012Validator(read(schema))
    for row in [*dev, *heldout, *(case for rows in revocation.values() for case in rows)]:
        validator.validate(row)

    out.mkdir(parents=True, exist_ok=False)
    for filename, obj in (
        ("dev_questions.json", queries(dev)), ("dev_gold.json", dev),
        ("questions.json", queries(heldout)), ("gold.json", heldout),
        ("intervention.json", plan),
        ("revocation_questions.json", queries(revocation["BASELINE"]) if revocation else []),
        ("revocation_gold.json", revocation),
    ):
        write(out / filename, obj)
    receipt = {
        "protocol_version": "1", "seed": SEED, "data_disposition": "LOCAL_ONLY",
        "cohort_sha256": digest(cohort), "lessons_sha256": digest(lessons) if lessons else None,
        "scheme": "exact structured equality with explicit statuses",
        "quotas": quotas,
        "case_counts": {"DEV": len(dev), "HELDOUT": len(heldout),
                        "REVOCATION_PHASE_ROWS": sum(map(len, revocation.values()))},
        "heldout_expected_status_counts": dict(Counter(row["expected_status"] for row in heldout)),
        "files": {path.name: digest(path) for path in sorted(out.iterdir())},
        "independence": "Project gold from frozen cohort and directional source data without student imports.",
    }
    write(out / "receipt.json", receipt)
    print(json.dumps(receipt["case_counts"], sort_keys=True))


def check(exam):
    receipt = read(exam / "receipt.json")
    for filename, expected in receipt["files"].items():
        name = Path(filename)
        if name.name != filename or digest(exam / name) != expected:
            raise ValueError("frozen examiner file differs from receipt")
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    new = actions.add_parser("generate")
    new.add_argument("--cohort", type=Path, required=True)
    new.add_argument("--out", type=Path, required=True)
    new.add_argument("--lessons", type=Path)
    verify = actions.add_parser("verify")
    verify.add_argument("--exam", type=Path, required=True)
    for action in ("grade", "grade-revocation"):
        score = actions.add_parser(action)
        score.add_argument("--gold", type=Path, required=True)
        score.add_argument("--answers", type=Path, required=True)
        score.add_argument("--out", type=Path, required=True)
        score.add_argument("--failures-out", type=Path)
    args = p.parse_args()
    if args.action == "generate":
        generate(args.cohort, args.out, args.lessons)
    elif args.action == "verify":
        print(json.dumps(check(args.exam)["case_counts"], sort_keys=True))
    else:
        check(args.gold.parent)
        gold = read(args.gold)
        actual = read(args.answers)
        if args.action == "grade":
            report, failures = grade(gold, actual)
        else:
            if actual.keys() != gold.keys():
                raise ValueError("revocation phases differ")
            evaluations = {phase: grade(gold[phase], actual[phase]) for phase in gold}
            report = {phase: row[0] for phase, row in evaluations.items()}
            failures = {phase: row[1] for phase, row in evaluations.items()}
            if gold:
                signature = lambda rows: sorted(
                    (row["case_id"], row["status"], stable(row["result"]),
                     stable(sorted(row.get("evidence_ids", [])))) for row in rows
                )
                report["baseline_restore_equal"] = signature(actual["BASELINE"]) == signature(actual["RESTORED"])
        write(args.out, report)
        if args.failures_out:
            write(args.failures_out, failures)
        print(json.dumps(report.get("totals", report), sort_keys=True))


if __name__ == "__main__":
    main()
