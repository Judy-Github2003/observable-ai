"""Codex, 2026-12-02. Reconcile blinded scores, replay identity and patch rollback evidence."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from common import checksum, read, save
from grade_native import predicted


ARMS = {"R07": "E3", "R22": "T1", "R39": "T2", "R64": "B", "R81": "B-off"}


def function_compare(d1, d2):
    left = {row["id"]: row for row in predicted(d1)}
    right = {row["id"]: row for row in predicted(d2)}
    if left.keys() != right.keys():
        raise ValueError("Paired replay membership differs")
    flags = Counter()
    for case, row in left.items():
        peer = right[case]
        for key in ("turns", "memory", "training"):
            flags[key] += row.get(key) != peer.get(key)
        flags["all_fields"] += row != peer
    return {"cases": len(left), "changed": flags}


def aggregate(private, operations, evidence):
    copies = {
        "native-grade-final/NATIVE_METRICS.json": "NATIVE_METRICS.json",
        "native-grade-v1/NATIVE_METRICS.json": "NATIVE_V1_METRICS.json",
        "official-test-grade/NATIVE_METRICS.json": "OFFICIAL_TEST_METRICS.json",
        "extra-panels/EXTRA_CUSTODY.json": "EXTRA_PANEL_CUSTODY.json",
        "panels/PANEL_CUSTODY.json": "PANEL_CUSTODY.json",
    }
    for source, name in copies.items():
        save(evidence / name, read(private / source))
    freeze = read(operations / "PATCH_CANDIDATE_FREEZE.json")
    for patch, digest in freeze["code_sha256"].items():
        if checksum(evidence.parent / patch) != digest:
            raise ValueError("Candidate changed after freeze")
    save(evidence / "PATCH_FREEZE.json", freeze)
    grade = read(private / "sealed-grade/SEALED_METRICS.json")
    pass_keys = {"root_retained", "root_accepted", "correct_joint_domain", "correct_control"}
    grade["arms"] = {ARMS[key]: value for key,value in grade["arms"].items()}
    grade["comparisons"] = {ARMS[key]: {scope: {metric: data for metric,data in v.items() if metric in pass_keys}
                                      for scope,v in value.items()} for key,value in grade["comparisons"].items()}
    grade["blind_arm_mapping"] = ARMS
    grade["scorer_freeze"] = read(operations / "SEALED_SCORER_FREEZE.json")
    save(evidence / "INDEPENDENT_METRICS.json", grade)
    regressions = {}
    for profile, in_file in (("history650","HISTORY650_FINAL.json"),("history770","HISTORY770_FINAL.json"),
                             ("dialogue309","DIALOGUE309_FINAL.json")):
        original = read(private / in_file)
        regressions[profile] = {"cases": original["cases"], "mode": original["mode"],
                               "reference_sha256": original["reference_sha256"],
                               "score_frozen_sha256": original["score_frozen_sha256"],
                               "arms": {name: value["totals"] for name,value in original["arms"].items()},
                               "paired": original["pairs_against_first"],
                               "full_private_grade_sha256": checksum(private / in_file)}
    regressions["rollback"] = {
        "native_full": function_compare(private / "native-e3", private / "native-off"),
        "heldout": function_compare(private / "sealed-R07", private / "sealed-R81"),
    }
    regressions["B_on_functional_changes"] = {
        "native": function_compare(private / "native-e3", private / "native-b-final"),
        "official-test": function_compare(private / "official-test-e3", private / "official-test-b"),
        "history650": function_compare(private / "history-e3", private / "history-b"),
        "history770": function_compare(private / "legacy770-e3", private / "legacy770-b"),
        "dialogue309": function_compare(private / "dialogue309-e3", private / "dialogue309-b"),
        "heldout": function_compare(private / "sealed-R07", private / "sealed-R64"),
    }
    save(evidence / "HISTORY_REGRESSION.json", regressions)
    summary = defaultdict_counter()
    for p in sorted(private.glob("*/REPLAY_RECEIPT.json")):
        receipt = read(p)
        summary["runs"] += 1
        summary["requests"] += receipt["cases"]
        summary["wall_seconds_summed"] += receipt["wall_seconds"]
        for shard in receipt["predictions"]:
            summary["shards"] += 1
            summary["socket_attempts"] += sum(shard["socket_attempts"].values())
    save(evidence / "RUN_COUNTS.json", summary)
    print(regressions["rollback"], regressions["B_on_functional_changes"], summary)


def defaultdict_counter():
    return Counter({"runs":0,"requests":0,"wall_seconds_summed":0.,"shards":0,"socket_attempts":0})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for flag in ("private", "operations", "evidence"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    aggregate(args.private, args.operations, args.evidence)
