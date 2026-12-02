"""Codex, 2026-12-02. Index retained evidence without exporting item IDs or payloads."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from pathlib import Path
import gzip
import json


def info(path):
    with path.open("rb") as stream:
        sha = file_digest(stream, "sha256").hexdigest()
    result = {"bytes": path.stat().st_size, "sha256": sha}
    name = path.name
    if name.endswith((".jsonl", ".jsonl.gz")) or ".jsonl.pending" in name:
        opener = gzip.open if name.endswith(".gz") else open
        try:
            with opener(path, "rb") as stream:
                result["nonblank_lines"] = sum(bool(line.strip()) for line in stream)
        except (OSError, EOFError):
            result["format"] = "incomplete first attempt"
    return result


def build(root):
    private = root / "private"
    index = []
    counts = Counter()
    for path in sorted(private.rglob("*")):
        if not path.is_file() or path.is_symlink() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        short = path.relative_to(root).as_posix()
        row = {"path": short, "scope": short.split("/")[1], **info(path)}
        index.append(row)
        counts[row["scope"]] += 1
    return {
        "base": "build/failure-diagnosis-02/",
        "student_receives_references": False,
        "visibility": "Local research custody. This index contains hashes and path locators only.",
        "lookups": {
            "older source": "build/semantic-learning-02/private/release-E3/ and FDA-01 private source indexes",
            "cross-corpus case and turn": "private/census/HISTORICAL_INDEX_V3.private.jsonl.gz",
            "historical 650 targeted case": "private/SEALED_RUNTIME_SUMMARY.private.jsonl",
            "native oracle": "private/B2_E3.jsonl.gz, case_id to graph scope and matched trials",
            "historical scope intervention": "private/B3_composition_v2.jsonl.gz, id+turn to graph and intervention",
            "conversation factorial": "private/B5_factorial.jsonl.gz plus matching B5_factorial_judged.jsonl.gz",
            "training supervision census": "private/learning/whole-census/SUPERVISION_INDEX.private.jsonl.gz",
            "new diagnostic": "private/census/capability-v1, inputs/reference/grades separated by artifact",
            "notes": "Cases may overlap between historical cohorts. Nonblank physical lines are not a cross-cohort population count."
        },
        "files": index,
        "file_counts_by_scope": dict(counts),
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = build(args.build)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"Indexed {len(report['files'])} local evidence files")


if __name__ == "__main__":
    main()
