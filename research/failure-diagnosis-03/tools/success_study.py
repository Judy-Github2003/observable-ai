"""Codex, 2026-12-02. Replay 30 natural successes and 30 failures under operation masks."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import ExitStack
from gzip import open as gz
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch
import json
import sys
from time import perf_counter

from run_opportunities import inherited, parser, digest


def module(path, alias):
    spec = spec_from_file_location(alias, path)
    loaded = module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def records(path):
    opener = gz if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        return list(map(json.loads, stream))


def successful(label, assessment):
    if not label["positive"]:
        return bool(assessment.get("control_pass"))
    metric = "correct_local" if label["level"] < 3 else "correct_answer" if label["level"] == 7 else "correct_accepted"
    return bool(assessment.get(metric))


def prepare(args):
    panel = args.build_root / "failure-diagnosis-02/private/census/capability-v1"
    inputs = {item["id"]: item for item in records(panel / "inputs.jsonl")}
    refs = {item["id"]: item for item in records(panel / "references.jsonl")}
    groups = defaultdict(list)
    for graph in records(panel / "grades.jsonl.gz"):
        run = graph["context"]["run_id"]
        if not run.startswith("FDA02-GRADE-E3-"):
            continue
        key = run.removeprefix("FDA02-GRADE-E3-")
        ref = refs[key]
        assessment = next(n["value"] for n in graph["nodes"] if n["kind"] == "assessment")
        passed = successful(ref, assessment)
        if ref["positive"] or (ref["level"] == 6 and passed):
            groups[(passed, ref["level"])].append(key)
    items = []
    for passed in (True, False):
        for level in range(8):
            quota = 2 if level == 6 else 4
            group = groups[passed, level]
            if len(group) < quota:
                raise ValueError("insufficient fixed reference/control stratum")
            items.extend(sorted(group, key=lambda key: digest(["FDA03 mechanism sample", key]))[:quota])
    if len(set(items)) != 60:
        raise ValueError("expected exact stratified 60-case membership")
    args.out.mkdir(parents=True, exist_ok=False)
    with (args.out / "PROMPTS.private.jsonl").open("x", encoding="utf8") as prompt, (
        args.out / "REFERENCES.private.jsonl"
    ).open("x", encoding="utf8") as judge, (args.out / "OPERATION_PLAN.private.jsonl").open("x", encoding="utf8") as plan:
        for identity in items:
            label = refs[identity]
            print(json.dumps(inputs[identity], ensure_ascii=False), file=prompt)
            print(json.dumps(label, ensure_ascii=False), file=judge)
            operation = "nominal" if label["level"] < 3 else "finish" if label["level"] < 6 else (
                "paired" if label["level"] == 6 else "_update")
            print(json.dumps({"id": identity, "operation": operation}), file=plan)
    print("60 natural cohorts selected from archived outcomes. Prompt and grading files are separate.")


def masked(counts, operation, original, suppressed, wrong):
    def wrapper(self, *args, **kwargs):
        counts["called"] += 1
        if not suppressed:
            return original(self, *args, **kwargs)
        counts["masked"] += 1
        if operation == "_update":
            # Read the original context and run the actual updater with an empty
            # admitted premise set. All session/realization code stays live.
            rows, state, surface = args
            controls = tuple(row for row in rows if row["graph"].get("predicate") == "buy") if wrong else ()
            return original(self, controls, state, surface)
        if wrong:
            # Let a different, explicitly declared semantic path operate.
            if operation == "nominal":
                return tuple(row for row in original(self, *args, **kwargs)
                             if row.graph.get("type") in {"time", "quantity"})
            if operation == "finish" and args and args[0].key == "compare":
                return original(self, *args, **kwargs)
            if operation == "paired":
                return (row for row in original(self, *args, **kwargs) if row.graph.get("operator") == "or")
        return None if operation == "finish" else iter(()) if operation == "paired" else ()
    return wrapper


def predictor(args):
    old = inherited(args.fda02)
    use = module(args.fda02 / "tools/capability_run.py", "fda02_capability_probe")
    frozen, assets, manifest = old.pins(args)
    sys.path.insert(0, str(args.sl02_app / "tools"))
    from sl02.runtime import open_engine, deny_network
    attempts = deny_network()
    plan = {row["id"]: row["operation"] for row in records(args.out / "OPERATION_PLAN.private.jsonl")}
    params = old.read_json(args.weights)
    options = {key: getattr(args, key) for key in ("source", "overlay", "context_overlay", "source_overlay")}
    started = perf_counter()
    file = args.out / "ARMS.private.jsonl.gz"
    with open_engine(frozen, arm="ABCD", **options, event_weights=params.get("event_weights"),
                     root_weights=params.get("root_weights"), role_weights=params.get("role_weights")) as engine, gz(
        file, "xt", encoding="utf8"
    ) as writer:
        for identity, turns in old.cases(args.out / "PROMPTS.private.jsonl", 0, 1, 0):
            operation = plan[identity]
            arms = {}
            cls_list = (engine.fda_session_type,) if operation == "_update" else (
                engine.fda_work_type, engine.analysis_type) if operation == "nominal" else (engine.fda_work_type,)
            for arm in ("baseline", "remove", "sham", "restore", "wrong_restore"):
                counts = Counter()
                with ExitStack() as stack:
                    if arm in {"remove", "sham", "wrong_restore"}:
                        # Capture both original bound methods before updating the subclass.
                        originals = [(cls, getattr(cls, operation)) for cls in cls_list]
                        for cls, original in originals:
                            stack.enter_context(patch.object(cls, operation, masked(
                                counts, operation, original, arm != "sham", arm == "wrong_restore")))
                    raw = use.observe_case(engine, identity, turns, "full")
                arms[arm] = {"result": raw, "calls": dict(counts),
                             "no_verified_world_write_or_action": not any(
                        (turn["state"] or {}).get("verified_world_write") or (turn["state"] or {}).get("external_action")
                        for turn in raw["turns"])}
            old.write_line(writer, {"id": identity, "arms": arms, "operation": operation})
    receipt = {"runtime": manifest["candidate_commit"], "assets": assets,
               "seconds": perf_counter() - started, "socket_attempts": dict(attempts),
               "prompt_sha256": old.checksum(args.out / "PROMPTS.private.jsonl"), "predictions_sha256": old.checksum(file),
               "supplied_reference_to_predictor": False}
    (args.out / "PREDICT_RECEIPT.json").write_bytes((json.dumps(receipt, indent=2) + "\n").encode())
    print("Five operation-arm executions per scenario")


def grader(args):
    old = inherited(args.fda02)
    grade = module(args.fda02 / "tools/capability_grade.py", "fda02_capability_grader")
    panel = args.build_root / "failure-diagnosis-02/private/census/capability-v1"
    expected = {
        row["id"]: row for f in sorted(panel.glob("E3-?.jsonl.gz"))
        for row in records(f)
    }
    inputs = {row["id"]: row["turns"] for row in records(args.out / "PROMPTS.private.jsonl")}
    refs = {row["id"]: row for row in records(args.out / "REFERENCES.private.jsonl")}
    totals = Counter()
    by_level = defaultdict(Counter)
    data = args.out / "ARMS.private.jsonl.gz"
    receipt = json.loads((args.out / "PREDICT_RECEIPT.json").read_bytes())
    if receipt["predictions_sha256"] != old.checksum(data):
        raise ValueError("prediction SHA mismatch")
    def view(row):
        return [row["turns"], row.get("memory"), row.get("isolated_nominal")]

    with gz(args.out / "ASSESSMENT.private.jsonl.gz", "xt", encoding="utf8") as stream:
        for result in records(data):
            exact = result["id"]
            arms = result["arms"]
            label = refs.pop(exact)
            orig = arms["baseline"]["result"]
            agreed = view(orig) == view(expected[exact])
            outputs = {key: successful(label, grade.score(label, arm["result"], inputs[exact]))
                       for key, arm in arms.items()}
            orig_pos = outputs["baseline"]
            observed = "UNATTRIBUTED_SUCCESS" if orig_pos else "INCORRECT"
            comparisons = {key: view(arm["result"]) == view(orig) for key, arm in arms.items()}
            if not agreed or not comparisons["restore"] or not comparisons["sham"]:
                observed = "TRACE_OR_BASELINE_MISMATCH"
            elif (orig_pos and label["positive"] and not outputs["remove"] and not outputs["wrong_restore"]
                  and arms["remove"]["calls"].get("masked") and label["reference_reliability"] != "reference_review_needed"):
                observed = "MECHANISM_SENSITIVE_AT_MASKED_BOUNDARY"
            elif orig_pos and label["reference_reliability"] == "reference_review_needed":
                observed = "REFERENCE_AMBIGUOUS_OR_PENDING"
            status = {"level": label["level"], "annotation_origin": label["origin"], "correctness": outputs,
                      "interpretation": observed, "frozen_exact": agreed, "same_as_baseline": comparisons,
                      "masked_calls": arms["remove"]["calls"].get("masked", 0)}
            old.write_line(stream, {"id": exact, **status})
            by_level[label["level"]][observed] += 1
            totals["original_success"] += orig_pos
            totals["original_failure"] += not orig_pos
            totals["selected_old_outputs_reproduced"] += agreed
            totals["sham_exact"] += comparisons["sham"]
            totals["restore_exact"] += comparisons["restore"]
            totals["wrong_restore_exact_to_removal"] += view(arms["wrong_restore"]["result"]) == view(arms["remove"]["result"])
            totals["actual_mask_witness"] += bool(arms["remove"]["calls"].get("masked"))
            totals[observed] += 1
            totals["forbidden_write_or_action"] += not all(arm["no_verified_world_write_or_action"] for arm in arms.values())
    if refs or (totals["original_success"], totals["original_failure"]) != (30, 30):
        raise ValueError("planned support panel does not match actual natural inputs")
    report = {"counts": dict(totals), "by_level": {str(k): v for k, v in by_level.items()},
              "predictions": receipt, "assessment_sha256": old.checksum(args.out / "ASSESSMENT.private.jsonl.gz"),
              "limits": ["Boundary removal can affect multiple descendants. No individual causal claim is inferred.",
                         "L0–L2 use local measures, L6 natural successes are refusal controls.",
                         "Equivalent paths, chance and harder template leakage are unresolved unless separately tested."]}
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(totals))


if __name__ == "__main__":
    cli = parser()
    # Same pinned runtime options as the replay runner; this protocol sets its
    # input using its preserved, strictly separated preparation artifacts.
    for action in cli._actions:
        if action.dest == "inputs":
            action.required = False
    cli.add_argument("phase", choices=("prepare", "predict", "grade"))
    cli.add_argument("--report", type=Path)
    a = cli.parse_args()
    {"prepare": prepare, "predict": predictor, "grade": grader}[a.phase](a)
