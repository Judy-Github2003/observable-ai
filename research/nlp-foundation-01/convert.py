"""Pinned, deterministic source-to-JSONL conversion. Codex, 2026-12-01."""

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from nlpir import VERSION, identity, json_bytes, validate_semantics


HERE = Path(__file__).resolve().parent
VALIDATION_STRIDE = 200


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_manifest(path):
    """A source ID and file path are unique within one manifest."""
    manifest = json.loads(path.read_bytes())
    if not isinstance(manifest, list):
        raise ValueError("resource manifest must be a list")
    seen = set()
    for source in manifest:
        identifier = source["source_id"]
        if identifier in seen:
            raise ValueError(f"duplicate manifest source: {identifier}")
        seen.add(identifier)
        files = [entry["path"] for entry in source["files"]]
        if len(files) != len(set(files)):
            raise ValueError(f"duplicate manifest path in {identifier}")
    return manifest


def pinned_path(root, file):
    path = (root / file["path"]).resolve()
    if not path.is_relative_to(root) or Path(file["path"]).is_absolute():
        raise ValueError(f"path escapes raw root: {file['path']}")
    if path.stat().st_size != file["bytes"] or sha256(path) != file["sha256"]:
        raise ValueError(f"raw file differs from frozen manifest: {file['path']}")
    return path


def adapter(name):
    # Treat source manifest as data. Only the fixed registry can dispatch Python.
    module, function = ADAPTERS[name]
    return getattr(import_module("adapters." + module), function)


ADAPTERS = {
    "wn_lmf": ("lexical", "wn_lmf"),
    "princeton_wndb": ("lexical", "princeton_wndb"),
    "hownet_core": ("lexical", "hownet_core"),
    "ud_conllu": ("syntax", "load"),
    "cfn_sentences": ("cfn", "load_sentences"),
    "cfn_frames": ("cfn", "load_frames"),
    "cfn_documentation": ("cfn", "load_documentation"),
    "propbank_frames": ("predicate", "propbank_frames"),
    "propbank_pointers": ("predicate", "propbank_pointers"),
    "propbank_skeleton": ("predicate", "propbank_skeleton"),
    "verbnet_xml": ("predicate", "verbnet_xml"),
    "cpb_frames": ("predicate", "cpb_frames"),
    "cpb_pointers": ("predicate", "cpb_pointers"),
}


@contextmanager
def new_output(out):
    """Publish one fully written directory. Competing calls refuse the same target."""
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = out.parent / ("." + out.name + ".conversion.lock")
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        if out.exists():
            raise FileExistsError("conversion requires a new output directory")
        with TemporaryDirectory(prefix=".conversion-", dir=out.parent) as name:
            staging = Path(name) / "result"
            staging.mkdir()
            yield staging
            if out.exists():
                raise FileExistsError("another process populated the output path")
            staging.rename(out)
    finally:
        lock.unlink()

def convert(raw, manifest_path, out, *, converter_sha, selected=(), schema_check=False):
    raw, out = raw.resolve(), out.resolve()
    if raw == out or out.is_relative_to(raw) or raw.is_relative_to(out):
        raise ValueError("conversion output must be separate from immutable raw resources")
    manifest = load_manifest(manifest_path)
    by_id = {source["source_id"]: source for source in manifest}
    if set(selected) - by_id.keys():
        raise ValueError(f"unknown requested sources: {set(selected) - by_id.keys()}")
    schema_path = HERE / "schemas/nlp_ir.schema.json"
    checker = None
    if schema_check:
        from jsonschema import Draft202012Validator, FormatChecker
        schema = json.loads(schema_path.read_bytes())
        Draft202012Validator.check_schema(schema)
        checker = Draft202012Validator(schema, format_checker=FormatChecker())

    receipts = []
    with new_output(out) as staging:
        for source in manifest:
            source_id = source["source_id"]
            if selected and source_id not in selected:
                continue
            if not source_id or any(not (ch.isascii() and (ch.isalnum() or ch in "_.-")) for ch in source_id):
                raise ValueError(f"invalid source name {source_id!r}")
            paths = [(pinned_path(raw, file), file) for file in source["files"]]
            importable = [(path, file) for path, file in paths if file.get("adapter")]
            if not importable:
                receipts.append({"source_id": source_id, "version": source["version"],
                                 "status": source["access_status"], "records": None})
                continue
            counts, statuses, diagnostics = Counter(), Counter(), Counter()
            identities = set()
            filename = source_id + ".jsonl"
            target = staging / filename
            file_counts = {}
            validated = 0
            signatures = set()
            with target.open("wb") as stream:
                for path, file in importable:
                    file_counts[file["path"]] = 0
                    for index, item in enumerate(adapter(file["adapter"])(path, source, file)):
                        validate_semantics(item)
                        kind = item["record_kind"]
                        if checker and (index % VALIDATION_STRIDE == 0 or kind not in signatures):
                            checker.validate(item)
                            signatures.add(kind)
                            validated += 1
                        doc_id = item["document"]["document_id"]
                        if doc_id in identities:
                            raise ValueError(f"duplicate record identity: {doc_id}")
                        identities.add(doc_id)
                        source_ref, = item["provenance"]["source_records"]
                        exact_lineage = dict(source_id=source_id, version=source["version"],
                                             license=source["data_license"], license_url=source.get("license_url"))
                        if (source_ref["path"] != file["path"] or source_ref["source_id"] != source_id
                                or source_ref["version"] != source["version"]
                                or doc_id != identity(source_id, source["version"], kind, source_ref["record_id"])
                                or source_ref["source_file_sha256"] != file["sha256"]
                                or exact_lineage not in item["provenance"]["license_lineage"]):
                            raise ValueError(f"inconsistent frozen source identity: {doc_id}")
                        stream.write(json_bytes(item) + b"\n")
                        counts[kind] += 1
                        statuses[item["status"]] += 1
                        diagnostics.update(
                            note if isinstance(note, str) else str(note.get("code", "unspecified"))
                            for note in item["diagnostics"]
                        )
                        file_counts[file["path"]] += 1
            receipts.append({
                "source_id": source_id, "version": source["version"],
                "status": "CONVERTED", "records": len(identities), "kinds": dict(counts),
                "ir_statuses": dict(statuses), "diagnostics": dict(diagnostics),
                "file_record_counts": file_counts, "checked_semantic_records": len(identities),
                "checked_json_schema_records": validated,
                "output": {"path": filename, "sha256": sha256(target), "bytes": target.stat().st_size},
            })
            print(f"{source_id}: {len(identities):,} records", flush=True)
        receipt = {
            "ir_version": VERSION, "schema_sha256": sha256(schema_path),
            "converter_commit": converter_sha, "resource_manifest_sha256": sha256(manifest_path),
            "draft2020_12_sample_stride_per_file": VALIDATION_STRIDE if checker else None,
            "sources": receipts,
        }
        (staging / "conversion_manifest.json").write_bytes(json_bytes(receipt) + b"\n")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=HERE / "resource_manifest.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--converter-commit", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--schema-check", action="store_true")
    args = parser.parse_args()
    convert(args.raw, args.manifest, args.out, converter_sha=args.converter_commit,
            selected=args.source, schema_check=args.schema_check)


if __name__ == "__main__":
    main()
