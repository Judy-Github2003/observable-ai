# Codex (/root/meta_x09), 2026-12-04. Exercise the ordinary X09 boundary using public development fixtures.
from __future__ import annotations

import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from time import perf_counter


CANDIDATE = Path(__file__).resolve().parents[1]
REPO = CANDIDATE.parents[1]
PROJECT = CANDIDATE / "worktree" / "oa-fusion"
JAR = PROJECT / "runtime" / "build" / "libs" / "oa-fusion-runtime.jar"
JAVA = REPO / "build" / "oa-fusion-01-prestart" / "toolchains" / "jdk28" / "jdk-28" / "bin" / "java.exe"
OUT = CANDIDATE / "dev" / "x09" / datetime.now(timezone.utc).strftime("dev-%Y%m%d-%H%M%S-%f")
STATE = OUT / "policy.sqlite"
TEACHER_IDS = OUT / "training-ids.txt"
ACTIONS = ("BASE_ONLY", "ADD_BINARY", "ADD_PARITY3", "ADD_MUX")
MODES = ("FIXED", "RANDOM", "GLOBAL", "CONTEXT")
ARMS = {action: budget for action, budget in zip(ACTIONS, (8, 44, 16, 32))}


def bit(number, index):
    return bool(number & (1 << index))


def literal(index, invert=False):
    return lambda number: bit(number, index) != invert


def binary(left, right, operation):
    operations = {
        "AND": lambda a, b: a and b,
        "OR": lambda a, b: a or b,
        "XOR": lambda a, b: a != b,
        "NOR": lambda a, b: not (a or b),
    }
    return lambda number: operations[operation](bit(number, left), bit(number, right))


def parity(first, second, third, invert=False):
    return lambda number: (bit(number, first) ^ bit(number, second) ^ bit(number, third)) != invert


def mux(selector, left, right):
    return lambda number: bit(number, left) if bit(number, selector) else bit(number, right)


# Separate visible developer corpora. Only the public observations enter student problem files.
TRAIN = (
    ("lit0", 5, literal(0)),
    ("nor12", 11, binary(1, 2, "NOR")),
    ("par013", 6, parity(0, 1, 3)),
    ("mux013", 8, mux(0, 1, 3)),
)
PROBE = (
    ("inverted", 2, literal(3, True)),
    ("binary", 8, binary(0, 2, "OR")),
    ("parity", 13, parity(1, 2, 3, True)),
    ("mux", 1, mux(2, 0, 3)),
)


def digest(path):
    with path.open("rb") as handle:
        from hashlib import file_digest
        return file_digest(handle, "sha256").hexdigest()


def word(value):
    return str(bool(value)).lower()


def request(probe, truth):
    observations = ",".join(f"{value}:{word(truth(value))}" for value in range(16) if value != probe)
    return f"synthesize bit({probe}) from {observations}"


def table(truth):
    return tuple(truth(value) for value in range(16))


