"""Codex, 2026-12-02. Attribute update differences in a separately scoped teacher-oracle panel."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.learning import content_id, role_gradient, vector_norm
from learning_boundaries import recreate_target
from learning_census import rows, sha
from learning_study import Research, emit, grade, lines, optimization, trace_cases


def main():
    arg = ArgumentParser(description=__doc__)
    arg.add_argument("--build", type=Path, required=True)
    arg.add_argument("--out", type=Path, required=True)
    arg.add_argument("--reproduction", type=Path, required=True)
    arg.add_argument("--natural-study", type=Path, required=True)
    opts = arg.parse_args()
    opts.out.mkdir(parents=True, exist_ok=False)
    study = Research(opts.build, opts.out)
    from fda2.learning import normalized_text, objective, role_rows, select_target
    capture = opts.reproduction / "LEARNING_CASES.private.jsonl.gz"
    earlier = json.loads((opts.reproduction / "LEARNABILITY_FUNNEL.json").read_bytes())
    assert sha(capture) == earlier["fit_case_evidence_sha256"]
    specimens = [item for item in rows(capture) if item["cohort"] == "missing"]
    assert len(specimens) == 36
    domains, grads, witnesses = {}, {}, []
    for sample in specimens:
        key, target = sample["id"], recreate_target(sample)
        exact = sample["role_domains"]["local_oracle"]
        result = objective(exact, target, study.base)
        previous = sample["arms"]["local_oracle"]
        assert result["gradient"] == previous["gradient"] and result["status"] == previous["status"]
        g = role_gradient(result["gradient"])
        domains[key] = target, exact, result, g
        grads[key] = g
        witnesses.append((key, target, exact, result, g))
    out, tracks, conflict = optimization(study, domains, grads, origin="ORACLE")
    assert conflict["negative_dot_pairs"] > 0 and set(out) == {
        "batch", "sequential", "drop_conflicting", "equal_size_sham"
    }
    replay = opts.natural_study / "baseline.predictions.private.jsonl.gz"
    receipt = json.loads(replay.with_name(replay.name + ".receipt.json").read_bytes())
    paths = tuple(opts.natural_study / (name + ".private.jsonl") for name in ("PROMPTS", "REFERENCES"))
    assert receipt["input_sha256"] == sha(paths[0]) and receipt["prediction_sha256"] == sha(replay)
    assert receipt["parameters_file_sha256"] == sha(study.weights_path)
    prompts = {item["id"]: item["turns"] for item in rows(paths[0])}
    meta = {item["id"]: {k: item[k] for k in ("split", "label")} for item in rows(paths[1])}
    assert not (prompts.keys() & domains.keys()), "Oracle-fitting inputs overlap the held-out evaluation panel"
    results = {"baseline": ({r["id"]: r for r in rows(replay)}, receipt)}
    out["restore"] = study.weights_path
    with ThreadPoolExecutor(max_workers=3) as threads:
        tasks = {arm: threads.submit(study.replay, arm, paths[0], path) for arm, path in out.items()}
        results.update((arm, job.result()) for arm, job in tasks.items())
    baseline = results["baseline"][0]
    assert all(results["restore"][0][key]["turns"] == baseline[key]["turns"] for key in baseline)
    test_roles = {}
    for key, entry in meta.items():
        if entry["split"] == "independent_of_FDA03_update":
            continue
        roles = role_rows(baseline[key])
        probe = select_target(entry["label"], roles, normalized_text(prompts[key][0]), "normal")
        if probe is not None:
            test_roles[key] = probe[0]
    evaluation, grades = grade(study, meta, baseline, results, test_roles)
    raw_grades = opts.out / "HELDOUT_ORACLE_UPDATE_GRADES.private.jsonl.gz"
    lines(raw_grades, grades)
    updates_panel = {key: [study.inputs[key]] for key in domains}
    updates_meta = {key: {"split": "teacher_reproduction", "label": study.labels[key]} for key in domains}
    trace = trace_cases(study, updates_panel, updates_meta, paths, receipt, witnesses, tracks, results,
                        evaluation, gradient_origin="ORACLE", diagnostic_source=sha(capture))
    summary = {
        "scope": "E3 fresh finite-objective teacher domains. All evaluations are performed by a separate raw-prompt process and a local grading process.",
        "origin": "ORACLE", "cases": len(specimens), "nonzero": sum(vector_norm(x) > 1e-12 for x in grads.values()),
        "gradient_conflict": conflict, "matched_control": "Same update count, fixed batch normalizer, lowest-degree disjoint sample omission",
        "replay_frozen_restoration_exact": len(baseline), "frozen_weights_sha256": sha(study.weights_path),
        "teacher_domain_case_file_sha256": sha(capture), "evaluation_reference_sha256": sha(paths[1]),
        "all_fitting_input_ids_disjoint_from_evaluation": True,
        "optimization": {name: {"steps": len(x["steps"]), "changed_keys": x["changed_roles"],
                               "checkpoint_sha256": x["checkpoint_sha256"],
                               "clipping_occurrences": sum(info["clipped"] for step in x["steps"]
                                                          for info in step["per_key"].values())}
                         for name, x in tracks.items()},
        "trace": trace, "evaluations": evaluation, "private_case_grade_sha256": sha(raw_grades),
        "reference_for_gradient_source": content_id([earlier["training_corpus_custody_sha256"], sha(capture)]),
    }
    emit(opts.out / "LEARNING_ORACLE_CONFLICT.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in {"evaluations"}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
