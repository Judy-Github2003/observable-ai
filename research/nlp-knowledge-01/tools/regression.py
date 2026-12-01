"""Replay the frozen EL01/CMP01 endpoint and compare stored results. Codex, 2026-12-01."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


EL01_COMMIT = "25fbac1a716ab80699c84d19ca768d1bcb952c4a"
BASELINE_FILES = {
    "public.jsonl": "61463441a4e2d93c67b4323cdc3ee7bb9f334f20e7953acc3b200b5ca633f5c5",
    "language.jsonl": "f1a05728ea176c14c610b2f3eafc81c94127d4fe855bfbdc705963912d3bd512",
    "holdout.jsonl": "a7973c28e0bb167fc239e396d52d0eb6a413b4ceea8e9d6f000d6f36e7abf30f",
    "r3_public.jsonl": "c23ce2baa6dd2308d6ff4aca8bbaab708ef02384bb6f1a07ddd78b38f60627a5",
    "publication.jsonl": "f70102e5a72a7dde343dfd39868d1304e66a6b47e76be9168724474023490ddf",
    "faults.jsonl": "04f6a028ad8f664ba0ec1f3fdfb715a0f2da9f88cdfd6d94d217431c55a68a47",
}
STORED_FILES = {
    "OLD_REPLAY.jsonl": "8fe8716bd234fd295c8798ad3f1d0ebe803a587ab25bfdf228fe6c99fa3c080b",
    "OLD_REPLAY.json": "7f9db06add295f79741ebb07fffd864195960b5367c34d0e57f5ea98317aec07",
}
TIMINGS = {"elapsed_ns", "execute_ns", "plan_ns"}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_files(root, pins):
    for name, expected in pins.items():
        if sha(root / name) != expected:
            raise ValueError(f"historical file hash mismatch: {name}")


def open_frozen_runner(source):
    cmp_source = source.with_name("composition-01")
    git = ["git", "-C", str(source)]
    if subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip() != EL01_COMMIT:
        raise ValueError("historical EL01 checkout differs from the frozen commit")
    status = subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=all",
                                      "--", str(source), str(cmp_source)], text=True)
    if status.strip():
        raise ValueError("frozen EL01/CMP01 source has local edits")
    # Do not create bytecode inside the old checkout while importing its native entry points.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    spec = importlib.util.spec_from_file_location("_nlpk_el01_replay", source / "run_el01.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stable(row):
    """Compare recorded evidence and responses while excluding only duration measurements."""
    response = row["response"]
    if "metrics" in response:
        response = {**response, "metrics": {
            key: value for key, value in response["metrics"].items() if key not in TIMINGS
        }}
    return {**row, "response": response}


def evidence_signature(response):
    executed = tuple(event.get("ability") for event in response.get("trace", ())
                     if event.get("event") == "node_executed")
    return response["status"], response.get("value"), executed


def read_rows(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def learned_probe(store_path, native_root):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from student.query import QueryEngine
    from student.state import StudentStore

    release = StudentStore(store_path, native_root).load()
    sense = next((release.rows[key] for key in sorted(release.active)
                  if release.rows[key]["kind"] == "SENSE" and release.rows[key].get("surface_forms")), None)
    if sense is None:
        raise ValueError("learned snapshot contains no active lexical sense")
    engine = QueryEngine.from_release(release)
    response = engine.answer({
        "case_id": "post-learning-legacy-compatibility",
        "query": {
            "type": "LIST_SENSES",
            "surface_form": sense["surface_forms"][0],
            "source_id": sense["source_identity"]["source_id"],
        },
    })
    if (response["status"] not in {"ACCEPTED", "AMBIGUOUS"} or not engine.last_trace
            or sense["knowledge_id"] not in response["result"]["candidate_senses"]
            or not response["evidence_ids"]):
        raise ValueError("learned sense did not execute the native evidence read")
    return {"status": "PASS", "learned_release": release.identity, "query_type": "LIST_SENSES",
            "answer_status": response["status"], "native_trace_events": len(engine.last_trace),
            "evidence_references": len(response["evidence_ids"])}


def replay(el01_source, cmp_data, stored, learned_store=None, native_root=None):
    verify_files(cmp_data, BASELINE_FILES)
    verify_files(stored, STORED_FILES)
    old = open_frozen_runner(el01_source)
    network = old.block_network()
    probe = None
    if learned_store is not None:
        try:
            probe = learned_probe(learned_store, native_root)
        except (StopIteration, KeyError, OSError, ValueError) as exc:
            probe = {"status": "BLOCKED", "type": type(exc).__name__, "reason": str(exc)}

    with TemporaryDirectory(prefix="nlpk-legacy-replay-") as temp:
        cases, _, receipt = old.replay_baseline(cmp_data, Path(temp), all_rows=True)
        responses = read_rows(Path(temp) / "OLD_REPLAY.jsonl")
    stored_responses = read_rows(stored / "OLD_REPLAY.jsonl")
    stored_receipt = json.loads((stored / "OLD_REPLAY.json").read_bytes())
    count = len(cases)
    if count != 274 or len(responses) != count or len(stored_responses) != count:
        raise ValueError("frozen historical set did not yield its expected 274 cases")
    reference_fields = ("snapshot", "providers", "n", "passed_original_gold", "known_original_mismatches")
    if any(receipt[field] != stored_receipt[field] for field in reference_fields):
        raise ValueError("historical snapshot or frozen gold outcomes changed")
    if receipt["passed_original_gold"] != 267 or len(receipt["known_original_mismatches"]) != 7:
        raise ValueError("the historical 267/274 gold outcome was changed")

    exact_pairs = sum(stable(actual) == stable(expected)
                      for actual, expected in zip(responses, stored_responses, strict=True))
    entry_pairs = 0
    model_calls = sum(row["response"]["runtime_model_calls"] for row in responses)
    world_writes = sum(row["response"]["state_delta"]["world_writes"] for row in responses)
    legacy = old.make_snapshot(())
    for case, row in zip(cases, responses, strict=True):
        request = {**case["request"], "id": case["id"]}
        compat = old.solve_case(legacy, request)
        model_calls += compat["runtime_model_calls"]
        world_writes += compat["state_delta"]["world_writes"]
        entry_pairs += evidence_signature(row["response"]) == evidence_signature(compat)

    passed = exact_pairs == entry_pairs == 274 and not (network or model_calls or world_writes)
    return {
        "status": "PASS" if passed else "FAIL",
        "check": "frozen CMP01 replay then same historical requests through the existing EL01 endpoint",
        "el01_commit": EL01_COMMIT, "snapshot": receipt["snapshot"], "providers": receipt["providers"],
        "case_count": count, "stored_response_pairs_equal_excluding_timing": exact_pairs,
        "paired_legacy_entry_status_value_and_calls_equal": entry_pairs,
        "pass_on_unchanged_original_gold": receipt["passed_original_gold"],
        "original_mismatches_retained": len(receipt["known_original_mismatches"]),
        "new_result_relabeling": 0, "model_calls": model_calls,
        "world_writes": world_writes, "python_network_or_process_audit_events": len(network),
        "learned_native_probe_before_legacy_replay": probe or {"status": "NOT_REQUESTED"},
        "baseline_fixture_sha256": BASELINE_FILES, "stored_receipt_sha256": STORED_FILES,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--el01-source", required=True, type=Path)
    parser.add_argument("--cmp-data", required=True, type=Path)
    parser.add_argument("--stored", required=True, type=Path)
    parser.add_argument("--learned-store", type=Path)
    parser.add_argument("--native-root", type=Path)
    parser.add_argument("--aggregate", required=True, type=Path)
    options = parser.parse_args()
    if (options.learned_store is None) != (options.native_root is None):
        parser.error("--learned-store and --native-root must be supplied together")
    result = replay(options.el01_source.resolve(), options.cmp_data.resolve(), options.stored.resolve(),
                    options.learned_store, options.native_root)
    with options.aggregate.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in result.items() if not key.endswith("sha256")},
                     ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
