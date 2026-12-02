"""Codex, 2026-12-02: validate frozen SCVC02 and replay it after extraction."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(root, parent, overlay, context):
    frozen = json.loads((root / "evidence/RELEASE_FREEZE.json").read_text(encoding="utf-8"))
    checks = {}
    for line in (root / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        path = (root / name).resolve()
        if root not in path.parents or sha(path) != expected:
            raise ValueError(f"scope or SHA-256 mismatch: {name}")
        checks[name] = expected
    for name, expected in frozen["files"].items():
        if checks.get(name) != expected:
            raise ValueError(f"freeze mismatch: {name}")
    if checks.get("evidence/SEALED_CUSTODY_STRICT.json") != frozen["custody_summary_sha256"]:
        raise ValueError("frozen sealed custody receipt does not match")
    dependencies = (
        ("parent", parent, "parent_database_sha256"),
        ("overlay", overlay, "previous_overlay_sha256"),
        ("context", context, "context_overlay_sha256"),
    )
    for name, path, field in dependencies:
        if sha(path) != frozen[field]:
            raise ValueError(f"dependency mismatch: {name}")
    python = shutil.which("python") if sys.platform == "win32" else sys.executable
    subprocess.run([python, "-B", "-X", "utf8", "-W", "error", "-m", "unittest", "discover", "-s", "tests"],
                   check=True, cwd=root, stdout=sys.stderr)
    command = [python, "-B", "-X", "utf8", "-m", "scvc02", "--route", "b", "--source-db", str(parent),
               "--source-overlay", str(overlay), "--context-overlay", str(context),
               "--trace", "小王买了书，接着送给了小李。"]
    raw = json.loads(subprocess.check_output(command, cwd=root, encoding="utf-8"))
    if raw["status"] != "RESOLVED" or raw["graph"].get("operator") != "sequence":
        raise ValueError("unpacked raw sequence no longer resolves")
    linked = raw["graph"]["args"][1]["roles"]
    if linked["agent"]["name"] != "小王" or linked["theme"]["name"] != "书" or linked["recipient"]["name"] != "小李":
        raise ValueError("unpacked typed sharing changed")
    return {"release_id": frozen["release_id"], "files_sha256_verified": len(checks),
            "runtime_sha256_verified": len(frozen["files"]), "dependency_hashes_verified": len(dependencies),
            "real_input_status": raw["status"], "typed_share": "PASS", "reported_source_reads": "immutable"}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("parent", "overlay", "context"):
        p.add_argument("--" + field, type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(verify(Path(__file__).resolve().parent, a.parent, a.overlay, a.context), ensure_ascii=False))
