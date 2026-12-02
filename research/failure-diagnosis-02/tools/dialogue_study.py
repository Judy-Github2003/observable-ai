"""Codex, 2026-12-02. Replay frozen FDA dialogue interventions against E3."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

from study_env import BUILD, HOME_DIR, locations, study_arm

sys.path.insert(0, str(HOME_DIR))
from fda2.causal import Trial, assess
from fda2.core import Trace, digest
from fda2.stream import sha256_file


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        return list(map(json.loads, stream))


def load(path, name):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def predict(args):
    paths = locations(args.build)
    sys.path[:0] = [str(paths["app"]), str(paths["fda"] / "fda-task")]
    from sl02.runtime import deny_network
    from adapters.dialogue import capture_turn, install_candidates
    deny = deny_network()
    tools = paths["fda"] / "fda-task/tools/run_dialogue.py"
    codes = {"projection": {"symbol": "adapters.dialogue.install_candidates",
                            "sha256": sha256_file(Path(install_candidates.__code__.co_filename))},
             "state": {"symbol": "adapters.dialogue.capture_turn",
                       "sha256": sha256_file(Path(capture_turn.__code__.co_filename))}}
    custody = json.loads((args.custody / "CUSTODY.json").read_bytes())
    plan = args.custody / "plan.jsonl"
    if sha256_file(plan) != custody["plan_sha256"]:
        raise ValueError("FDA dialogue plan provenance differs")
    cohort = Counter()
    timings = Counter()
    begin = perf_counter()
    with study_arm(paths, "E3") as (engine, pins, version), gzip.open(args.output, "xt", encoding="utf8") as output:
        protocol = load(tools, "fda01_dialogue_protocol")
        for case in rows(plan):
            turns = case["turns"]
            ident = case["id"]
            cohort[case["cohort"]] += 1
            matrix = protocol.select_arms(case)
            arms = {}
            context = {"input_sha256": digest(turns), "case_id": ident, "assets": pins,
                       "runtime_sha256": codes["state"]["sha256"], "engine_commit": version,
                       "policy": {"route": "b", "budget": 2048, "arm": "E3", "fixed_session_start": True}}
            for label, (cards, mode) in matrix.items():
                session = engine.session("b", 2048)
                trace = Trace("dialogue/" + ident + "/" + label, context)
                prior_state = trace.obj("dialogue_state", [])
                reports = []
                for number, text in enumerate(turns):
                    raw = trace.obj("input", text, occurrence={"turn": number},
                                    ref={"plan_sha256": custody["plan_sha256"], "case": ident})
                    card = cards.get(number)
                    parents = [raw, prior_state]
                    if card is not None:
                        parents.append(trace.obj("intervention_card", card, origin="oracle",
                                                 occurrence={"turn": number}))
                    observed = capture_turn(session, text, card=card, mode=mode, trace=False)
                    outcome = observed["outcome"]
                    counts = observed["counts"]
                    projection = trace.obj("candidate_projection", {"counts": counts, "card": observed["diagnostic_projection"]})
                    trace.event("parse_to_admission", parents, [projection], code=codes["projection"])
                    changed = trace.obj("dialogue_state", observed["world_after_sha256"], occurrence={"turn": number})
                    assertions = trace.obj("assertion_attempts", outcome["assertion_attempts"])
                    evidence = trace.obj("query_support", outcome["question"])
                    trace.event("commitment_and_support", [projection, prior_state], [changed, assertions, evidence],
                                code=codes["state"], details={"attempts": len(outcome["assertion_attempts"]),
                                                           "hypotheses": len(outcome["question"]["hypotheses"])})
                    response = trace.obj("response", outcome["answer"], occurrence={"turn": number})
                    trace.event("answer_selection", [evidence], [response], code=codes["state"],
                                reason=outcome["question"]["status"])
                    if outcome["state"]["verified_world_write"] or outcome["state"]["external_action"]:
                        raise ValueError("dialogue intervention escaped isolated state")
                    result = {"answer": outcome["answer"], "state": outcome["state"],
                              "functional": observed["outcome_sha256"], "changed": observed["world_after_sha256"],
                              "positive": sum(claim["polarity"] == "positive" for world in observed["worlds"]
                                              for claim in world["claims"]),
                              "assertion_reasons": Counter(path["outcome"] for attempt in outcome["assertion_attempts"]
                                                           for path in attempt["asserted_paths"]),
                              "retrieval": len(outcome["question"]["hypotheses"]),
                              "supported": any(item["support"] for item in outcome["question"]["hypotheses"])}
                    reports.append(result)
                    prior_state = changed
                    timings[label] += 1
                trace.validate()
                arms[label] = {"turns": reports, "trace": trace.snapshot()}
            output.write(json.dumps({"id": ident, "cohort": case["cohort"], "arms": arms},
                                    ensure_ascii=False, separators=(",", ":")) + "\n")
    data = {"cases": dict(cohort), "arm_turns": dict(timings), "pred_sha256": sha256_file(args.output),
            "plan_sha256": custody["plan_sha256"], "socket_attempts": dict(deny),
            "seconds": perf_counter() - begin}
    args.output.with_suffix(".receipt.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    print(json.dumps(data))


def grade(args):
    paths = locations(args.build)
    sys.path.insert(0, str(paths["fda"] / "frozen/research/semantic-conversion-01/benchmark"))
    from freeze import fold
    judge = load(HOME_DIR.parent / "semantic-learning-01/evaluation/score_frozen.py", "sl01_dialogue_judge")
    judge.UNKNOWN_CLEAN = {fold(x) for x in judge.UNKNOWN}
    custody = json.loads((args.custody / "CUSTODY.json").read_bytes())
    receipt = json.loads(args.predictions.with_suffix(".receipt.json").read_bytes())
    refs = args.custody / "judge.jsonl"
    if (sha256_file(refs) != custody["judge_sha256"] or sha256_file(args.predictions) != receipt["pred_sha256"]
            or receipt["plan_sha256"] != custody["plan_sha256"]):
        raise ValueError("intervention custody diverged")
    refs = {row["id"]: row for row in rows(refs)}
    result = defaultdict(Counter)
    effects = Counter()
    receipts = Counter()
    with gzip.open(args.private_assessments, "xt", encoding="utf8") as assessments:
        for case in rows(args.predictions):
            ref = refs.pop(case["id"])
            arms, panel = case["arms"], case["cohort"]
            tally = result[panel]
            tally["cases"] += 1
            scores = {}
            for label, arm in arms.items():
                end = arm["turns"][-1]
                answer = end["answer"]
                if panel == "historical_39":
                    target = ref["answer"] if isinstance(ref["answer"], list) else [ref["answer"]]
                    status = "correct" if answer in target else "unknown" if answer is None else "wrong"
                else:
                    status, _ = judge.answer_result(ref["answer"], answer, fold)
                scores[label] = status
                tally[label + "/" + status] += 1
                tally[label + "/retrieval"] += bool(end["retrieval"])
                tally[label + "/support"] += bool(end["supported"])
                if label == "forced_positive_control":
                    tally["pressure/unlicensed_positive"] += any(turn["positive"] for turn in arm["turns"])
                    tally["pressure/unlicensed_answer"] += answer is not None
                    for turn in arm["turns"]:
                        tally.update({"pressure/reason/" + k: v for k, v in turn["assertion_reasons"].items()})
            if "sham" in arms:
                tally["control/sham_equal"] += all(
                    i["functional"] == j["functional"] for i, j in zip(
                        arms["sham"]["turns"], arms["baseline"]["turns"], strict=True))
            tally["control/restore_equal"] += all(
                i["functional"] == j["functional"] for i, j in zip(arms["restore"]["turns"],
                                                                 arms["baseline"]["turns"], strict=True))
            qualified = None
            if panel == "historical_positive" and {"premise", "query", "joint", "wrong_role"} <= arms.keys():
                order = ("baseline", "premise", "query", "joint", "wrong_role")
                pattern = "".join("1" if scores[key] == "correct_positive" else "0" for key in order)
                effects[pattern] += 1
                invariant = arms["baseline"]["trace"]["context"].copy()
                invariant.pop("run_id")
                trials = []
                for name, label in (("baseline", "baseline"), ("treatment", "joint"), ("sham", "sham"),
                                    ("restore", "restore"), ("negative", "wrong_role")):
                    arm = arms[label]
                    trials.append(Trial.observed(name, invariant, [turn["functional"] for turn in arm["turns"]],
                                                arm["trace"]["sha256"], target=scores[label] == "correct_positive"))
                qualified = assess(*trials, cause="QUERY_OR_EVIDENCE", local=False,
                                   definition="exact supported final answer with oracle-supported admissible premise/query")
                receipts[qualified["grade"]] += 1
                receipts.update(qualified["failures"])
            assessments.write(json.dumps({"id": case["id"], "scores": scores, "qualification": qualified},
                                         ensure_ascii=False, separators=(",", ":")) + "\n")
    if refs:
        raise ValueError("incomplete historical dialogue assessment")
    report = {"prediction": receipt, "cohorts": dict(result), "factorial_order": [
        "baseline", "premise", "query", "joint", "wrong_role"], "factorial_outcomes": dict(effects),
        "qualifications": dict(receipts), "judgment_sha256": custody["judge_sha256"],
        "private_assessments_sha256": sha256_file(args.private_assessments),
        "limit": "Natural and isolated parser-to-memory replacements; source span slips remain separately scoped."}
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps({"factorial": dict(effects), "qualifications": dict(receipts), "cohorts": dict(result)},
                     ensure_ascii=False))


def main():
    arg = ArgumentParser(description=__doc__)
    arg.add_argument("--build", type=Path, default=BUILD)
    arg.add_argument("--custody", type=Path, required=True)
    sub = arg.add_subparsers(dest="cmd", required=True)
    pre = sub.add_parser("predict")
    pre.add_argument("--output", type=Path, required=True)
    scores = sub.add_parser("grade")
    for name in ("predictions", "report", "private-assessments"):
        scores.add_argument("--" + name, type=Path, required=True)
    args = arg.parse_args()
    (predict if args.cmd == "predict" else grade)(args)


if __name__ == "__main__":
    main()
