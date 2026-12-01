"""Codex, 2026-12-01: verify both AES ledgers and schema-bound research artefacts."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .aes import EvidenceLedger, file_digest
from .catalogue import write_json


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(project, private=None):
    from jsonschema import Draft202012Validator

    validators = {name: Draft202012Validator(read(project / "schemas" / f"{name}.schema.json"))
                  for name in ("source_record", "evidence_record", "grammar_entry", "teaching_unit")}
    ledgers = [project / "evidence_registry.json"]
    catalogues = [(project / "grammar_curated.json", "grammar_entry"),
                  (project / "evidence" / "TEACHING_UNIT_PROPOSALS.json", "teaching_unit")]
    if private is not None:
        ledgers.append(private / "ud217_evidence_registry.json")
        catalogues.append((private / "ud217_grammar_candidates.json", "grammar_entry"))
    results = {}
    for path in ledgers:
        ledger = read(path)
        EvidenceLedger.replay(ledger, policy_sha256=ledger["policy_sha256"],
                              head_sha256=ledger["head_sha256"])
        source_records = ledger["policy"]["sources"]
        for row in source_records:
            validators["source_record"].validate(row)
        for row in ledger["records"]:
            validators["evidence_record"].validate(row)
        results[path.name] = {
            "sha256": file_digest(path), "head": ledger["head_sha256"],
            "registered_policy_sources": len(source_records),
            "records_count": len(ledger["records"]), "events": len(ledger["events"]),
            "records": dict(Counter(e["evidence_kind"] for e in ledger["records"])),
            "replay": "PASS", "source_record_schema": "PASS", "evidence_record_schema": "PASS",
        }
    for path, schema_name in catalogues:
        rows = read(path)
        for row in rows:
            validators[schema_name].validate(row)
        results[path.name] = {"sha256": file_digest(path), "records": len(rows), "schema": "PASS"}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--private-dir", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.project, args.private_dir)
    write_json(args.report, report)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
