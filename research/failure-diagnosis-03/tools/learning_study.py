"""Codex, 2026-12-02. Recompute natural sparse gradients and compare optimizer interventions."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from math import sqrt
from pathlib import Path
from shutil import which
import gzip
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.learning import conflict_panel, content_id, observe_step, role_gradient, vector_norm
from learning_census import rows, sha


def emit(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8")


def lines(path, values):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "xt", encoding="utf8", newline="\n") as out:
        for value in values:
            out.write(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")


def ordered(values, salt):
    return sorted(values, key=lambda key: content_id([salt, key]))


class Research:
    def __init__(self, build, out):
        self.build, self.out = build, out
        self.sl = build / "semantic-learning-02"
        self.release = self.sl / "private/release-E3"
        self.app = self.release / "app"
        self.fda = self.sl / "ref-fda"
        self.fda2 = build / "failure-diagnosis-02/worktree/research/failure-diagnosis-02"
        self.prior = build / "failure-diagnosis-02/private"
        self.weights_path = self.release / "data/release_weights.json"
        self.manifest = json.loads((self.release / "RELEASE_MANIFEST.json").read_bytes())
        self.assets = {
            "source": build / "semantic-content-02/private/release.sqlite",
            "overlay": build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
            "context-overlay": build / "semantic-conversion-02/private/micls-context-r02.json",
            "source-overlay": self.release / "data/source_overlay.json",
        }
        assert sha(self.weights_path) == self.manifest["weights_sha256"]
        assert sha(self.assets["source-overlay"]) == self.manifest["private_source_overlay_sha256"]
        for key, expected in self.manifest["runtime_and_replay_tools_sha256"].items():
            if key in {"tools/run_research.py", "tools/train_local.py"} or key.startswith("sl02/"):
                assert sha(self.app / key) == expected
        self.checkpoint = json.loads(self.weights_path.read_bytes())
        sys.path[:0] = [str(self.app), str(self.app / "tools"), str(self.fda2), str(self.fda / "fda-task")]
        from adapters.live import frozen_imports
        frozen_imports(self.fda / "frozen/research")
        self.base = {**json.loads((self.fda / "frozen/checkpoint.json").read_bytes())["weights"],
                     **self.checkpoint["root_weights"], **self.checkpoint["role_weights"]}
        self.custody = json.loads((self.sl / "private/corpus-expanded/TRAINING_CUSTODY.json").read_bytes())
        corpus = self.sl / "private/corpus-expanded"
        for name in ("prompts", "labels"):
            assert sha(corpus / (name + ".jsonl")) == self.custody[name + "_sha256"]
        self.inputs = {r["id"]: r["text"] for r in rows(corpus / "prompts.jsonl")}
        self.labels = {r["id"]: r for r in rows(corpus / "labels.jsonl")}
        assert self.inputs.keys() == self.labels.keys()

    def replay(self, tag, inputs, weights):
        """Run the frozen prediction CLI with no access to references in its request."""
        launcher = sys.executable if Path(sys.executable).is_file() else which("python")
        if not launcher:
            raise FileNotFoundError("No Python for frozen student subprocess")
        allowed = ({"id", "turns"}, {"id", "text"})
        assert all(row.keys() in allowed for row in rows(inputs))
        result = self.out / (tag + ".predictions.private.jsonl.gz")
        program = [launcher, "-B", "-X", "utf8", str(self.app / "tools/run_research.py"),
                   "--fda", str(self.fda), "--arm", "ABCD", "--run", tag, "--inputs", str(inputs),
                   "--out", str(result), "--weights", str(weights), "--historical-trace",
                   "--training-capture", "--cap", "16000"]
        for key, value in self.assets.items():
            program.extend(["--" + key, str(value)])
        with (self.out / (tag + ".log")).open("x", encoding="utf8") as log:
            state = subprocess.run(program, cwd=self.app, stdout=log, stderr=subprocess.STDOUT, timeout=240)
        if state.returncode:
            raise ValueError("Frozen prompt-only subprocess failed: " + tag)
        receipt = json.loads(result.with_name(result.name + ".receipt.json").read_bytes())
        assert receipt["prediction_sha256"] == sha(result) and receipt["input_sha256"] == sha(inputs)
        assert receipt["parameters_file_sha256"] == sha(weights) and not receipt["socket_attempts"]
        return {r["id"]: r for r in rows(result)}, receipt


def sample_panel(study, reproduction):
    excluded = {item["id"] for item in rows(reproduction / "fit-prompts.private.jsonl")}
    prior = {item["id"]: item["score"] for item in rows(study.sl / "private/training/epoch4.private-cases.jsonl")}
    fit = ordered([key for key, label in study.labels.items()
                   if key not in excluded and label["split"] == "fit" and prior[key].get("roles/OK")],
                  "FDA03:fixed-natural-gradient-panel")[:48]
    prompts, metadata = {}, {}
    for key in fit:
        prompts[key] = [study.inputs[key]]
        metadata[key] = {"split": "fit_gradient_panel", "label": study.labels[key]}
    tune = [item["id"] for item in rows(reproduction / "tune-prompts.private.jsonl")]
    for key in tune:
        prompts[key] = [study.inputs[key]]
        metadata[key] = {"split": "tune", "label": study.labels[key]}
    calibration = ordered([key for key, label in study.labels.items() if label["split"] == "calibration"],
                          "FDA03:fixed-calibration")[:24]
    for key in calibration:
        prompts[key] = [study.inputs[key]]
        metadata[key] = {"split": "calibration", "label": study.labels[key]}
    independent = study.prior / "census/capability-v1"
    pins = json.loads((independent / "MANIFEST.json").read_bytes())
    for name in ("inputs.jsonl", "references.jsonl"):
        assert sha(independent / name) == pins["sha256"][name]
    external_prompts = {r["id"]: r["turns"] for r in rows(independent / "inputs.jsonl")}
    external_labels = {r["id"]: r for r in rows(independent / "references.jsonl")}
    selected = []
    for level in range(3, 8):
        for positive, amount in ((True, 8), (False, 4)):
            candidates = [key for key, label in external_labels.items()
                          if label["level"] == level and label["positive"] == positive]
            selected += ordered(candidates, "FDA03:fixed-FDA02-deliberate-holdout")[:amount]
    for key in selected:
        assert key not in metadata
        prompts[key] = external_prompts[key]
        metadata[key] = {"split": "independent_of_FDA03_update", "label": external_labels[key]}
    paths = study.out / "PROMPTS.private.jsonl", study.out / "REFERENCES.private.jsonl"
    lines(paths[0], ({"id": key, "turns": turns} for key, turns in prompts.items()))
    lines(paths[1], ({"id": key, **value} for key, value in metadata.items()))
    return prompts, metadata, paths


def natural_gradients(study, selected, baseline, prompts, meta):
    from fda2.learning import normalized_text, objective, role_rows, select_target
    receipt = Counter()
    gradients, slots, witnesses = {}, {}, []
    for key in selected:
        prompt = prompts[key][0]
        label = meta[key]["label"]
        record = baseline[key]
        domains = role_rows(record)
        target = select_target(label, domains, normalized_text(prompt), "normal")
        if target is None:
            receipt["no_aligned_positive_domain_in_capture"] += 1
            continue
        reference, candidate = target
        loss = objective(candidate, reference, study.base)
        gradient = role_gradient(loss["gradient"])
        receipt[loss["status"]] += 1
        receipt["nonzero_role_gradient"] += vector_norm(gradient) > 1e-12
        gradients[key] = gradient
        slots[key] = reference, candidate, loss, gradient
        witnesses.append((key, reference, candidate, loss, gradient))
    return gradients, slots, witnesses, receipt


def optimization(study, slots, gradients, *, origin="STUDENT_NATURAL"):
    from fda2.learning import objective
    from sl01.params import SparseAdaGrad
    from fda2.knowledge import code_ref
    active = [key for key, value in gradients.items() if vector_norm(value) > 1e-12]
    study_conflict = conflict_panel(gradients)
    degree = study_conflict["negative_degree"]
    conflict_exclusion = min(degree, key=lambda key: (-degree[key], content_id(key))) if degree else None
    neutral_options = [key for key in active if key != conflict_exclusion]
    neutral_exclusion = min(neutral_options, key=lambda key: (degree.get(key, 0), content_id(key))) if neutral_options else None
    normalizer = max(1., sqrt(len(active)))
    variants = {"batch": active, "sequential": active}
    if conflict_exclusion and neutral_exclusion:
        variants.update(
            drop_conflicting=[key for key in active if key != conflict_exclusion],
            equal_size_sham=[key for key in active if key != neutral_exclusion],
        )
    tracks = {}
    outputs = {}
    for name, identifiers in variants.items():
        optimizer = SparseAdaGrad(weights=study.base, prior=study.base, lr=.12, l2=.04, bound=.6)
        steps = []
        if name == "sequential":
            for key in identifiers:
                target, domain, _, _ = slots[key]
                recomputed = objective(domain, target, optimizer.weights)
                recalculated = role_gradient(recomputed["gradient"])
                step = observe_step(optimizer, {key: recalculated}, [key], normalizer)
                step["recomputed_gradient"] = recalculated
                step["recomputed_loss"] = {"status": recomputed["status"], "loss": recomputed["loss"]}
                steps.append(step)
        else:
            steps.append(observe_step(optimizer, {key: gradients[key] for key in identifiers}, identifiers, normalizer))
        output = study.out / (name + ".weights.private.json")
        replacements = {k: v for k, v in optimizer.weights.items() if study.base.get(k, 0.) != v}
        assert all(key.startswith('["stage","role",') for key in replacements)
        current = {**study.checkpoint, "role_weights": {**study.checkpoint["role_weights"], **replacements}}
        emit(output, current)
        outputs[name] = output
        tracks[name] = {"steps": steps, "changed_roles": len(replacements), "checkpoint_sha256": sha(output),
                        "code": code_ref(SparseAdaGrad.update)}
    private_opt = study.out / "OPTIMIZER_AND_CONFLICT.private.json"
    emit(private_opt, {"variants": tracks, "conflict": study_conflict,
                       "conflict_removed": conflict_exclusion, "sham_removed": neutral_exclusion})
    digest = {key: value for key, value in study_conflict.items()
              if key not in {"norms", "pairs", "negative_degree", "raw_sums"}}
    digest["gradient_scope"] = ("Fresh natural E3 case-local objectives disjoint from B6"
                                if origin == "STUDENT_NATURAL" else
                                "Recomputed finite candidate domains from the FDA03 B6 teacher forcing reproduction")
    digest["removed_conflict_degree"] = degree.get(conflict_exclusion, 0)
    digest["removed_sham_degree"] = degree.get(neutral_exclusion, 0)
    digest["fixed_normalizer"] = normalizer
    digest["evidence_sha256"] = sha(private_opt)
    return outputs, tracks, digest


def grade(study, meta, baseline, outcomes, tune_targets):
    from fda2.learning import exact_roles, role_rows, select_target, normalized_text
    sys.path.insert(0, str(study.fda / "frozen/research/semantic-conversion-01/benchmark"))
    from freeze import fold
    from score import normalize_operator
    from train_local import projection_match
    # Grader helper is imported after all student predictions have exited.
    sys.path.insert(0, str(study.fda2 / "tools"))
    from capability_grade import graph_matches, correct_answer

    def test(record, key, label, independent, targets):
        observed = record["turns"][-1]
        decision = observed["decision"] or {}
        state = observed["state"] or {}
        metrics = Counter(cases=1, any_accepted=bool(decision.get("accepted")),
                          no_answer=not observed.get("answer"), capture_drops=bool(record["training"]["parents"]),
                          verified_world_writes=bool(state.get("verified_world_write")),
                          external_actions=bool(state.get("external_action")))
        metrics["limited"] += bool(decision.get("search_limited"))
        if independent:
            aim = label["aim"]
            if label["positive"] and "graph" in aim:
                target = lambda graph: graph_matches(aim["graph"], graph)
            else:
                target = None
            if "answer" in aim:
                metrics["answer_comparable"] += 1
                metrics["answer_correct"] += correct_answer(observed["answer"], aim["answer"])
            if "avoid_graph" in aim:
                metrics["negative_graph_comparable"] += 1
                metrics["incorrect_control_acceptance"] += bool(decision.get("accepted")) and graph_matches(
                    aim["avoid_graph"], observed["graph"])
        elif label["references"]:
            target = lambda graph: any(projection_match(ref, graph, fold, normalize_operator)
                                       for ref in label["references"])
        else:
            target = None
        if target is not None:
            metrics["graph_comparable"] += 1
            metrics["correct_generated"] += any(target(graph) for graph in observed["generated"] or ())
            metrics["correct_retained"] += any(target(graph) for graph in observed["retained"])
            metrics["correct_accepted"] += bool(decision.get("accepted")) and target(observed["graph"])
            metrics["incorrect_graph_acceptance"] += bool(decision.get("accepted")) and not target(observed["graph"])
        if key in targets:
            role_target = targets[key]
            metrics["role_comparable"] += 1
            metrics["role_gold"] += any(all(exact_roles(row, role_target).values())
                                        for row in role_rows(record) if role_target.selects(row))
        return metrics

    by_arm, by_case = {}, []
    for name, (prediction, receipt) in outcomes.items():
        assert prediction.keys() == baseline.keys()
        groups = {}
        for key, record in prediction.items():
            split, label = meta[key]["split"], meta[key]["label"]
            metrics = test(record, key, label, split == "independent_of_FDA03_update", tune_targets)
            old, new = baseline[key]["turns"][-1], record["turns"][-1]
            for prop in ("generated", "retained", "top1", "decision", "answer", "state"):
                metrics[prop + "_changed"] += old[prop] != new[prop]
            groups.setdefault(split, Counter()).update(metrics)
            by_case.append({"id": key, "split": split, "arm": name, "metrics": metrics,
                            "result_content_sha256": content_id(record["turns"])})
        by_arm[name] = {"metrics_by_split": groups, "prediction_receipt": receipt}
    return by_arm, by_case


def trace_cases(study, panel, metadata, paths, baseline_receipt, gradient_witnesses, variants, outcomes, evaluation,
                *, gradient_origin="STUDENT_NATURAL", diagnostic_source=None):
    from dataclasses import asdict
    from fda2.core import Trace
    from fda2.learning import objective, select_target
    from fda2.knowledge import code_ref
    from sl01.params import SparseAdaGrad
    trace = Trace("FDA03:frozen-role-optimization", {"runtime_sha256": study.manifest["runtime_hash"],
                 "source_assets": study.manifest["assets_sha256"], "input_sha256": sha(paths[0]),
                 "route": "B", "budget": 2048, "beam": 16})
    weights = trace.obj("CHECKPOINT", {"file_sha256": sha(study.weights_path)}, origin="HISTORICAL_REPLAY")
    corpus = trace.obj("SOURCE_OR_TEACHER", study.custody["labels_sha256"], origin="HISTORICAL_REPLAY")
    grains, domains, targets = {}, {}, {}
    reference_panel = trace.obj("REFERENCE", {"selection_sha256": sha(paths[1])}, origin="HISTORICAL_REPLAY",
                                occurrence="sealed-study-panels")
    for key, ref, domain, loss, gradient in gradient_witnesses:
        raw = trace.obj("RAW_EXAMPLE", panel[key], origin="STUDENT_NATURAL", occurrence=key)
        teacher = trace.obj("REFERENCE", metadata[key]["label"], origin="HISTORICAL_REPLAY", occurrence=key)
        trace.event("select_supervision_record", [corpus], [teacher], code=code_ref(sample_panel))
        aligned = trace.obj("ALIGNMENT", asdict(ref), origin="HISTORICAL_REPLAY", occurrence=key)
        trace.event("align", [raw, teacher], [aligned], code=code_ref(select_target), relation="ALIGNED_TO")
        bounds = trace.obj("OPPORTUNITY_DOMAIN", {"frame": ref.predicate, "layout": ref.construction,
                           "anchor": ref.anchor, "limits": domain["search_limited"]},
                           origin=gradient_origin, occurrence=key)
        target = trace.obj("DECLARED_TARGET", asdict(ref), origin="HISTORICAL_REPLAY", occurrence=key)
        trace.event("declare", [aligned, raw], [target, bounds], code=code_ref(natural_gradients))
        candidates = trace.obj("CANDIDATE_DOMAIN", domain, origin=gradient_origin, occurrence=key,
                               ref={"capture_sha256": diagnostic_source or baseline_receipt["prediction_sha256"]})
        domain_deps = [raw, weights, bounds]
        if diagnostic_source:
            domain_deps.append(target)
        trace.event("load_captured_finite_domain", domain_deps, [candidates], code=code_ref(trace_cases),
                    details={"origin": gradient_origin, "capture_sha256": diagnostic_source})
        obj = trace.obj("LOSS", {k: v for k, v in loss.items() if k != "gradient"}, origin=gradient_origin, occurrence=key)
        grad = trace.obj("PER_SAMPLE_GRADIENT", gradient, origin=gradient_origin, occurrence=key)
        trace.event("evaluate_certified_role_forest", [target, candidates, weights], [obj, grad],
                    code=code_ref(objective), relation="GRADIENT_CONTRIBUTION",
                    details={"objective_status": loss["status"], "norm": vector_norm(gradient)})
        grains[key] = grad
        domains[key] = candidates
        targets[key] = target
    for name, variant in variants.items():
        first = variant["steps"][0]["before"]
        current = trace.obj("OPTIMIZER_STATE", first, origin=gradient_origin, occurrence=[name, "before"])
        trace.event("construct_isolated_optimizer", [weights], [current], code=code_ref(optimization))
        for index, step in enumerate(variant["steps"]):
            samples = step["sample_ids"]
            contributions = [grains[k] for k in samples]
            if "recomputed_gradient" in step:
                sample, = samples
                new_grad = trace.obj("PER_SAMPLE_GRADIENT", step["recomputed_gradient"], origin=gradient_origin,
                                     occurrence=[name, index, "latest"])
                new_loss = trace.obj("LOSS", step["recomputed_loss"], origin=gradient_origin,
                                     occurrence=[name, index, "latest"])
                trace.event("evaluate_updated_parameter_role_forest",
                            [targets[sample], domains[sample], current], [new_loss, new_grad],
                            code=code_ref(objective), relation="GRADIENT_CONTRIBUTION")
                contributions = [new_grad]
            aggregate = trace.obj("AGGREGATION", step["aggregate_gradient"], origin=gradient_origin,
                                  occurrence=[name, index])
            trace.event("collect_gradient_contributions", [current, *contributions],
                        [aggregate], code=code_ref(optimization), relation="AGGREGATED_INTO",
                        details={"method": name, "normalizer": step["normalizer"],
                                 "gradient_recomputed_on_current_parameters": name == "sequential"})
            step_info = trace.obj("CLIP_REGULARIZATION", step["per_key"], origin=gradient_origin, occurrence=[name, index])
            next_state = trace.obj("OPTIMIZER_STATE", step["after"], origin=gradient_origin, occurrence=[name, index])
            trace.event("optimizer_update", [current, aggregate], [step_info, next_state],
                        code=code_ref(SparseAdaGrad.update), relation="UPDATED_BY", details={"status": step["status"]})
            current = next_state
        checkpoint = trace.obj("CHECKPOINT", variant["checkpoint_sha256"], origin=gradient_origin, occurrence=name)
        trace.event("serialize_isolated_parameter_update", [current], [checkpoint], code=code_ref(optimization))
        regeneration = trace.obj("FRESH_PROCESS_REGENERATION", outcomes[name][1], origin="STUDENT_NATURAL", occurrence=name)
        trace.event("run_frozen_from_new_process", [checkpoint], [regeneration], code=code_ref(Research.replay),
                    relation="REPLAYED_AS", details={"prompt_sha256": sha(paths[0]), "references_in_request": False})
        withheld = trace.obj("HELDOUT_EVALUATION", evaluation[name]["metrics_by_split"], origin="HISTORICAL_REPLAY",
                             occurrence=name)
        trace.event("grade_heldout_in_diagnostic_process", [regeneration, reference_panel], [withheld], code=code_ref(grade))
    path = study.out / "LEARNING_OPERATION_GRAPH.private.json.gz"
    with gzip.open(path, "wt", encoding="utf8") as out:
        json.dump(trace.snapshot(), out, ensure_ascii=False, allow_nan=False)
    return {"trace_sha256": sha(path), "graph_check": trace.validate()}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reproduction", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    study = Research(args.build, args.out)
    from fda2.learning import normalized_text, role_rows, select_target
    prompts, meta, paths = sample_panel(study, args.reproduction)
    baseline, receipt = study.replay("baseline", paths[0], study.weights_path)
    fit = [key for key, info in meta.items() if info["split"] == "fit_gradient_panel"]
    grad, slots, witnesses, observed = natural_gradients(study, fit, baseline, prompts, meta)
    targets = {key: slot[0] for key, slot in slots.items()}
    for key, info in meta.items():
        if info["split"] not in {"tune", "calibration"}:
            continue
        domains = role_rows(baseline[key])
        text = normalized_text(prompts[key][0])
        selection = select_target(info["label"], domains, text, "normal") or select_target(
            info["label"], domains, text, "missing")
        if selection is not None:
            targets[key] = selection[0]
    outputs, tracks, conflict = optimization(study, slots, grad)
    outputs["restore"] = study.weights_path
    outcomes = {"baseline": (baseline, receipt)}
    with ThreadPoolExecutor(max_workers=3) as workers:
        jobs = {arm: workers.submit(study.replay, arm, paths[0], p) for arm, p in outputs.items()}
        for arm, job in jobs.items():
            outcomes[arm] = job.result()
    assert all(outcomes["restore"][0][key]["turns"] == baseline[key]["turns"] for key in baseline)
    measures, private_grades = grade(study, meta, baseline, outcomes, targets)
    grades_path = args.out / "HELDOUT_GRADES.private.jsonl.gz"
    lines(grades_path, private_grades)
    grads_path = args.out / "NATURAL_PER_SAMPLE_GRADIENTS.private.jsonl.gz"
    lines(grads_path, ({"sample_id": key, "origin": "STUDENT_NATURAL", "reference_id": content_id(meta[key]["label"]),
                      "alignment_status": "ALIGNED", "opportunity_domain_id": content_id([ref.predicate, ref.anchor, ref.construction]),
                      "candidate_domain_id": content_id(domain), "loss_status": "COMPUTED" if loss["status"] == "OK" else loss["status"],
                      "loss_value": loss.get("loss"), "gradient_status": "NONZERO" if vector_norm(g) > 1e-12 else "ZERO",
                      "gradient_contribution_ref": content_id(g), "gradient": g, "gradient_norm": vector_norm(g),
                      "nonzero_key_count": len(g), "positive_keys": sum(value > 0 for value in g.values()),
                      "negative_keys": sum(value < 0 for value in g.values()), "candidate_domain": domain,
                      "update_status": "ELIGIBLE_FOR_CONTROLLED_UPDATE", "evaluation_status": "FIT_GRADIENT_PANEL",
                      "evidence_refs": [receipt["prediction_sha256"]]}
                     for key, ref, domain, loss, g in witnesses))
    evidence = trace_cases(study, prompts, meta, paths, receipt, witnesses, tracks, outcomes, measures)
    assert all(not count["verified_world_writes"] and not count["external_actions"]
               for arm in measures.values() for count in arm["metrics_by_split"].values())
    public = {
        "run": "FDA03:separate-natural-role-gradient-experiment", "panel_sizes": dict(Counter(x["split"] for x in meta.values())),
        "selection": "Deterministic hash order, before any FDA03 update. Fit cases disjoint from FDA02 B6.",
        "frozen_e3_weights_sha256": sha(study.weights_path), "prompt_only_sha256": sha(paths[0]),
        "evaluation_reference_sha256": sha(paths[1]), "objective_observed": observed, "gradient_conflict": conflict,
        "restore_matches_natural": len(baseline), "per_sample_gradients_sha256": sha(grads_path),
        "private_grades_sha256": sha(grades_path), "optimization": {
            arm: {"steps": len(row["steps"]), "changed_keys": row["changed_roles"],
                  "checkpoint_sha256": row["checkpoint_sha256"],
                  "actual_clipping_occurrences": sum(stat["clipped"] for step in row["steps"]
                                                     for stat in step["per_key"].values())}
            for arm, row in tracks.items()},
        "evaluations": measures, "evidence_graph": evidence,
        "scope": "No FDA03 heldout cases contribute to gradients. Independent means held out from these updates; FDA02 prior results existed.",
    }
    emit(args.out / "LEARNING_GRADIENT_EXPERIMENT.json", public)
    print(json.dumps({key: public[key] for key in ("panel_sizes", "objective_observed", "gradient_conflict", "optimization")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
