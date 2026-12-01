"""Evaluate in the earlier, unchanged NLPK01 kernel isolation supervisor.

Codex, 2026-12-01. This process receives natural language and local injected
state. Scoring and original corpus access stay in the host process.
"""
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter_ns

APP = Path("/app")
INPUTS = Path("/inputs")
STATE = Path("/state")
OUT = Path("/out")
ARMS = ("BASELINE_FROZEN", "HAND_AUTHORED", "SOURCE_IMPORTED", "TEACHER_INJECTED", "COMBINED_EXPLICIT")


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def run_new(questions, options):
    from sfo.inject import InjectionRelease
    from sfo.runtime import Session

    lexicon = read(STATE / "source_lexicon.json")
    release = InjectionRelease.compile(options["accepted_rule_ids"], em01_root=Path("/native"))
    write(OUT / "release.json", release.receipt)
    compare_releases(Session, release)
    check_goals(Session, release)
    responses = {}
    for arm in ARMS[2:]:
        documents = {}
        for doc in questions:
            session = Session(native_root=Path("/native"), arm=arm, source_lexicon=lexicon,
                              released=release)
            turns = []
            for turn in doc["turns"]:
                t0 = perf_counter_ns()
                if turn["channel"] == "source":
                    answer = session.lookup(turn["text"], source_id="COW-1.1")
                else:
                    answer = session.analyze(turn["text"])
                turns.append({"response": answer, "ns": perf_counter_ns() - t0})
            documents[doc["id"]] = turns
        responses[arm] = documents
    alignments = options["directed_ili"]
    session = Session(native_root=Path("/native"), arm="COMBINED_EXPLICIT", directed_ili=list(alignments.values()))
    write(OUT / "directed_ili.json", [
        {"case_id": key, "forward": session.align_ili(from_id, to_id),
         "reverse": session.align_ili(to_id, from_id)}
        for key, (from_id, to_id, _) in sorted(alignments.items())
    ])
    return responses


def compare_releases(session_type, release):
    rule = "OA:SF01:G:bei-transitive-aspect"
    versions = {"active": release, "revoked": release.without(rule)}
    versions["restored"] = versions["revoked"].restore(rule)
    rows = {}
    for phase, revision in versions.items():
        target = session_type(native_root=Path("/native"), released=revision).analyze("杯子被小王拿走了。")
        control = session_type(native_root=Path("/native"), released=revision).analyze("小王拿走了杯子。")
        rows[phase] = {"release": revision.receipt["release_id"],
                       "target": {"status": target["status"], "ir": target["semantic_ir"],
                                  "used": target["trace"]["grammar_ids_used"]},
                       "unrelated_control": {"status": control["status"], "ir": control["semantic_ir"]}}
    a, b, c = (rows[key] for key in ("active", "revoked", "restored"))
    if (a["target"]["status"] != "RESOLVED" or rule not in a["target"]["used"] or
            b["target"]["status"] == "RESOLVED" or a["target"] != c["target"] or
            a["release"] != c["release"] or a["release"] == b["release"] or
            a["unrelated_control"] != b["unrelated_control"] or
            a["unrelated_control"] != c["unrelated_control"] or
            a["unrelated_control"]["status"] != "RESOLVED"):
        raise ValueError("revocation did not isolate the construction's causal contribution")
    write(OUT / "injection_intervention.json", {"removed_rule": rule, "stages": rows, "matched": True})


def check_goals(session_type, release):
    rows = {}
    for name, text in (("request", "请打开盒子。"), ("polar_question", "请打开盒子吗？"),
                       ("negated", "请不要打开盒子。")):
        out = session_type(native_root=Path("/native"), released=release).analyze(text)
        rows[name] = {"status": out["status"], "goals": out["goal_candidates"],
                      "last_discourse_event": out["state"]["last_event"]}
    request = rows["request"]
    if request["status"] != "RESOLVED" or len(request["goals"]) != 1:
        raise ValueError("positive goal projection could not be demonstrated")
    goal = request["goals"][0]
    if (goal["status"] != "CANDIDATE" or goal["executable"] or rows["polar_question"]["goals"]
            or rows["negated"]["goals"] or any(row["last_discourse_event"] for row in rows.values())):
        raise ValueError("control violated the experimental Goal authority boundary")
    write(OUT / "goal_controls.json", rows)


def run_old(questions):
    sys.path.insert(0, str(APP / "legacy"))
    from elu.runtime import catalogued, make_snapshot
    from l2g.runtime import project

    _, pins = catalogued()
    runtime = make_snapshot(pins, 1)
    results = {}
    for arm, old_arm in zip(ARMS[:2], ("L0", "L1"), strict=True):
        documents = {}
        for doc in questions:
            turns = []
            for turn in doc["turns"]:
                t0 = perf_counter_ns()
                response = project(old_arm, runtime, {"text": turn["text"]})
                turns.append({"response": response, "ns": perf_counter_ns() - t0})
            documents[doc["id"]] = turns
        results[arm] = documents
    return results


def main():
    sys.path.insert(0, str(APP))
    from nlpk_isolation import enforce, prove_isolation
    if sys.argv[1] != "evaluate":
        raise ValueError("SF01 uses the supervisor's evaluate entry only")
    if {file.name for file in INPUTS.iterdir()} != {"questions.json", "intervention.json", "probe_paths.json"}:
        raise ValueError("unexpected student input channel")
    probes = read(INPUTS / "probe_paths.json")
    isolation = prove_isolation([*probes, sys.argv[2]])
    events = Counter()
    enforce(events)

    lessons = read(INPUTS / "intervention.json")
    questions = read(INPUTS / "questions.json")
    for doc in questions:
        if set(doc) != {"id", "turns"} or any(set(turn) != {"text", "channel"} for turn in doc["turns"]):
            raise ValueError("student inputs must not include gold labels")
    responses = {**run_old(questions), **run_new(questions, lessons)}
    write(OUT / "answers.json", responses)
    model_calls = sum(turn["response"].get("model_calls", 0)
                      for docs in responses.values() for turns in docs.values() for turn in turns)
    write(OUT / "isolation.json", {"phase": "evaluate", "operating_system": isolation,
                                  "audit": dict(events), "external_model_calls": model_calls,
                                  "original_source_files_in_stage": 0,
                                  "gold_labels_in_stage": 0, "python_version": sys.version.split()[0]})
    if model_calls or any(name.startswith("blocked_runtime_") for name in events):
        raise RuntimeError("runtime attempted out-of-scope access")


if __name__ == "__main__":
    main()

