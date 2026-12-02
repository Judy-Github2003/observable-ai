"""Codex, 2026-12-02. Hash-verified streamed evidence and explicit local replay."""
from hashlib import file_digest
import gzip
import json
from pathlib import Path

from .core import digest, verify


def sha256_file(path):
    with Path(path).open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def traces(path):
    path = Path(path)
    if path.suffix not in {".jsonl", ".gz"}:
        yield json.loads(path.read_bytes())
        return
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def check_file(path, *, expected_sha256=None, schema=None):
    observed = sha256_file(path)
    if expected_sha256 is not None and observed != expected_sha256:
        raise ValueError("evidence file hash differs")
    runs = set()
    totals = {key: 0 for key in ("nodes", "events", "edges", "scopes")}
    from collections import Counter
    gaps = Counter()
    for item in traces(path):
        if schema is not None:
            from .schema import validate
            validate(item, schema)
        result = verify(item)
        run = item["context"]["run_id"]
        if run in runs:
            raise ValueError("duplicate run in stream")
        runs.add(run)
        for key in totals:
            totals[key] += result[key]
        gaps.update(result["evidence_gaps"])
    if not runs:
        raise ValueError("empty evidence stream")
    return {"runs": len(runs), **totals, "sha256": observed, "evidence_gaps": dict(gaps),
            "bundled_schema_validated": schema is not None}


def load_run(path, run_id=None):
    chosen = None
    for item in traces(path):
        if run_id is None or item["context"]["run_id"] == run_id:
            if chosen is not None:
                raise ValueError("run is ambiguous, select one run ID")
            chosen = item
    if chosen is None:
        raise KeyError(run_id)
    return chosen


def replay(execute, request, *, expected_input, expected_output):
    """Call a locally supplied adapter and compare exact input and functional result."""
    if digest(request) != expected_input:
        raise ValueError("replay input pin differs")
    outcome = execute(request)
    found = digest(outcome)
    return {"equal": found == expected_output, "expected_output_sha256": expected_output,
            "actual_output_sha256": found, "input_sha256": expected_input}
