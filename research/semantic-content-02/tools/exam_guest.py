"""Run the before/after students in the pinned network-isolated supervisor.

Codex, 2026-12-02. Gold never enters /inputs or /state.
"""
from pathlib import Path
import sys

sys.path.insert(0, "/app")
from nlpk_isolation import enforce, prove_isolation
from sc02.runtime import Student, publish_prior, research_release
from sc02.store import read, write
from prior_entry import run_cases

INPUTS, STATE, OUT = map(Path, ("/inputs", "/state", "/out"))


def main():
    if sys.argv[1] != "evaluate" or {p.name for p in INPUTS.iterdir()} != {
            "questions.json", "intervention.json", "probe_paths.json"}:
        raise ValueError("incorrect isolated input channel")
    guard_paths = [*read(INPUTS / "probe_paths.json"), sys.argv[2]]
    isolation = prove_isolation(guard_paths)
    from collections import Counter
    audit = Counter()
    enforce(audit)
    prior = publish_prior(Path("/native"), Path("/native"), STATE / "lexical")
    release = research_release(prior, STATE / "sc02.sqlite")
    from sco.runtime import Student as PriorStudent

    intervention = read(INPUTS / "intervention.json")
    context = {"directed_ili": intervention["directed_ili"]}
    questions = read(INPUTS / "questions.json")
    answers = {
        "BEFORE_SC01": run_cases(lambda: PriorStudent(prior, **context), questions),
        "AFTER_SC02": run_cases(lambda: Student(release, **context), questions),
    }
    if intervention.get("trial_lattice"):
        from sc02.lattice_study import LatticeStudent
        answers["TRIAL_HOWNET_CHART"] = run_cases(lambda: LatticeStudent(release, **context), questions)
    student = PriorStudent(prior, **context)
    direction = {"forward": sum(student.align_ili(a,b)["status"] == "RESOLVED" for a,b,_ in context["directed_ili"]),
                 "reverse_quarantined": sum(student.align_ili(b,a)["status"] == "QUARANTINED"
                                            for a,b,_ in context["directed_ili"])}
    calls = sum(turn["response"]["model_calls"] for arm in answers.values()
                for document in arm.values() for turn in document)
    metric = {"operating_system": isolation, "audit": dict(audit), "external_model_calls": calls,
              "historical_directed_ili": direction, "staged_original_corpora": 0, "staged_gold_labels": 0,
              "new_hownet_chart_selected_turns": sum(bool(turn["response"]["trace"].get("sc02_source_class_ids"))
                      for document in answers.get("TRIAL_HOWNET_CHART", {}).values() for turn in document),
              "case_documents": len(questions), "case_turns": sum(len(d["turns"]) for d in questions)}
    if calls or any(key.startswith("blocked_runtime_") for key in audit) or direction != {
            "forward": 8, "reverse_quarantined": 8}:
        raise ValueError("isolated student or historical ILI integrity regression")
    write(OUT / "answers.json", answers)
    write(OUT / "release.json", release.receipt())
    write(OUT / "isolation.json", metric)
    release.store.connection.close()


if __name__ == "__main__":
    main()
