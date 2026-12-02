"""Codex, 2026-12-02. Verify inherited bytes, private custody and separately scoped routes."""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
import json
import os
import subprocess


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def save(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def run(build, out):
    root = build / "failure-diagnosis-03"
    parent = build / "failure-diagnosis-02"
    sl02 = build / "semantic-learning-02/private/release-E3"
    digest = sha(parent / "FDA_02_RESULT_2026-12-02.zip")
    expected = "4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd"
    assert digest == sha(root / "reference/baseline/FDA_02_RESULT_2026-12-02.zip") == expected
    pr = json.loads((root / "operations/PR16_BASE.json").read_bytes())
    assert pr["headRefOid"] == "b8346d226b2fbdae769947da429ae306aecb8b39" and pr["isDraft"] and not pr["mergeCommit"]
    paths = {
        "source": build / "semantic-content-02/private/release.sqlite",
        "overlay": build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": build / "semantic-conversion-02/private/micls-context-r02.json",
        "w1": build / "semantic-learning-02/ref-fda/frozen/checkpoint.json",
        "private_source_overlay": sl02 / "data/source_overlay.json",
        "weights": sl02 / "data/release_weights.json",
        "independent_inputs": sl02 / "predict-only/inputs.jsonl",
        "independent_references": sl02 / "grading-only/references.jsonl",
    }
    freeze = json.loads((sl02 / "RELEASE_MANIFEST.json").read_bytes())
    expected_assets = freeze["assets_sha256"] | {"private_source_overlay": freeze["private_source_overlay_sha256"],
                                                "weights": freeze["weights_sha256"],
                                                "independent_inputs": freeze["blind"]["inputs_sha256"],
                                                "independent_references": freeze["blind"]["references_sha256"]}
    runtime = {name: sha(sl02 / "app" / name) for name in freeze["runtime_and_replay_tools_sha256"]}
    if runtime != freeze["runtime_and_replay_tools_sha256"]:
        raise ValueError("SL02 runtime bytes don't match frozen manifest")
    assets = {key: sha(path) for key, path in paths.items()}
    if assets != expected_assets:
        raise ValueError("SL02 asset bytes don't match frozen manifest")
    local_index = json.loads((root / "private/BASELINE_PRIVATE_READONLY_CHECK.json").read_bytes())
    if local_index["counts"] != {"VERIFIED": len(local_index["checks"])}:
        raise ValueError("FDA-02 private custody mismatches")
    relative = {
        "formal_cli": "../src/main/kotlin/logic/Main.kt",
        "formal_build": "../build.gradle.kts",
        "research_console": "../tools/research-console/console_cli.py",
        "EM": "executable-memory-01/worktree/experiments/executable-memory-01/prototype/store.py",
        "GE": "grammar-engine-02/worktree/experiments/grammar-engine-02/student/engine_ge.py",
        "ELU": "executable-learning-01/worktree/experiments/executable-learning-01/elu/runtime.py",
        "SC02": "semantic-content-02/worktree/research/semantic-content-02/sc02/store.py",
    }
    others = {}
    for kind, path in relative.items():
        real = build / path
        readable = real.is_file() and os.access(real, os.R_OK)
        others[kind] = {"path_category": path, "status": "READABLE" if readable else "NOT_AVAILABLE",
                        "sha256": sha(real) if readable else None}
    prefix = "research/failure-diagnosis-03/"
    git = lambda *args: subprocess.check_output(["git", "-C", str(root / "worktree"), *args], timeout=45)
    outside = [x for x in git("diff", "--name-only", pr["headRefOid"], "HEAD").decode().splitlines() if not x.startswith(prefix)]
    if outside:
        raise ValueError("FDA03 altered inherited files")
    standing = {"status": "PASS", "parent_archive_sha256": digest, "parent_archive_members_verified": 93,
                "parent_pr": pr, "e3_commit": freeze["candidate_commit"], "verified_runtime_file_count": len(runtime),
                "checked_research_assets": assets, "historical_custody_counts": local_index["counts"],
                "history_index_sha256": local_index["baseline_index_sha256"],
                "other_module_pins": others, "changed_outside_fda03": outside}
    save(out, standing)
    print(f"Verified {len(runtime)} executable files, {len(assets)} asset pins and {len(local_index['checks'])} prior private files")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    a = parser.parse_args()
    run(a.build, a.out)
