"""SC01 real-text execution, inside the inherited isolated supervisor.

Codex, 2026-12-01. This process receives no corpus, source archive, or gold.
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


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def run_cases(factory, documents):
    answers = {}
    for document in documents:
        if set(document) != {"id", "turns"} or not all(isinstance(turn, str) for turn in document["turns"]):
            raise ValueError("only stable document ID and natural input belong in the student process")
        student = factory()
        turns = []
        for text in document["turns"]:
            t0 = perf_counter_ns()
            answer = student.analyze(text)
            turns.append({"response": answer, "ns": perf_counter_ns() - t0})
        answers[document["id"]] = turns
    return answers


def interventions(student, release, old_lexicon):
    from sco.runtime import LEXICAL

    predicate = "OA:SC01:PRED:保护:protect"
    grammar = "OA:SC01:G:possession"
    lexical = "OA:SC01:CLASS:COW-1.1:cow-00015388-n-w45703"
    cases = (
        (LEXICAL, "小王保护了动物。", "selected_class_ids", lexical),
        (predicate, "小王保护了动物。", "selected_predicate_class_ids", predicate),
        (grammar, "小红有动物吗？", "grammar_ids_used", grammar),
    )
    results = []
    for removed, text, field, identity in cases:
        revoked = release.without(removed)
        stages = []
        for row in (release, revoked, revoked.restore(removed)):
            engine = student(row)
            value = engine.analyze(text)
            control = student(row).analyze("小红打开盒子。")
            stages.append({"status": value["status"], "release": row.identity,
                           "selected": value["trace"][field], "semantic_ir": value["semantic_ir"],
                           "defs": value["trace"]["selected_def_ids"], "trace_sha256": value["trace"]["trace_sha256"],
                           "baseline_control_semantic_ir": control["semantic_ir"],
                           "baseline_control_status": control["status"]})
        before, empty, restored = stages
        if not (before["status"] == "RESOLVED" and identity in before["selected"]
                and before["defs"] and identity not in empty["selected"]
                and empty["status"] != "RESOLVED" and before == restored
                and before["baseline_control_status"] == empty["baseline_control_status"] == "RESOLVED"
                and before["baseline_control_semantic_ir"] == empty["baseline_control_semantic_ir"]):
            raise ValueError("native intervention did not preserve the scoped switch and its unrelated control")
        results.append({"revoked_id": removed, "input": text, "stages": stages})

    engine = student(release)
    by_class = engine.by_id(lexical)
    allowed_legacy = sorted(old_lexicon)
    for surface in allowed_legacy:
        value = engine.lookup(surface, "COW-1.1")
        expected = {entry["sense_id"] for entry in old_lexicon[surface]}
        candidates = (value["semantic_ir"] or {}).get("senses", [])
        seen = {row.get("source_identity", {}).get("sense_id") or row.get("sense_id") for row in candidates}
        results.append({"historic_source_query": surface, "expected_count": len(expected),
                        "current_count": len(seen), "prior_native_sense_ids_retained": expected <= seen,
                        "status": value["status"]})
    missing = engine.lookup("戴帽子的蜥蜴岛", "COW-1.1")
    return {"interventions": results[:3], "historical_source_query_replay": results[3:],
            "historic_missing_source_result": missing["status"],
            "native_class_method": [event["kind"] for event in by_class["native_trace"]],
            "class_id_query_expected": by_class["status"]}


def main():
    sys.path.insert(0, str(APP))
    from nlpk_isolation import enforce, prove_isolation
    if sys.argv[1] != "evaluate" or {file.name for file in INPUTS.iterdir()} != {
            "questions.json", "intervention.json", "probe_paths.json"}:
        raise ValueError("unexpected evaluation channel")
    probes = read(INPUTS / "probe_paths.json")
    isolation = prove_isolation([*probes, sys.argv[2]])
    audit = Counter()
    enforce(audit)

    from sco.runtime import Student, publish
    from sfo.runtime import Session
    chart = Path("/native")
    lexicon = read(STATE / "baseline_projection.json")
    options = read(INPUTS / "intervention.json")
    docs = read(INPUTS / "questions.json")
    mappings = options["directed_ili"]
    after = publish(chart, chart, STATE / "lexical")
    write(OUT / "release.json", after.receipt())
    baseline = lambda: Session(native_root=chart, arm="COMBINED_EXPLICIT", source_lexicon=lexicon,
                               directed_ili=mappings, released=after.parent)
    current = lambda: Student(after, prior_lexicon=lexicon, directed_ili=mappings)
    answers = {"BASELINE": run_cases(baseline, docs), "CONTENT": run_cases(current, docs)}
    write(OUT / "interventions.json", interventions(
        lambda release: Student(release, prior_lexicon=lexicon, directed_ili=mappings), after, lexicon))
    check = current()
    direction = {"forward": sum(check.align_ili(left, right)["status"] == "RESOLVED" for left,right,_ in mappings),
                 "reverse_quarantined": sum(check.align_ili(right, left)["status"] == "QUARANTINED"
                                            for left,right,_ in mappings)}
    write(OUT / "answers.json", answers)
    model_calls = sum(row["response"]["model_calls"] for documents in answers.values()
                      for turns in documents.values() for row in turns)
    write(OUT / "isolation.json", {"operating_system": isolation, "audit": dict(audit),
                                  "external_model_calls": model_calls, "historical_directed_ili": direction,
                                  "staged_original_corpora": 0, "staged_gold_labels": 0})
    if model_calls or any(key.startswith("blocked_runtime_") for key in audit):
        raise ValueError("isolated student attempted a runtime network, process or forbidden file access")
    if direction != {"forward": 8, "reverse_quarantined": 8}:
        raise ValueError("historical directionality regression")


if __name__ == "__main__":
    main()

