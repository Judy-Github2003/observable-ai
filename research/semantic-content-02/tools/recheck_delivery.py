"""Verify an unpacked SC02 evidence bundle and optional private Release.

Codex, 2026-12-02. No network or source corpus access is required.
"""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import sqlite3
from contextlib import closing

HERE = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(relative):
    return json.loads((HERE / relative).read_bytes())


def verify(database=None):
    items = set()
    for line in (HERE / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        expected, relative = line.split("  ", 1)
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts or "\\" in relative or relative in items:
            raise ValueError(f"invalid integrity entry {relative}")
        if sha(HERE.joinpath(*path.parts)) != expected:
            raise ValueError(f"incorrect member digest {relative}")
        items.add(relative)
    production = read("production_manifest.json")
    active = read("active_release_manifest.json")
    report = read("evidence/FINAL_VERIFICATION.json")
    exam = read("evidence/FINAL_OFFLINE_EXAM.json")
    controls = read("evidence/NATIVE_CONTROLS.json")
    if len({report["release"]["release_id"], production["release_id"], active["release_id"],
            controls["release_id"], exam["release"]["release_id"]}) != 1:
        raise ValueError("evidence uses different final releases")
    expected = production["activated"]
    if not (sum(production["counts_by_category"].values()) ==
            sum(production["counts_by_provenance"].values()) == active["active_new_records"] == expected ==
            report["constraints"]["unique_ids"] == report["constraints"]["unique_assertions"] ==
            sum(batch["activated_count"] for batch in production["batch_receipts"])):
        raise ValueError("ledger totals disagree")
    if report["constraints"]["missing_dependencies"] or exam["isolation"]["external_model_calls"]:
        raise ValueError("dependency integrity or offline boundary failed")
    if database:
        if database.stat().st_size != active["artifact_bytes"] or sha(database) != active["data_and_code_sha256"]["activation_db"]:
            raise ValueError("local release state drift")
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT count(*) FROM knowledge").fetchone()[0] != expected:
                raise ValueError("runtime index size does not match the manifest")
    result = {"checksum_checked_files": len(items), "active": expected, "database_hash_rechecked": bool(database),
              "runtime_model_calls": exam["isolation"]["external_model_calls"]}
    print(json.dumps(result))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    arguments = parser.parse_args()
    verify(arguments.db)
