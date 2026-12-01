"""Freeze inputs and release before the first held-out run. Codex, 2026-12-01."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
LIMITS = {
    "provenance": 1.0, "silent_loss": 0, "critical_false_identity_merges": 0,
    "seen_fact": 0.95, "novel_composition": 0.85, "withheld_unknown": 0.95,
    "revoke_restore_replay": 1.0,
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(private):
    code_commit = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--", "."], text=True
    )
    if dirty:
        raise ValueError("freeze code and schema before issuing the study manifest")
    learned = json.loads((private / "teaching/teach.json").read_bytes())
    released = learned["release_id"]
    state = private / "teaching/state"
    if (state / "CURRENT").read_text(encoding="utf-8").strip() != released:
        raise ValueError("teaching release pointer differs")
    exam = private / "exam-frozen"
    receipt = json.loads((exam / "receipt.json").read_bytes())
    for name, expected in receipt["files"].items():
        if sha(exam / name) != expected:
            raise ValueError("exam bytes differ from independent receipt")
    if sha(private / "cohort.json") != receipt["cohort_sha256"]:
        raise ValueError("exam cohort differs")
    if sha(private / "lessons.json") != receipt["lessons_sha256"]:
        raise ValueError("exam lessons differ")
    paths = ("membership.json", "cohort.json", "lessons.json", "static_train.json",
             "teach-stage/inputs/train.json", "teach-stage/inputs/lessons.json",
             "teaching/teach.json", "teaching/isolation.json", "teaching/state/journal.jsonl")
    return {
        "status": "FROZEN_BEFORE_HELDOUT",
        "converter_freeze_manifest_sha256": sha(ROOT / "resource_lock.json"),
        "code_commit": code_commit,
        "code_native_lock_sha256": sha(ROOT / "student/native_lock.json"),
        "cohort_manifest_sha256": sha(ROOT / "cohort_manifest.json"),
        "teaching_manifest_sha256": sha(ROOT / "teaching_manifest.json"),
        "private_inputs_sha256": {path: sha(private / path) for path in paths},
        "official_exam_receipt_sha256": sha(exam / "receipt.json"),
        "official_exam_files_sha256": receipt["files"],
        "official_exam_case_counts": receipt["case_counts"],
        "thresholds": LIMITS,
        "student_release": learned,
        "student_snapshot_file_sha256": sha(state / "releases" / (released + ".json")),
        "arms": {
            "A": "structured query engine with no lexical knowledge",
            "B": "on-line local access to pinned TRAIN source lines at evaluation",
            "C": "static TRAIN graph, no native admission",
            "D": "native validated and activated release, source and network unreachable",
        },
        "negative_controls": ["single source-item revocation", "all-state ablation",
                              "identical restore replay", "frozen old endpoint comparison"],
        "eval_labels_disposition": "Local independent examiner only",
        "evaluation_interface": "opaque case_id and typed query without family or scoring",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    data = build(args.private)
    args.out.write_bytes((json.dumps(data, sort_keys=True, indent=2) + "\n").encode())
    print(data["code_commit"], sha(args.out))


if __name__ == "__main__":
    main()