def tsv(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        output = csv.writer(handle, delimiter="\t", lineterminator="\n")
        output.writerow(columns)
        output.writerows(rows)


def read_tsv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def run(arguments):
    start = perf_counter()
    completed = subprocess.run(
        [str(JAVA), "-Dfile.encoding=UTF-8", "-jar", str(JAR), *map(str, arguments)],
        cwd=PROJECT, capture_output=True, text=True, encoding="utf-8", timeout=45,
    )
    elapsed = round(perf_counter() - start, 4)
    message = completed.stderr.replace(str(REPO), "<OA_REPO>")
    if completed.returncode:
        raise RuntimeError(f"dev X09 subprocess exited {completed.returncode}: {message[:1000]}")
    resources = {}
    for line in message.splitlines():
        if line.startswith("OA_RESOURCES "):
            resources = dict(part.split("=", 1) for part in line.split()[1:])
    return completed.stdout.strip(), elapsed, resources


def batch(name, rows, mode, *, state=STATE, action="ADD_BINARY", training=False):
    student = OUT / f"{name}.student.tsv"
    predictions = OUT / f"{name}.pred.tsv"
    trace = OUT / f"{name}.trace.tsv"
    tsv(student, ("id", "domain", "args"), [(trial, "LOGIC", text) for trial, text in rows])
    flags = ["batch", "--input", student, "--output", predictions, "--trace", trace,
             "--policy-state", state, "--policy-mode", mode, "--policy-fixed", action, "--policy-seed", "461"]
    if training:
        flags.extend(("--policy-training-ids", TEACHER_IDS))
    _, elapsed, resources = run(flags)
    outcomes = read_tsv(predictions)
    traces = read_tsv(trace)
    if [row["id"] for row in outcomes] != [trial for trial, _ in rows]:
        raise ValueError(f"dev X09 student receipt ID mismatch in {name}")
    return outcomes, traces, {"jvm_wall_seconds": elapsed, **resources}


def picked(trace):
    decisions = {}
    costs = {}
    for event in trace:
        detail = dict(re.findall(r"(?:^|[|])([^|=]+)=([^|]*)", event["reason"]))
        rid = event["run_id"]
        if event["mechanism"] == "DMRV-SELECT" and event["event"] == "PRODUCED" and "action" in detail:
            decisions[rid] = detail
        if event["mechanism"] == "DMRV-SEARCH" and event["event"] == "CONSUMED":
            costs[rid] = int(detail["candidates"])
    return {rid: {**data, "actual_candidates": costs[rid]} for rid, data in decisions.items()}


def status(state=STATE):
    return version_command("status", state)


def version_command(operation, state, *args):
    line, _, _ = run(["meta-policy", operation, state, *args])
    version, enabled, active, spent = line.split("\t")
    return dict(version=int(version), enabled=enabled == "true", active_feedback=int(active), spent_feedback=int(spent))


def measures(name, mode, outcomes, traces, answers, resources):
    selection = picked(traces)
    if len(selection) != len(answers):
        raise ValueError(f"dev X09 decision count mismatch in {name}")
    details = []
    for row in outcomes:
        rid = row["id"]
        action_data = selection[rid]
        expected = answers[rid]
        if int(action_data["search_budget"]) != 44 or action_data["mode"] != mode:
            raise ValueError("dev X09 common action budget or requested arm differs")
        if action_data["actual_candidates"] != ARMS[action_data["action"]]:
            raise ValueError("dev X09 actual action costs diverged from the DMRV grammar")
        details.append({
            "id": rid, "expected": expected, "status": row["status"], "value": row["value"], "reason": row["reason"],
            "correct": row["status"] == "OK" and row["value"] == expected,
            **action_data,
        })
    return {"arm": name, "mode": mode, "correct": sum(i["correct"] for i in details), "total": len(details),
            "search_candidates": sum(i["actual_candidates"] for i in details), "resources": resources, "cases": details}


def main():
    if not (JAVA.is_file() and JAR.is_file()):
        raise FileNotFoundError("dev X09 requires the independent candidate JAR and installed JDK 28")
    if {table(t) for _, _, t in TRAIN}.intersection({table(t) for _, _, t in PROBE}):
        raise ValueError("dev training and probe truth tables overlap")
    OUT.mkdir(parents=True)
    print(f"OA_META_DEV_X09_OUTPUT {OUT.relative_to(CANDIDATE).as_posix()}", flush=True)
    packs = {
        action: [(f"dev-train-{action.lower()}-{tag}", request(probe, truth), word(truth(probe)))
                 for tag, probe, truth in TRAIN]
        for action in ACTIONS
    }
    teacher_ids = [rid for pack in packs.values() for rid, _, _ in pack]
    TEACHER_IDS.write_text("\n".join(teacher_ids) + "\n", encoding="utf-8")
    phase = []
    future, _, _ = batch("guard_future_feedback", [("future", f"strategy feedback {teacher_ids[0]} 0.2")],
                         "FIXED", training=True)
    if future[0]["status"] != "REJECTED" or future[0]["reason"] != "X09_FEEDBACK_NO_PRIOR_REQUEST" or STATE.exists():
        raise ValueError("unexecuted trial accepted feedback or created policy state")
    feedback_rows = []
    for action, pack in packs.items():
        examples = [(trial, text) for trial, text, _ in pack]
        answers = {trial: truth for trial, _, truth in pack}
        name = "train_" + action.lower()
        outcomes, trace, cost = batch(name, examples, "FIXED", action=action, training=True)
        report = measures(name, "FIXED", outcomes, trace, answers, cost)
        phase.append(report)
        for row in report["cases"]:
            # Reward is computed by this external developer judge strictly after the training reply.
            reward = (0.75 if row["correct"] else -0.75) - row["actual_candidates"] / 200
            feedback_rows.append((f"feedback-{row['id']}", f"strategy feedback {row['id']} {reward:.6f}"))

    receipts, _, fee = batch("teacher_feedback", feedback_rows, "FIXED", training=True)
    if any(row["status"] != "OK" or row["reason"] != "COMMITTED" for row in receipts):
        raise ValueError("X09 past public teaching feedback did not commit")
    before_status = status()
    before_hash = digest(STATE)
    same = feedback_rows[0][1]
    duplicate, _, _ = batch("feedback_duplicate", [("same", same)], "FIXED", training=True)
    if duplicate[0]["reason"] != "IDENTICAL_DUPLICATE" or digest(STATE) != before_hash or status() != before_status:
        raise ValueError("X09 duplicate spent another feedback unit")

    dev = [(f"dev-probe-{name}", request(probe, truth), word(truth(probe))) for name, probe, truth in PROBE]
    cases = [(rid, text) for rid, text, _ in dev]
    answers = {rid: expected for rid, _, expected in dev}
    modes = {}
    for mode in MODES:
        name = "probe_" + mode.lower()
        pred, trace, cost = batch(name, cases, mode)
        modes[mode] = measures(name, mode, pred, trace, answers, cost)
    comparison = {}
    for action in ACTIONS:
        name = "probe_counterfactual_" + action.lower()
        pred, trace, cost = batch(name, cases, "FIXED", action=action)
        comparison[action] = measures(name, "FIXED", pred, trace, answers, cost)
    comparison_correct = {
        rid: [action for action, result in comparison.items()
              if next(row for row in result["cases"] if row["id"] == rid)["correct"]]
        for rid in answers
    }
    failures = []
    for mode, run_result in modes.items():
        for selected in run_result["cases"]:
            passing = comparison_correct[selected["id"]]
            if not selected["correct"] and passing:
                failures.append({
                    "source": "actual_ordinary_development_request", "mode": mode, "bad_action": selected["action"],
                    "working_actions_in_equal_budget_ordinary_replay": passing,
                    "student_reason": selected["reason"], "student_status": selected["status"],
                    "run_id": selected["id"], "expected": selected["expected"],
                    "public_task_sha256": selected["public_task_sha256"], "policy_version": selected["policy_version"],
                    "ordinary_trace": run_result["arm"] + ".trace.tsv",
                })
    if not failures:
        raise ValueError("No actual X09 failure with a successful legal comparison was observed")

    refused, _, _ = batch("feedback_probe_refused", [("leak-control", "strategy feedback dev-probe-parity 0.9")], "CONTEXT")
    if refused[0]["status"] != "REJECTED" or refused[0]["reason"] != "X09_FEEDBACK_NOT_AUTHORIZED":
        raise ValueError("evaluation feedback was not kept read-only")
    if digest(STATE) != before_hash or status() != before_status:
        raise ValueError("a holdout/control request mutated the prior-feedback state")

    # Preserve the frozen comparison copy and exercise administrative transitions on a distinct dev database.
    life_state = OUT / "lifecycle.sqlite"
    shutil.copyfile(STATE, life_state)
    revoked = version_command("revoke", life_state, before_status["version"])
    revoked_rows, revoked_trace, revoked_cost = batch("revoked", cases, "CONTEXT", state=life_state)
    revoked_result = measures("revoked", "CONTEXT", revoked_rows, revoked_trace, answers, revoked_cost)
    if revoked["enabled"] or any(i["reason"] != "REVOKED_FIXED" or i["action"] != "ADD_BINARY"
                                  for i in picked(revoked_trace).values()):
        raise ValueError("revoked X09 learned policy did not fall back")
    restored = version_command("restore", life_state, revoked["version"])
    res_rows, res_trace, res_cost = batch("restored", cases, "CONTEXT", state=life_state)
    restored_result = measures("restored", "CONTEXT", res_rows, res_trace, answers, res_cost)
    def output_tuple(report):
        return [(row["id"], row["action"], row["status"], row["value"], row["reason"])
                for row in report["cases"]]
    if not restored["enabled"] or output_tuple(restored_result) != output_tuple(modes["CONTEXT"]):
        raise ValueError("restored X09 snapshot did not reproduce ordinary choices and outputs")
    retracted = version_command("retract", life_state, restored["version"], teacher_ids[0])
    if retracted["active_feedback"] != restored["active_feedback"] - 1 or retracted["spent_feedback"] != restored["spent_feedback"]:
        raise ValueError("X09 retraction did not preserve the historical spend tombstone")
    absent, _, _ = batch("feedback_retracted_refused", [("retracted", same)], "FIXED", state=life_state, training=True)
    if absent[0]["reason"] != "X09_FEEDBACK_CONFLICT":
        raise ValueError("X09 feedback tombstone accepted repeated feedback")

    result = {
        "classification": "DEVELOPMENT_ONLY",
        "candidate_jar_sha256": digest(JAR),
        "shared_action_set_and_candidate_budget": ARMS, "bound": 44,
        "train": phase, "feedback_total": len(receipts), "feedback_resource_cost": fee,
        "arm_results": modes, "fixed_action_controls": comparison,
        "policy_state_sha256_development_evaluation": before_hash, "evaluation_read_only": True,
        "feedback_guards": [future[0]["reason"], duplicate[0]["reason"], refused[0]["reason"], absent[0]["reason"]],
        "lifecycle": [before_status, revoked, restored, retracted], "actual_failures": failures,
    }
    (OUT / "X09_DEVELOPMENT_RECEIPT.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "X09_ACTUAL_FAILURES.json").write_text(json.dumps(failures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT.parent / "LATEST.txt").write_text(OUT.relative_to(OUT.parent).as_posix() + "\n", encoding="utf-8")
    print("OA_META_DEV_X09_PASS " + json.dumps({
        "fixture_type": "DEVELOPMENT_ONLY", "feedback": len(receipts),
        "modes": {k: [v["correct"], v["total"], v["search_candidates"]] for k, v in modes.items()},
        "actual_failures": len(failures), "output": OUT.relative_to(CANDIDATE).as_posix()
    }, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
