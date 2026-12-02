"""Codex, 2026-12-02: verify the scoped V2 code and optional private artifacts."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ensure_hash(path, expected):
    observed = digest(path)
    if observed != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return observed


def verify(root, parent=None, overlay=None, split=None):
    release = json.loads((root / "evidence/RELEASE_FREEZE.json").read_text(encoding="utf-8"))
    for rel, expected in release["files"].items():
        ensure_hash(root / rel, expected)
    local = {}
    if parent is not None:
        local["parent"] = ensure_hash(parent, release["parent_release_sha256"])
    if overlay is not None:
        local["overlay"] = ensure_hash(overlay, release["source_overlay"]["sha256"])
    if split is not None:
        local["split"] = ensure_hash(split, release["benchmark_split_sha256"])
    checks = root / "SHA256SUMS.txt"
    checked = 0
    if checks.is_file():
        for line in checks.read_text(encoding="utf-8").splitlines():
            sha, path = line.split("  ", 1)
            if (root not in (root / path).resolve().parents):
                raise ValueError("checksum path escapes package")
            ensure_hash(root / path, sha)
            checked += 1
    runner = shutil.which("python") if sys.platform == "win32" else sys.executable
    subprocess.run([runner, "-B", "-m", "unittest", "discover", "-s", "tests"],
                   cwd=root, check=True)
    subprocess.run([runner, "-B", "study.py"], cwd=root, check=True)
    # Check CLI with the shipped argument convention and expect a real graph.
    invocation = subprocess.run(
        [runner, "-B", "-X", "utf8", "-m", "scv2", "--route", "b", "小明把苹果吃了"],
        cwd=root, check=True, capture_output=True, encoding="utf-8")
    cli = json.loads(invocation.stdout)
    if cli["status"] != "RESOLVED" or cli["graph"]["predicate"] != "eat":
        raise AssertionError("student CLI graph changed")
    return {"review": "replayed", "release_id": release["release_id"], "checked_files": checked,
            "runtime_files_frozen": len(release["files"]), "private_artifact_hashes": local,
            "raw_cli_status": cli["status"], "raw_cli_predicate": cli["graph"]["predicate"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--split", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(Path(__file__).resolve().parent, args.parent, args.overlay, args.split)))
