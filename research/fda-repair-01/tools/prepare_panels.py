"""Codex, 2026-12-02. Freeze input-only and reference-only native panels for FR01."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import subprocess

from common import FDA03, assets, checksum, read, rows, save, verify, write_line


def prepare(build, out):
    release, _ = assets(build)
    source = build / "semantic-learning-02/private/corpus-expanded"
    manifest = read(source / "TRAINING_CUSTODY.json")
    prompts, labels = (source / (key + ".jsonl") for key in ("prompts", "labels"))
    if checksum(prompts) != manifest["prompts_sha256"] or checksum(labels) != manifest["labels_sha256"]:
        raise ValueError("Native frozen development corpus hash mismatch")
    references = {row["id"]: row for row in rows(labels) if row["development_origin"] in ("native_fit", "native_tune")}
    cohort = Counter(item["development_origin"] for item in references.values())
    if dict(cohort) != {"native_fit": 985, "native_tune": 65}:
        raise ValueError("Unexpected native cohort")
    out.mkdir(parents=True, exist_ok=False)
    seen = set()
    input_file, target_file = out / "native.prompt-only.jsonl", out / "native.labels-only.jsonl"
    with input_file.open("x", encoding="utf8", newline="\n") as writer, target_file.open(
        "x", encoding="utf8", newline="\n"
    ) as grader:
        for row in rows(prompts):
            case = row["id"]
            if case in references:
                if case in seen:
                    raise ValueError("Duplicate native prompt")
                seen.add(case)
                write_line(writer, {"id": case, "text": row["text"]})
                write_line(grader, references[case])
    if seen != references.keys():
        raise ValueError("Native prompt/label membership mismatch")
    baseline = verify(build)
    src = build / "failure-diagnosis-03"
    preserved = subprocess.check_output(["git", "-C", str(src / "worktree"), "rev-parse", "HEAD"], timeout=20).decode().strip()
    if preserved != FDA03:
        raise ValueError("FDA03 frozen worktree changed")
    archive = "FDA_03_RESULT_2026-12-02.zip"
    expected_archive = "af0b9ef3f434c6bbcfb896dce1e775b4c73ee52cf00172b768d9a5c94e7173cf"
    if checksum(src / archive) != expected_archive or checksum(out.parent.parent / "taskpack/baseline" / archive) != expected_archive:
        raise ValueError("FDA03 archive mismatch")
    baseline.update(fda03_commit=preserved, fda03_archive_sha256=expected_archive,
                    native_corpus_label_sha256=manifest["labels_sha256"],
                    native_corpus_prompt_sha256=manifest["prompts_sha256"])
    save(out / "BASELINE_RECEIPT.json", baseline)
    packet = {"native": {"counts": dict(cohort), "input": checksum(input_file), "labels": checksum(target_file)},
              "history650": {"cases": 650, "input": checksum(release / "predict-only/inputs.jsonl"),
                             "labels": checksum(release / "grading-only/references.jsonl")}}
    save(out / "PANEL_CUSTODY.json", packet)
    print(packet)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for option in ("build", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    prepare(args.build, args.out)
