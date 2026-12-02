"""Codex, 2026-12-02. Isolated finite-role teacher forcing on exposed SL02 development data."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
from math import fsum, sqrt
from pathlib import Path
from shutil import which
from types import SimpleNamespace
import gzip
import json
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda2.causal import Trial, assess as assess_controlled
from fda2.core import Trace, digest
from fda2.knowledge import code_ref, file_sha
from fda2.learning import (exact_roles, force_precondition, inject_local_candidate,
                           normalized_text, objective, role_rows, select_target)


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def classify(result):
    grad = result["gradient"]
    return {
        "status": result["status"], "loss": result["loss"],
        "nonzero_gradient_keys": sum(abs(x) > 1e-12 for x in grad.values()),
        "kept_training_gradient_keys": sum(k.startswith('["stage","role",') and abs(x) > 1e-12
                                            for k, x in grad.items()),
        "flat_positive_roles": sum(v["status"] == "OK" for v in result["flat"].values()),
        "flat_trainable_roles": sum(any(abs(x) > 1e-12 for x in v["gradient"].values())
                                    for v in result["flat"].values()),
    }


def target_rows(case, target):
    return [row for row in role_rows(case)
            if target.selects(row) and target.roles.keys() <= row["domains"].keys()]


def pick_prior(sl, inputs, labels, read_records, goals):
    epoch = {row["id"]: row for row in read_records(sl / "private/training/epoch4.private-cases.jsonl")}
    wanted = {}
    pools = defaultdict(list)
    for pred in sorted((sl / "private/training/r3").glob("shard-*.jsonl.gz")):
        if file_sha(pred) != json.loads(pred.with_name(pred.name + ".receipt.json").read_bytes())["prediction_sha256"]:
            raise ValueError("Frozen training replay receipt mismatch")
        for row in read_records(pred):
            ident = row["id"]
            label = labels[ident]
            source = label["development_origin"]
            split = label["split"]
            score = epoch[ident]["score"]
            for cohort, key in (("missing", "roles/NO_REFERENCE_ASSIGNMENT"), ("normal", "roles/OK")):
                group = (source, split, cohort)
                if group in goals and score.get(key):
                    pools[group].append((ident, role_rows(row)))
    selected = Counter()
    for group, quota in goals.items():
        source, split, role = group
        for ident, domains in sorted(pools[group], key=lambda row: sha256(row[0].encode()).hexdigest()):
            if ident in wanted:
                continue
            proposal = select_target(labels[ident], domains, normalized_text(inputs[ident]), role)
            if proposal is None:
                continue
            target, chosen = proposal
            members = [row for row in domains if target.selects(row) and target.roles.keys() <= row["domains"].keys()]
            index = next(i for i, row in enumerate(members) if row is chosen)
            wanted[ident] = (source, split, role, target, index, digest(chosen))
            selected[group] += 1
            if selected[group] == quota:
                break
    return wanted, [{"origin": k[0], "split": k[1], "cohort": k[2],
                     "pool": len(pools[k]), "selected": selected[k], "target": goals[k]} for k in goals]


def recorded_domain(row, target):
    return {role: sorted(ids) for role, ids in exact_roles(row, target).items()}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    p = parser.parse_args()
    start = perf_counter()
    sl = p.build / "semantic-learning-02"
    release = sl / "private/release-E3"
    app = release / "app"
    sys.path.insert(0, str(app))
    sys.path.insert(0, str(app / "tools"))
    from sl02.runtime import connect_fda, deny_network, open_engine
    from tools.run_research import read_records, replay_case, write_line
    fda = sl / "ref-fda"
    frozen = connect_fda(fda)
    from adapters.live import frozen_imports
    frozen_imports(frozen / "research")
    from fda.core import RunContext, digest as fda_digest
    from fda.interventions import Replay, assess
    from sl01.params import SparseAdaGrad
    from sl01.role_forest import compile_role_forest, RoleForest
    from sl01.live import LearnMixin
    from sl02.local_training import LocalChoice, nll
    from tools.train_local import choices_for_events, projection_match
    sys.path.insert(0, str(frozen / "research/semantic-conversion-01/benchmark"))
    from score import normalize_operator
    from freeze import fold
    manifest = json.loads((release / "RELEASE_MANIFEST.json").read_bytes())
    weights_path = release / "data/release_weights.json"
    overlay_path = release / "data/source_overlay.json"
    paths = {
        "source": p.build / "semantic-content-02/private/release.sqlite",
        "overlay": p.build / "semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
        "context_overlay": p.build / "semantic-conversion-02/private/micls-context-r02.json",
        "source_overlay": overlay_path,
    }
    assert file_sha(weights_path) == manifest["weights_sha256"]
    assert file_sha(overlay_path) == manifest["private_source_overlay_sha256"]
    checkpoint = json.loads(weights_path.read_bytes())
    weights = {k: checkpoint[k] for k in ("event_weights", "role_weights", "root_weights")}
    corpus = sl / "private/corpus-expanded"
    custody = json.loads((corpus / "TRAINING_CUSTODY.json").read_bytes())
    assert file_sha(corpus / "prompts.jsonl") == custody["prompts_sha256"]
    assert file_sha(corpus / "labels.jsonl") == custody["labels_sha256"]
    inputs = {row["id"]: row["text"] for row in read_records(corpus / "prompts.jsonl")}
    labels = {row["id"]: row for row in read_records(corpus / "labels.jsonl")}
    assert inputs.keys() == labels.keys()
    goals = {("native_fit", "fit", "missing"): 18, ("prior_dev", "fit", "missing"): 18,
             ("native_fit", "fit", "normal"): 7, ("prior_dev", "fit", "normal"): 7,
             ("native_tune", "tune", "normal"): 3, ("prior_dev", "tune", "normal"): 12,
             ("prior_dev", "tune", "missing"): 9}
    wanted, selection = pick_prior(sl, inputs, labels, read_records, goals)
    counts = Counter(row[2] for row in wanted.values() if row[1] == "fit")
    assert counts["missing"] >= 30 and counts["normal"] >= 10, selection
    p.output.mkdir(parents=True, exist_ok=False)
    fit_requests = p.output / "fit-prompts.private.jsonl"
    tune_requests = p.output / "tune-prompts.private.jsonl"
    for split, dst in (("fit", fit_requests), ("tune", tune_requests)):
        with dst.open("x", encoding="utf8", newline="\n") as out:
            for ident, row in wanted.items():
                if split == row[1]:
                    write_line(out, {"id": ident, "text": inputs[ident]})
    def student_replay(requests, tag, weight_file):
        """Separate process deliberately receives prompt-only data and assets."""
        dst = p.output / f"{tag}.private.jsonl.gz"
        launch = sys.executable if Path(sys.executable).is_file() else which("python")
        if launch is None:
            raise FileNotFoundError("No runnable Python executable")
        args = [launch, "-B", "-X", "utf8", str(app / "tools/run_research.py"), "--fda", str(fda),
                "--arm", "ABCD", "--run", tag, "--inputs", str(requests), "--out", str(dst),
                "--weights", str(weight_file), "--historical-trace", "--training-capture", "--cap", "15000"]
        for key, value in paths.items():
            args.extend(("--" + key.replace("_", "-"), str(value)))
        with (p.output / (tag + ".log")).open("x", encoding="utf8") as out:
            completed = subprocess.run(args, cwd=app, stdout=out, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf8", timeout=180)
        if completed.returncode:
            raise ValueError("Label-free replay failed: " + tag)
        receipt = json.loads(dst.with_name(dst.name + ".receipt.json").read_bytes())
        assert receipt["prediction_sha256"] == file_sha(dst) and receipt["input_sha256"] == file_sha(requests)
        assert not receipt["socket_attempts"]
        return {row["id"]: row for row in read_records(dst)}, receipt
    actual_fit, receipts_fit = student_replay(fit_requests, "fit-natural", weights_path)
    actual_tune, receipts_tune = student_replay(tune_requests, "tune-natural", weights_path)
    attempted = deny_network()
    contexts = {"route": "b", "beam": 16, "budget": 2048, "weights_sha256": file_sha(weights_path),
                "assets_sha256": {**manifest["assets_sha256"], "source_overlay": file_sha(overlay_path)},
                "runtime_sha256": manifest["runtime_hash"], "input_sha256": file_sha(fit_requests)}
    trace = Trace("fda02-role-teacher", contexts)
    trace.scope("optimization", "One sparse AdaGrad step on isolated eligible fit gradients",
                completed=True, captured=True, comparable=True)
    fit_index = trace.obj("dataset", custody, scope_id="optimization", origin="private_custody",
                          ref={"sha256": file_sha(fit_requests)})
    before_node = trace.obj("parameter_checkpoint", {"sha256": file_sha(weights_path)}, scope_id="optimization",
                            origin="immutable", ref={"freeze": manifest["candidate_commit"]})
    gradients = defaultdict(list)
    gradient_nodes = []
    funnel = defaultdict(Counter)
    resolutions = Counter()
    causal_levels = Counter()
    other_supervision = Counter()
    per_case = p.output / "LEARNING_CASES.private.jsonl.gz"
    with (
        open_engine(frozen, arm="ABCD", **paths, **weights) as engine,
        gzip.open(per_case, "xt", encoding="utf8", newline="\n", compresslevel=3) as out,
    ):
        base = dict(engine.learned)
        for ident, (origin, split, cohort, target, index, pinned_domain) in wanted.items():
            if split != "fit":
                continue
            key = origin + "/" + cohort
            tally = funnel[key]
            tally["cases"] += 1
            prediction = actual_fit[ident]
            fresh = target_rows(prediction, target)
            position = next((i for i, row in enumerate(fresh) if digest(row) == pinned_domain), None)
            if position is None:
                tally["scope_not_observed_in_fresh_replay"] += 1
                write_line(out, {"id": ident, "cohort": cohort, "status": "FRESH_SCOPE_NOT_OBSERVED",
                                 "target": asdict(target), "input_sha256": digest(inputs[ident]),
                                 "old_domain_ordinal": index, "old_domain_digest": pinned_domain,
                                 "actual_matching_scope_candidates": len(fresh)})
                continue
            # Directly bind the fresh replay to its actual recorded domain.
            # Use the first same-scope occurrence for all no-precondition arms.
            natural = fresh[position]
            tally["exact_frozen_domains_matched"] += 1
            recorded = classify(objective(natural, target, base))
            text = inputs[ident]
            plain = RunContext(fda_digest([text]), manifest["candidate_commit"],
                               manifest["assets_sha256"], contexts)
            args = SimpleNamespace(cap=15000, run="FDA02-role-oracle", historical_trace=True,
                                   route="b", budget=2048, training_capture=True)
            inserted_pre = []
            with force_precondition(engine, target, inserted_pre):
                pre_case, _, _ = replay_case(engine, ident, [text], plain, args, "full")
            pre_rows = target_rows(pre_case, target)
            precondition = pre_rows[position] if len(pre_rows) > position else None
            restored_case, _, _ = replay_case(engine, ident, [text], plain, args, "full")
            sham_case, _, _ = replay_case(engine, ident, [text], plain, args, "full")
            restored = target_rows(restored_case, target)
            sham = target_rows(sham_case, target)
            correct_domain, inserted_correct = inject_local_candidate(engine, natural, target)
            wrong_domain, inserted_wrong = inject_local_candidate(engine, natural, target, wrong=True)
            cells = {"natural": natural, "local_oracle": correct_domain, "wrong_oracle": wrong_domain}
            if precondition is not None:
                cells["precondition"] = precondition
            else:
                tally["precondition/provenance_of_target_not_observed"] += 1
            if len(restored) > position:
                cells["restore"] = restored[position]
            if len(sham) > position:
                cells["sham"] = sham[position]
            local = {arm: objective(row, target, base) for arm, row in cells.items()}
            aggregate = {arm: classify(result) for arm, result in local.items()}
            restored_equal = bool("restore" in cells and "sham" in cells
                                  and digest(natural) == digest(cells["restore"]) == digest(cells["sham"]))
            tally["restored_domain_sham_exact"] += restored_equal
            tally["trace_dropped_cases"] += bool(prediction["training"]["parents"] or pre_case["training"]["parents"])
            for arm, group in aggregate.items():
                tally[arm + "/" + group["status"]] += 1
                tally[arm + "/nonzero_gradient"] += bool(group["nonzero_gradient_keys"])
                tally[arm + "/partial_role_gradient"] += bool(group["flat_trainable_roles"])
            scope = "fit-" + digest(ident)[:20]
            trace.scope(scope, "One selected role-binding domain with anchored overt targets and measured restores",
                        completed=True, exhausted=None, limited=natural["search_limited"],
                        captured=not prediction["training"]["parents"], comparable=True,
                        counters={"slots": len(target.roles), "domains": len(natural["domains"])})
            sample = trace.obj("raw_input", text, scope_id=scope, origin=origin, occurrence=ident)
            lead = trace.obj("reference", labels[ident], scope_id=scope, origin="private_teacher",
                             occurrence=ident, ref={"corpus_sha256": file_sha(corpus / "labels.jsonl")})
            align = trace.obj("aligned_target", asdict(target), scope_id=scope, origin="alignment")
            trace.event("align_overt_reference", [sample, lead], [align], code=code_ref(select_target),
                        scope_id=scope, relation="supervised_by")
            natural_node = trace.obj("role_domain", natural, scope_id=scope, origin="frozen_raw_replay")
            trace.event("enumerate_constrained_role_domain", [sample, before_node], [natural_node],
                        code=code_ref(LearnMixin._solve_roles), scope_id=scope)
            evaluation_nodes = {}
            for arm, row in cells.items():
                domain_node = natural_node
                if arm != "natural":
                    domain_node = trace.obj("role_domain", row, scope_id=scope, origin=arm, occurrence=arm)
                    reference_nodes = [natural_node, align] if arm in {"precondition", "local_oracle", "wrong_oracle"} else [sample, before_node]
                    trace.event("measure_role_domain_" + arm, reference_nodes, [domain_node],
                                code=code_ref(inject_local_candidate if arm.endswith("oracle") else LearnMixin._solve_roles),
                                scope_id=scope, relation="counterfactual_of")
                result = local[arm]
                loss_node = trace.obj("role_loss", {k: v for k, v in result.items() if k != "gradient"},
                                      origin=arm, scope_id=scope)
                features = trace.obj("local_gradient", result["gradient"], origin=arm, scope_id=scope)
                calls = {"compile_role_forest": compile_role_forest, "evaluate_nll": RoleForest.evaluate_nll}
                trace.event("evaluate_local_loss_gradients", [domain_node, align, before_node],
                            [loss_node, features], code=code_ref(objective), scope_id=scope,
                            relation="supervised_by",
                            reason=result["status"],
                            details={"flat_objective": code_ref(nll),
                                     "forest_path_invoked": [code_ref(calls[k]) for k in result["forest_invocations"]]})
                evaluation_nodes[arm] = features
            has_train_signal = lambda arm: bool(aggregate.get(arm, {}).get("kept_training_gradient_keys", 0))
            comparison = None
            controlled = None
            if restored_equal and "restore" in aggregate:
                def receipt(arm, factors=()):
                    # The same anchored role target and pre-update configuration.
                    return Replay(ident, plain.invariant_hash, factors, has_train_signal(arm),
                                  float(not has_train_signal(arm)), digest(aggregate[arm]),
                                  "FDA02:B6:" + digest([ident, arm]))
                comparison = assess(receipt("natural"), receipt("local_oracle", ("exact_local_candidate",)),
                                    receipt("restore"), sham=receipt("sham", ("recompute_unchanged_domain",)))
                resolutions[comparison["status"]] += 1
                invariant = {**contexts, "sample": digest(text), "target": digest(asdict(target)),
                             "objective": code_ref(RoleForest.evaluate_nll), "frozen_domain": pinned_domain}
                def trial(label, arm):
                    return Trial.observed(label, invariant, aggregate[arm], "FDA02:B6:" + digest([ident, arm]),
                                          target=has_train_signal(arm))
                controlled = assess_controlled(
                    trial("baseline", "natural"), trial("treatment", "local_oracle"), trial("sham", "sham"),
                    trial("restore", "restore"), trial("negative", "wrong_oracle"),
                    cause="NO_GOLD_IN_DOMAIN", local=True,
                    definition="A nonzero stage-role gradient in the declared certified local domain.",
                )
                causal_levels[controlled["grade"]] += 1
            extras = {}
            refs = labels[ident]["references"]
            if cohort == "missing" and refs:
                groups = choices_for_events(prediction["training"], refs[0], fold, normalize_operator)
                events = [nll(list(group.values()), weights["event_weights"]) for group in groups.values()]
                roots = []
                for row in prediction["training"]["ranked"][0]:
                    factors = row.get("sl01_features") or {}
                    offset = row.get("sl01_offset")
                    if offset is not None:
                        roots.append(LocalChoice(row["candidate_id"], factors, any(
                            projection_match(graph, row["graph"], fold, normalize_operator) for graph in refs), offset))
                extras = {"events": events, "root": nll(roots, base)}
                other_supervision["exact_missing_cases_with_graph_comparator"] += 1
                for arm, scores in (("events", events), ("root", [extras["root"]])):
                    other_supervision[arm + "/nonzero"] += any(
                        abs(x) > 1e-12 for score in scores for x in score["gradient"].values())
            if (cohort == "missing" and has_train_signal("local_oracle")
                    and not has_train_signal("wrong_oracle") and restored_equal):
                for k, value in local["local_oracle"]["gradient"].items():
                    if k.startswith('["stage","role",'):
                        gradients[k].append(value)
                gradient_nodes.append(evaluation_nodes["local_oracle"])
                tally["isolated_update_examples"] += 1
            write_line(out, {"id": ident, "cohort": cohort, "safe_for_independent_evaluation": False,
                             "target": asdict(target), "scope": scope, "recorded": recorded,
                             "arms": local, "role_domains": cells, "match_ids": recorded_domain(natural, target),
                             "teacher_preconditions": inserted_pre, "injected": inserted_correct,
                             "wrong_injected": inserted_wrong, "same_sham_restore": restored_equal,
                             "causal": comparison, "controlled": controlled, "other_objectives": extras,
                             "fit_replay_fingerprint": digest(prediction["turns"])})
        opt = SparseAdaGrad(weights=base, prior=base, lr=.12, l2=.04, bound=.6)
        normalizer = max(1., sqrt(len(gradient_nodes)))
        batch = {k: fsum(values) / normalizer for k, values in gradients.items()}
        pre_opt = opt.snapshot()
        changed = opt.update(batch) if batch else []
        after_opt = opt.snapshot()
    after_weights = {**checkpoint, "role_weights": {**weights["role_weights"], **{k: new for k, _, new in changed}}}
    temporary = p.output / "isolated-role-checkpoint.private.json"
    dump(temporary, after_weights)
    dump(p.output / "optimizer-step.private.json", {"before": pre_opt, "after": after_opt, "gradient": batch,
                                                "changes": changed, "normalizer": normalizer})
    opt_input = trace.obj("optimizer_checkpoint", pre_opt, scope_id="optimization", origin="probe",
                          ref={"version": pre_opt["version"]})
    gradient = trace.obj("batch_gradient", batch, scope_id="optimization", origin="probe")
    trace.event("sum_normalize_role_gradient", [fit_index, *gradient_nodes], [gradient],
                code=code_ref(main), scope_id="optimization", details={"normalizer": normalizer})
    opt_output = trace.obj("optimizer_checkpoint", after_opt, scope_id="optimization", origin="probe",
                           ref={"version": after_opt["version"], "checkpoint_sha256": file_sha(temporary)})
    trace.event("sparse_ada_grad", [gradient, opt_input], [opt_output], code=code_ref(SparseAdaGrad.update),
                scope_id="optimization", relation="updated_by", details={"updates": len(changed), "lr": .12,
                                                                          "bound": .6, "l2": .04})
    post, receipt_post = student_replay(tune_requests, "tune-regenerated", temporary)
    transfer = Counter()
    for ident, (source, split, cohort, target, _, _) in wanted.items():
        if split != "tune":
            continue
        prior = actual_tune[ident]
        later = post[ident]
        transfer["cases"] += 1
        old_domains, new_domains = target_rows(prior, target), target_rows(later, target)
        if not old_domains or not new_domains:
            transfer["absent_anchor_layout_either_arm"] += 1
        old_gold = any(all(exact_roles(row, target).values()) for row in old_domains)
        new_gold = any(all(exact_roles(row, target).values()) for row in new_domains)
        transfer["role_gold_baseline"] += old_gold
        transfer["role_gold_updated"] += new_gold
        transfer["role_gold_gains"] += bool(new_gold and not old_gold)
        transfer["role_gold_losses"] += bool(old_gold and not new_gold)
        a, = prior["turns"]
        b, = later["turns"]
        transfer["retained_order_changed"] += a["retained"] != b["retained"]
        transfer["top1_changed"] += a["top1"] != b["top1"]
        transfer["generated_changed"] += a["generated"] != b["generated"]
        transfer["decision_changed"] += a["decision"] != b["decision"]
    regen = trace.obj("independent_process_prediction", receipt_post, scope_id="optimization", origin="raw_replay",
                      ref={"inputs_sha256": file_sha(tune_requests), "predictions_sha256": receipt_post["prediction_sha256"]})
    trace.event("regenerate_unforced_tune_inputs", [opt_output], [regen], code=code_ref(student_replay),
                scope_id="optimization", details=dict(transfer))
    private_trace = p.output / "LEARNING_TRACE.private.json.gz"
    with gzip.open(private_trace, "wt", encoding="utf8", compresslevel=3) as out:
        json.dump(trace.snapshot(), out, ensure_ascii=False, allow_nan=False)
    result = {"task": "FDA-02", "status": "TEACHER_FORCING_DIAGNOSTIC", "sample": selection,
              "funnel": funnel, "causal_assessments": resolutions, "causal_v2_levels": causal_levels,
              "other_objectives": other_supervision, "separate_label_free_replays": True,
              "training_corpus_custody_sha256": file_sha(corpus / "TRAINING_CUSTODY.json"),
              "fit_case_evidence_sha256": file_sha(per_case), "trace_evidence_sha256": file_sha(private_trace),
              "update": {"examples": len(gradient_nodes), "changed_keys": len(changed), "normalizer": normalizer,
                         "optimizer_before_sha256": pre_opt["sha256"], "optimizer_after_sha256": after_opt["sha256"],
                         "temporary_checkpoint_sha256": file_sha(temporary), "original_checkpoint_sha256": file_sha(weights_path)},
              "heldout_regenerated": transfer, "fit_natural_receipt": receipts_fit,
              "tune_before_receipt": receipts_tune, "tune_after_receipt": receipt_post,
              "trace_validation": trace.validate(), "socket_attempts": dict(attempted),
              "seconds": perf_counter() - start,
              "scope": "Finite overt-role supervision; controlled oracle sees reference only in diagnostic process."}
    dump(p.output / "LEARNABILITY_FUNNEL.json", result)
    print(json.dumps({"sample": selection, "funnel": funnel, "update": result["update"],
                      "heldout": transfer, "validation": result["trace_validation"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
