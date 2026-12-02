"""Codex, 2026-12-02. Report observation frontiers and reference limits."""
from collections import Counter
from hashlib import file_digest
import gzip
import json
from pathlib import Path


OBSERVATION = "OBSERVED"
UNKNOWN = "UNLOCALIZED"


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def rows(path):
    fn = gzip.open if path.suffix == ".gz" else open
    with fn(path, "rt", encoding="utf-8-sig") as stream:
        yield from map(json.loads, stream)


def locate(shards, *, receipt=False, key="id", project=lambda value:value):
    """Build an ID index with exact file, line and digest, rejecting duplicates."""
    result = {}
    for path in sorted(shards):
        signature = sha(path)
        if receipt:
            path2 = path.with_name(path.name + ".receipt.json")
            meta = json.loads(path2.read_bytes())
            if signature != meta["prediction_sha256"]:
                raise ValueError(f"Source replay receipt mismatch: {path}")
        for line, row in enumerate(rows(path), 1):
            ident = row[key]
            if ident in result:
                raise ValueError(f"Duplicate search record in {path.name}:{line}")
            result[ident] = (project(row),{"path":str(path),"sha256":signature,"line":line})
    return result


def compare_functional(old, new):
    if not old or not new:
        return ["MISSING_ARM"]
    if len(old["turns"]) != len(new["turns"]):
        return ["TURN_COUNT"]
    difference = set()
    for previous, current in zip(old["turns"],new["turns"]):
        for key in ("status","graph","top1","answer","state","decision",
                    "retained","generated","budget","support","scores"):
            if key in previous and key in current and previous[key]!=current[key]:
                difference.add(key)
    if old["memory"]!=new["memory"]:
        difference.add("session_memory")
    return sorted(difference)


def first_boundary(score, turn):
    """Name the nearest demonstrated gap, independently of causal attribution."""
    score=Counter(score)
    if score["wrong_accepted"]:
        return "WRONG_ACCEPTANCE"
    if score["correct_accepted"]:
        return "STRICT_TARGET_ACCEPTED"
    if score["correct_top1"]:
        return "FIRST_CORRECT_NOT_ACCEPTED"
    if score["correct_retained"]:
        return "RETAINED_CORRECT_NOT_FIRST"
    if score["correct_generated"]:
        return "GENERATED_CORRECT_NOT_RETAINED"
    if score["graph_N"]:
        if score["generated_unknown"] or turn.get("generated") is None:
            return "EARLY_CANDIDATE_CAPTURE_UNAVAILABLE"
        return ("CORRECT_ROOT_NOT_OBSERVED_OTHER_ROOTS_PRESENT" if turn["generated"]
                else "COMPLETE_ROOT_NOT_OBSERVED")
    if score["structure_only_N"]:
        return "STRICT_GRAPH_REFERENCE_NOT_COMPARABLE"
    if score["question_positive_N"]:
        if score["correct_positive"]:
            return "GROUNDED_ANSWER_MATCH"
        if score["wrong_positive"]:
            return "WRONG_POSITIVE_ANSWER"
        return ("RETRIEVED_PUBLIC_SUPPORT_ANSWER_UNCONFIRMED"
                if score["question_retrieval_observed"] else "NO_QUERY_HYPOTHESIS_OBSERVED")
    if score["question_negative_N"]:
        return "CONTROL_PASSED" if score["question_negative_pass"] else "CONTROL_FAILED"
    for path in ("roles/OK","events/OK","root/OK"):
        if score[path]:
            return "LOCAL_OR_ROOT_SUPERVISION_OBSERVED"
    if any(score[key] for key in score if key.endswith("/NO_GOLD_IN_DOMAIN")):
        return "TARGET_ABSENT_IN_DECLARED_SUPERVISION_DOMAIN"
    return "NO_PRECISE_REFERENCE_BOUNDARY"
