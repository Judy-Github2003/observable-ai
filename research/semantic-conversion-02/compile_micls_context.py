"""Codex, 2026-12-02. Reproduce the local train-only contextual feature overlay."""
from argparse import ArgumentParser
from contextlib import closing
import hashlib
import json
from pathlib import Path
from time import perf_counter

from scvc02.micls_context import feature_overlay
from scvc02.sources import readonly


PARENT_SHA256 = "42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991"


def compile_overlay(parent, output, receipt):
    with parent.open("rb") as handle:
        source_digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if source_digest != PARENT_SHA256:
        raise ValueError("immutable SC02 parent differs from the verified release")
    start = perf_counter()
    with closing(readonly(parent)) as database:
        result = feature_overlay(database)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    with output.open("rb") as handle:
        result_sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
    report = {"parent_sha256": source_digest, "sha256": result_sha256,
              "output_bytes": output.stat().st_size,
              "stats": result["stats"], "feature_classes": result["feature_classes"],
              "seconds": perf_counter() - start,
              "data_custody": "local overlay; no source examples, definition strings, or held-out labels",
              "runtime": "explicit feature matches and source-local digest ranking"}
    with receipt.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for option in ("parent", "output", "receipt"):
        parser.add_argument("--" + option, type=Path, required=True)
    config = parser.parse_args()
    print(json.dumps(compile_overlay(config.parent, config.output, config.receipt), ensure_ascii=False))
