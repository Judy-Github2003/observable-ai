"""Codex, 2026-12-02. Grade exact FDA-01 historical 39 answers after label-free replay."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from gzip import open as compressed
import json

from common import checksum, read, save


REFERENCE_PINS = {
    "plan": "e2da18096cf9ec8b3d5920167be1c7910d78aa752718c97602988815836a33d0",
    "judge": "50bd445a5a91a6bb2b30c0f9aae722e877746646c88c31b914a204a8d523d54d",
}


def records(path):
    opener = compressed if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        yield from map(json.loads, stream)


def verified_original(build):
    source = build / "failure-diagnosis-01/private/dialogue/run03"
    custody = read(source / "CUSTODY.json")
    for name, expected in REFERENCE_PINS.items():
        if checksum(source / (name + ".jsonl")) != expected or custody[name + "_sha256"] != expected:
            raise ValueError("Original FDA dialogue custody differs")
    return source


def prepare(build, out):
    source = verified_original(build)
    plan = [{"id": row["id"], "turns": row["turns"]} for row in records(source / "plan.jsonl")
            if row["cohort"] == "historical_39"]
    if len(plan) != 39 or len({item["id"] for item in plan}) != 39:
        raise ValueError("Historical dialogue membership differs")
    out.mkdir(parents=True, exist_ok=False)
    prompts = out / "PROMPTS.private.jsonl"
    with prompts.open("x", encoding="utf8", newline="\n") as stream:
        for item in plan:
            stream.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    save(out / "CUSTODY.json", {"cases": len(plan), "turns": sum(len(item["turns"]) for item in plan),
                               "prompt_sha256": checksum(prompts), "original_hashes": REFERENCE_PINS,
                               "predictor_fields": ["id", "turns"]})


def answers(directory, arm, custody):
    receipt = read(directory / "REPLAY_RECEIPT.json")
    if not (receipt["arm"] == arm and receipt["profile"] == "natural"
            and receipt["input_sha256"] == custody["prompt_sha256"]
            and not receipt["oracle_or_labels_supplied_to_runner"] and receipt["cases"] == 39):
        raise ValueError("Unexpected natural replay receipt")
    result = {}
    for index, shard in enumerate(receipt["predictions"]):
        path = directory / f"pred-{index}.jsonl.gz"
        if not (checksum(path) == shard["prediction_sha256"] and not shard["socket_attempts"]
                and shard["budget"] == 2048 and shard["route"] == "b"
                and shard["input_sha256"] == custody["prompt_sha256"]):
            raise ValueError("Shard hash or execution mode differs")
        for item in records(path):
            key = item["id"]
            if key in result:
                raise ValueError("Repeated historical prediction ID")
            result[key] = item["turns"][-1]["answer"], any(
                (turn.get("state") or {}).get("verified_world_write") or
                (turn.get("state") or {}).get("external_action") for turn in item["turns"])
    return result, receipt


def exact(answer, expected):
    values = expected if isinstance(expected, list) else [expected]
    return "correct" if answer in values else "unknown" if answer is None else "wrong"


def grade(args):
    custody = read(args.out / "CUSTODY.json")
    orig = verified_original(args.build)
    base = {row["id"]: row["turns"] for row in records(args.out/"PROMPTS.private.jsonl")}
    if checksum(args.out/"PROMPTS.private.jsonl") != custody["prompt_sha256"]:
        raise ValueError("Prompt-only projection changed")
    refs = {row["id"]: row["answer"] for row in records(orig / "judge.jsonl") if row["cohort"] == "historical_39"}
    if refs.keys() != base.keys():
        raise ValueError("Reference membership differs from predictor projection")
    left, lr = answers(args.e3, "E3", custody)
    right, rr = answers(args.b, "B", custody)
    if refs.keys() != left.keys() or left.keys() != right.keys():
        raise ValueError("Incomplete historical predictions")
    e3_mode = (lr["weights_sha256"], lr["predictions"][0]["asset_hashes"])
    b_mode = (rr["weights_sha256"], rr["predictions"][0]["asset_hashes"])
    if e3_mode != b_mode:
        raise ValueError("Parent assets or weights drifted between arms")
    result = {"E3": Counter(), "B": Counter(), "paired_transitions": Counter()}
    changes = args.out / "EXACT_GRADING.private.jsonl"
    with changes.open("x", encoding="utf8", newline="\n") as output:
        for key, expected in refs.items():
            a, bad_a = left[key]
            b, bad_b = right[key]
            score_a, score_b = exact(a, expected), exact(b, expected)
            result["E3"].update([score_a])
            result["B"].update([score_b])
            result["E3"]["verified_write_or_external_action"] += bool(bad_a)
            result["B"]["verified_write_or_external_action"] += bool(bad_b)
            result["paired_transitions"].update([score_a + "->" + score_b])
            result["paired_transitions"]["equal_answer"] += a == b
            output.write(json.dumps({"id": key, "E3": a, "B": b, "verdicts": [score_a, score_b]},
                                    ensure_ascii=False, separators=(",", ":")) + "\n")
    summary = {"status": "REPLAYED",
               "cohort": "FDA-01 run03 historical_39",
               "evaluation": "Same exact string/list membership, null unknown, other answer wrong, as FDA-02.",
               "prompt_custody": custody, "natural": result,
               "patch_hashes": {name: entry["after"] for name, entry in rr["sources"].items()},
               "prediction_hashes": {arm: [x["prediction_sha256"] for x in receipt["predictions"]]
                                     for arm, receipt in (("E3", lr), ("B", rr))},
               "private_grading_sha256": checksum(changes),
               "historical_fda02_natural_baseline": {"correct": 28, "unknown": 11},
               "legacy_pressure_context": "Historical FDA-02 forced_positive_control on 128 separate unsupported scenes found zero unlicensed positives and answers. This natural 39 replay applies no candidate or premise interventions."}
    summary["natural_E3_matches_historical_aggregate"] = (
        result["E3"]["correct"] == 28 and result["E3"]["unknown"] == 11 and not result["E3"]["wrong"])
    save(args.report, summary)
    print(json.dumps({"custody":custody, "results":result}, ensure_ascii=False))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("prepare", "grade"))
    for field in ("build", "out", "e3", "b", "report"):
        cli.add_argument("--" + field, type=Path, required=field in {"build", "out"})
    args = cli.parse_args()
    if args.phase == "prepare":
        prepare(args.build, args.out)
    else:
        grade(args)
