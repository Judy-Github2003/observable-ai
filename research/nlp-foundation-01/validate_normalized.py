"""Validate whole normalized files against Draft 2020-12. Codex, 2026-12-01."""

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

from nlpir import json_bytes


HERE = Path(__file__).resolve().parent


def structural_checker(schema, engine):
    if engine == "rust":
        from jsonschema_rs import JsonTextValidator, ValidationError
        validator = JsonTextValidator(schema, validate_formats=True)
        return validator.validate, ValidationError, "jsonschema-rs==" + version("jsonschema-rs")

    from jsonschema import Draft202012Validator, FormatChecker, ValidationError
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def check(line):
        validator.validate(json.loads(line))

    return check, ValidationError, "jsonschema==" + version("jsonschema")


def validate(paths, engine):
    schema_bytes = (HERE / "schemas/nlp_ir.schema.json").read_bytes()
    check, error_type, tool = structural_checker(json.loads(schema_bytes), engine)
    results = []
    for path in paths:
        start = perf_counter()
        kinds = Counter()
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for ordinal, line in enumerate(stream, 1):
                try:
                    check(line)
                except error_type as error:
                    field = getattr(error, "instance_path", getattr(error, "absolute_path", ()))
                    raise ValueError(f"{path.name}:{ordinal} fails schema at {field}") from None
                kinds[json.loads(line)["record_kind"]] += 1
                digest.update(line)
        result = {"path": path.name, "sha256": digest.hexdigest(), "count": sum(kinds.values()),
                  "kinds": dict(kinds), "elapsed_seconds": round(perf_counter() - start, 3),
                  "status": "PASS"}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    return {"schema": "Draft 2020-12", "schema_sha256": hashlib.sha256(schema_bytes).hexdigest(),
            "validator": tool, "files": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--engine", choices=("python", "rust"), default="python")
    parser.add_argument("jsonl", nargs="+", type=Path)
    args = parser.parse_args()
    args.receipt.write_bytes(json_bytes(validate(args.jsonl, args.engine)) + b"\n")


if __name__ == "__main__":
    main()
