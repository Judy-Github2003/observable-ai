# Codex 2026-12-03. Prepare inputs without references for A and B predictors.
"""Physically strip teacher boundaries for B using only the frozen input file."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arm", choices=("A", "B"), required=True)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        raise ValueError("Output must be independent from the frozen input")
    payload = args.input.read_bytes()
    seen = set()
    lines = []
    for line in payload.decode("utf8").splitlines():
        row = json.loads(line)
        if not isinstance(row.get("id"), str) or row["id"] in seen:
            raise ValueError("Input rows require unique string identifiers")
        if not isinstance(row.get("text"), str):
            raise ValueError(f"{row['id']} has no text")
        seen.add(row["id"])
        blind = {name: row[name] for name in ("id", "text")}
        if args.arm == "A":
            tokens = row.get("tokens")
            if not isinstance(tokens, list) or not all(isinstance(t, str) for t in tokens):
                raise ValueError(f"{row['id']} has no teacher token boundaries")
            if "".join(tokens) != "".join(row["text"].split()):
                raise ValueError(f"{row['id']} tokens cannot reconstruct text")
            blind["tokens"] = tokens
        lines.append(json.dumps(blind, ensure_ascii=False) + "\n")
    result = "".join(lines).encode("utf8")
    args.output.write_bytes(result)
    receipt_path = args.output.with_suffix(".input_receipt.json")
    receipt_path.write_text(json.dumps(
        {"arm": args.arm, "rows": len(lines), "input_sha256": hashlib.sha256(payload).hexdigest(),
         "output_sha256": hashlib.sha256(result).hexdigest(),
         "allowed_fields": ["id", "text", "tokens"] if args.arm == "A" else ["id", "text"]},
        indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
