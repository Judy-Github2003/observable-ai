"""Codex, 2026-12-02. Rehash FDA-03 private evidence and the frozen FDA-02 custody set."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from zipfile import ZipFile
import json
import os
import stat
import subprocess


BASE_HEAD = "b8346d226b2fbdae769947da429ae306aecb8b39"
BASE_INDEX = "evidence/PRIVATE_EVIDENCE_INDEX.json"
BASE_INDEX_SHA256 = "3299017ed2459d2054cc76154d37fb52b68d4f6d694c8b59d258f04bb7080686"
BASE_FILE_COUNT = 991
CATEGORIES = {
    "historical": "historical_replay_and_opportunities",
    "historic_opportunity": "historical_replay_and_opportunities",
    "panel": "opportunities_coverage_and_replay",
    "kernel": "isolation_and_performance",
    "public": "isolation_and_performance",
    "knowledge": "knowledge_sources_cache_and_interventions",
    "learning": "learning_samples_gradients_and_updates",
    "l6": "learning_samples_gradients_and_updates",
    "meta": "fault_injection_and_observer_integrity",
    "reference": "reference_review",
    "success": "success_counterfactuals",
    "inherited": "inherited_test_logs",
    "baseline": "prior_custody_metadata",
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    data = (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return sha256(data).hexdigest()


def stamp(path):
    entry = path.lstat()
    if not stat.S_ISREG(entry.st_mode):
        raise ValueError(f"Unexpected file type in custody inventory: {path}")
    return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns


def tree_stamps(directory):
    def raise_walk_error(error):
        raise error

    entries = {}
    for root, directories, files in os.walk(directory, onerror=raise_walk_error):
        current = Path(root)
        for name in directories:
            child = current / name
            metadata = child.lstat()
            attributes = getattr(metadata, "st_file_attributes", 0)
            if not stat.S_ISDIR(metadata.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Unexpected directory type in custody inventory: {child}")
        for name in files:
            file = current / name
            entries[file.relative_to(directory).as_posix()] = stamp(file)
    return entries


def category(name):
    first = name.casefold().split("/", 1)[0]
    return next((group for prefix, group in CATEGORIES.items() if first.startswith(prefix)), "other_private")


def index_private(root):
    before = tree_stamps(root)
    rows = []
    changed_during_read = set()
    for name, original in sorted(before.items()):
        path = root / name
        try:
            rows.append({"path": name, "category": category(name), "bytes": original[2], "sha256": digest(path)})
            if stamp(path) != original:
                changed_during_read.add(name)
        except FileNotFoundError:
            changed_during_read.add(name)
    after = tree_stamps(root)
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    changed.update(changed_during_read)
    return {
        "format": "fda03-private-evidence-index-v1",
        "path_base": "FDA03 build/private",
        "status": "UNSTABLE" if changed else "VERIFIED",
        "file_count": len(rows),
        "byte_count": sum(row["bytes"] for row in rows),
        "file_counts_by_category": dict(Counter(row["category"] for row in rows)),
        "changed_during_scan": sorted(changed),
        "files": rows,
    }


def git_snapshot(worktree):
    def read(*args):
        env = os.environ | {"GIT_OPTIONAL_LOCKS": "0"}
        return subprocess.check_output(["git", "-C", str(worktree), *args], timeout=45, env=env)

    head = read("rev-parse", "HEAD").decode().strip()
    status = read("status", "--porcelain=v1", "--untracked-files=all")
    return {"head": head, "clean": not status, "status_sha256": sha256(status).hexdigest()}, read


def custody_rows(document, array, hash_field):
    rows = {}
    for entry in document[array]:
        name = entry["path"]
        relative = PurePosixPath(name)
        if (name != relative.as_posix() or "\\" in name or ".." in relative.parts
                or len(relative.parts) < 2 or relative.parts[0] != "private" or name in rows):
            raise ValueError("Invalid or duplicate path in the FDA02 custody receipt")
        rows[name] = entry[hash_field]
    if len(rows) != BASE_FILE_COUNT:
        raise ValueError("Unexpected historical custody-set count")
    return rows


def check_baseline(root):
    earlier = root.parent / "failure-diagnosis-02"
    worktree = earlier / "worktree"
    before, git = git_snapshot(worktree)
    frozen = git("show", f"{BASE_HEAD}:research/failure-diagnosis-02/{BASE_INDEX}")
    initial_bytes = (root / "private/BASELINE_PRIVATE_READONLY_CHECK.json").read_bytes()
    initial = json.loads(initial_bytes)
    expected = custody_rows(initial, "checks", "expected_sha256")
    with ZipFile(root / "reference/baseline/FDA_02_RESULT_2026-12-02.zip") as archive:
        frozen_archive_index = archive.read(BASE_INDEX)
    if (sha256(frozen).hexdigest() != BASE_INDEX_SHA256
            or initial["baseline_index_sha256"] != BASE_INDEX_SHA256
            or initial["counts"] != {"VERIFIED": BASE_FILE_COUNT}
            or frozen_archive_index != frozen
            or custody_rows(json.loads(frozen), "files", "sha256") != expected):
        raise ValueError("FDA02 custody receipt or pinned index disagrees with frozen Git and ZIP")

    old_private = (earlier / "private").resolve(strict=True)
    rows = []
    stamps = {}
    for name, expected_sha in sorted(expected.items()):
        path = earlier / name
        result = {"path": name, "expected_sha256": expected_sha, "actual_sha256": None}
        try:
            if not path.resolve(strict=True).is_relative_to(old_private):
                raise ValueError("Historical custody path escapes its private evidence root")
            stamps[name] = stamp(path)
            result["actual_sha256"] = digest(path)
            result["status"] = "VERIFIED" if result["actual_sha256"] == expected_sha else "HASH_MISMATCH"
        except FileNotFoundError:
            result["status"] = "MISSING"
        rows.append(result)
    for result in rows:
        name = result["path"]
        if name in stamps:
            try:
                if stamp(earlier / name) != stamps[name]:
                    result["status"] = "CHANGED_DURING_SCAN"
            except FileNotFoundError:
                result["status"] = "MISSING"

    after, _ = git_snapshot(worktree)
    counts = dict(Counter(row["status"] for row in rows))
    return {
        "format": "fda03-postrun-baseline-custody-v1",
        "status": "VERIFIED" if counts == {"VERIFIED": BASE_FILE_COUNT} and before == after
        and before["clean"] and before["head"] == BASE_HEAD else "REVIEW",
        "baseline_receipt_sha256": sha256(initial_bytes).hexdigest(),
        "frozen_index_sha256": BASE_INDEX_SHA256,
        "frozen_zip_git_index_match": True,
        "counts": counts,
        "old_worktree_before": before,
        "old_worktree_after": after,
        "checks": rows,
    }


def run(root):
    custody = check_baseline(root)
    inventory = index_private(root / "private")
    operations = root / "operations"
    inventory_sha = write_json(operations / "PRIVATE_EVIDENCE_INDEX.json", inventory)
    custody_sha = write_json(operations / "POSTRUN_BASELINE_PRIVATE_CHECK.json", custody)
    status = "PASS" if inventory["status"] == custody["status"] == "VERIFIED" else "REVIEW"
    receipt = {
        "format": "fda03-private-index-public-receipt-v1",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "fda03_private_file_count": inventory["file_count"],
        "fda03_private_byte_count": inventory["byte_count"],
        "fda03_private_path_categories": inventory["file_counts_by_category"],
        "fda03_private_inventory_sha256": inventory_sha,
        "fda03_changed_during_scan_count": len(inventory["changed_during_scan"]),
        "fda02_original_private_file_counts": custody["counts"],
        "fda02_frozen_index_sha256": custody["frozen_index_sha256"],
        "fda02_postrun_custody_sha256": custody_sha,
        "fda02_frozen_head": BASE_HEAD,
        "fda02_worktree_clean_at_frozen_head_before_and_after": (
            custody["old_worktree_before"] == custody["old_worktree_after"]
            and custody["old_worktree_before"]["clean"]
            and custody["old_worktree_before"]["head"] == BASE_HEAD
        ),
    }
    write_json(root / "worktree/research/failure-diagnosis-03/evidence/PRIVATE_INDEX_RECEIPT.json", receipt)
    print(json.dumps(receipt, sort_keys=True))
    return status == "PASS"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, required=True, help="FDA03 local build directory")
    arguments = parser.parse_args()
    raise SystemExit(0 if run(arguments.build_root.resolve(strict=True)) else 1)
