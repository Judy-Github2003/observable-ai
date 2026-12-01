"""Combine source-specific manifest fragments and verify the published manifest schema."""

import argparse
import json
from pathlib import Path

from convert import HERE
from nlpir import json_bytes


CANONICAL_ACCESS = {"OPEN", "OFFICIAL_ACCESS", "ACCESS_PENDING", "BLOCKED", "NOT_USED", "ACQUIRED", "PARTIAL"}


def canonical(entry):
    """Normalize fragment metadata while keeping acquisition and format details."""
    if "primary_language" in entry and "rights" in entry:
        result = dict(entry)
    else:
        result = {}
        for key in ("source_id", "title", "source_url", "version", "retrieved_at", "files",
                    "limitations", "archive_sha256", "access_status"):
            result[key] = entry.get(key)
        language = entry["language"]
        result["language"] = language.split("+") if isinstance(language, str) else language
        result["primary_language"] = result["language"][0]
        result["resource_type"] = entry.get("resource_type", "lexical knowledge")
        result["upstream_ref"] = entry.get("upstream_ref", entry.get("version_pin"))
        result["access_route"] = entry.get("access_route", entry.get("source_reference"))
        result["formats"] = entry.get("formats", [entry.get("native_format", "see resource audit")])
        result["dependency_ids"] = entry.get("dependency_ids", entry.get("requires", []))
        result["counts"] = {
            "source_reported": entry.get("source_reported_counts", {}),
            "measured_source_inventory": entry.get("counts", {}),
            "normalized_count_ref": "conversion_manifest.json",
        }
        rights = entry.get("rights", {})
        string_fields = {
            "commercial_use": "UNKNOWN",
            "redistribution_raw": "UNKNOWN",
            "redistribution_derived": "UNKNOWN",
            "share_alike": "UNKNOWN",
            "attribution": entry.get("attribution_text", "See resource audit"),
        }
        for field in ("code_license", "data_license", "model_license", "corpus_text_license",
                      "license_url", "access_agreement"):
            rights.setdefault(field, entry.get(field))
        for field, default in string_fields.items():
            rights.setdefault(field, str(entry.get(field, default)))
        result["rights"] = rights
        result["metadata"] = {
            key: value for key, value in entry.items() if key not in result and key != "files"
        }
    result["access_status"] = result.get("access_status") or "BLOCKED"
    if result["access_status"] not in CANONICAL_ACCESS:
        raise ValueError(f"unknown source access state: {result['access_status']}")
    result["data_license"] = result.get("data_license") or result["rights"]["data_license"] or "UNKNOWN"
    result["license_url"] = result.get("license_url") or result["rights"].get("license_url")
    result["rights"].setdefault("corpus_text_license", None)
    result["rights"].setdefault("share_alike", "UNKNOWN")
    return result


def build(out):
    from jsonschema import Draft202012Validator, FormatChecker
    schema = json.loads((HERE / "schemas/resource_manifest.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    checker = Draft202012Validator(schema, format_checker=FormatChecker())
    combined = []
    for path in sorted((HERE / "manifests").glob("*.json")):
        for original in json.loads(path.read_bytes()):
            entry = canonical(original)
            try:
                checker.validate(entry)
            except Exception as error:
                raise ValueError(f"{path.name} / {entry['source_id']}: {error.message}") from error
            combined.append(entry)
    keys = {source["source_id"] for source in combined}
    if len(keys) != len(combined):
        raise ValueError("duplicate source ID")
    for entry in combined:
        if set(entry["dependency_ids"]) - keys:
            raise ValueError(f"{entry['source_id']}: missing dependency")
    out.write_bytes(json_bytes(combined) + b"\n")
    return combined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "resource_manifest.json")
    args = parser.parse_args()
    entries = build(args.output)
    print(f"Validated {len(entries)} source entries against the manifest schema")


if __name__ == "__main__":
    main()
