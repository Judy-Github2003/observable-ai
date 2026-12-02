"""Codex, 2026-12-02. Run isolated optional-source layout alternatives through the frozen role binder."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.learning import content_id, exact_source_theme_conflicts, vector_norm
from learning_census import rows, sha
from learning_study import Research, emit, lines


@contextmanager
def optional_layout(engine, target, mode, interventions, occurrence=None):
    """Vary only one registered frame layout in a sandboxed engine."""
    class ScopedRoleAlternative:
        def _solve_roles(self, frame, domains, construction, polarity, anchor):
            identity = {"predicate": frame.key, "anchor": anchor, "construction": construction,
                        "route": self.route, "lane": self.lane}
            if not target.selects(identity):
                return super()._solve_roles(frame, domains, construction, polarity, anchor)
            eligible = [index for index in domains if frame.roles[index].name == "source" and frame.roles[index].optional]
            # Bind the intervention to the exact pre-call fingerprint and
            # ordinal. Other valid layouts for this anchor coexist.
            key = content_id({slot: [(row.span, row.nominal.graph, row.nominal.evidence,
                                     row.nominal.score, row.nominal.certain) for row in options]
                              for slot, options in domains.items()})
            ordinal = sum(item["raw_domain_sha256"] == key for item in interventions)
            selected = (key, ordinal) == occurrence
            entry = {"raw_domain_sha256": key, "ordinal": ordinal, "scope_selected": selected,
                     "mode": mode, "captured_domains": []}
            interventions.append(entry)
            if selected and eligible and "source" not in target.roles:
                index, = eligible
                bound = domains[index]
                if mode == "omit":
                    domains = {slot: choices for slot, choices in domains.items() if slot != index}
                if mode == "wrong_source_boundary":
                    span = target.roles["theme"][1]
                    domains = {**domains, index: tuple(replace(option, span=span) for option in bound)}
                entry.update({"slot": frame.roles[index].name, "before_spans": [item.span for item in bound],
                              "option_count_before": len(bound), "option_count_after": len(domains.get(index, ()))})
            downstream = self.engine._observe_domain

            def capture(value):
                entry["captured_domains"].append(value)
                downstream(value)

            prior = self.engine.__dict__.get("_observe_domain")
            self.engine._observe_domain = capture
            try:
                return super()._solve_roles(frame, domains, construction, polarity, anchor)
            finally:
                if prior is None:
                    del self.engine._observe_domain
                else:
                    self.engine._observe_domain = prior

    original = {item: getattr(engine, item) for item in ("fda_work_type", "recovery_type")}
    try:
        for name, base in original.items():
            setattr(engine, name, type("FDA03ScopedRoleAlternative", (ScopedRoleAlternative, base), {}))
        yield
    finally:
        for name, base in original.items():
            setattr(engine, name, base)


def recreate_target(row):
    from fda2.learning import Target
    target = row["target"]
    return Target(target["predicate"], tuple(target["anchor"]), target["construction"], target["route"],
                  target["lane"], {key: (name, tuple(span)) for key, (name, span) in target["roles"].items()})


def run_case(study, engine, sample):
    from fda.core import RunContext, digest
    from fda2.causal import Trial, assess
    from fda2.learning import exact_roles, force_precondition, objective
    from tools.run_research import replay_case
    key = sample["id"]
    target = recreate_target(sample)
    text = study.inputs[key]
    frame = engine.frame_contract(target.predicate)
    source, = [role for role in frame.roles if role.name == "source"]
    assert source.optional and "source" not in target.roles
    original = sample["role_domains"]["local_oracle"]
    certificate = exact_source_theme_conflicts(original["domains"], exact_roles(original, target)["theme"])
    assert certificate["every_pair_overlaps"]
    held = {"asset_pins": study.manifest["assets_sha256"], "runtime_sha256": study.manifest["runtime_hash"],
            "frozen_weights_sha256": sha(study.weights_path), "target_sha256": content_id(sample["target"]),
            "document_sha256": content_id(text), "teacher_theme_agent_precondition": True,
            "search_budget": 2048, "route": "B", "beam": 16}
    config = SimpleNamespace(cap=16000, run="FDA03-boundary", historical_trace=True, route="b",
                             budget=2048, training_capture=True)
    context = RunContext(digest([text]), study.manifest["candidate_commit"], study.manifest["assets_sha256"], held)
    precondition_domain = sample["role_domains"]["precondition"]
    observed_initial_calls = []
    with force_precondition(engine, target, []), optional_layout(engine, target, "identify", observed_initial_calls):
        replay_case(engine, key, [text], context, config, "full")
    pinned = content_id(precondition_domain)
    eligible_calls = [item for item in observed_initial_calls
                      if any(content_id(domain) == pinned for domain in item["captured_domains"])]
    if not eligible_calls:
        raise ValueError("Historical postfilter scope could not be tied to the actual binder call")
    anchor_call = eligible_calls[0]
    occurrence = anchor_call["raw_domain_sha256"], anchor_call["ordinal"]
    held["target_binder_occurrence"] = occurrence
    results = {}
    for arm, variant in (("baseline", "present"), ("treatment", "omit"), ("sham", "observe-only"),
                         ("restore", "present"), ("negative", "wrong_source_boundary"),
                         ("no_teacher_control", "omit")):
        teacher_witness, scope_calls = [], []
        teacher = (nullcontext() if arm == "no_teacher_control"
                   else force_precondition(engine, target, teacher_witness))
        with teacher, optional_layout(engine, target, variant, scope_calls, occurrence):
            replay, _, payload = replay_case(engine, key, [text], context, config, "full")
        selected = [call for call in scope_calls if call["scope_selected"]]
        if len(selected) > 1:
            raise ValueError("Repeated binder occurrence identity")
        aligned = [row for call in selected for row in call["captured_domains"]
                   if target.selects(row) and target.roles.keys() <= row["domains"].keys()]
        attempts = [objective(row, target, study.base) for row in aligned]
        measurable = [i for i, obj in enumerate(attempts) if obj["status"] == "OK"]
        effect = any(vector_norm(attempts[i]["gradient"]) > 1e-12 for i in measurable)
        results[arm] = {"scope_calls": len(scope_calls), "exact_scope_calls": selected, "teacher": teacher_witness,
                        "candidate_domains": aligned,
                        "loss_attempts": attempts, "gold_in_role_domain": bool(measurable), "gradient_nonzero": effect,
                        "turns_sha256": content_id(replay["turns"]), "dropped": payload["parents"],
                        "other_same_frame_unmeasured_calls": len(scope_calls) - len(selected),
                        "role_layouts_without_source": sum("source" not in row["domains"] for row in aligned)}
    assert results["baseline"]["exact_scope_calls"] and results["treatment"]["exact_scope_calls"]
    assert any(content_id(row) == pinned for row in results["baseline"]["candidate_domains"])
    # Compare the actual domain outcome of the same anchored layout, not a final answer.
    def trial(variant):
        result = results[variant]
        outcome = {key: result[key] for key in ("candidate_domains", "loss_attempts", "turns_sha256", "dropped")}
        return Trial.observed(variant, held, outcome, "FDA03:span:" + content_id([key, variant]),
                              target=result["gold_in_role_domain"], safe=not result["dropped"])
    causal = assess(*(trial(label) for label in ("baseline", "treatment", "sham", "restore", "negative")),
                    cause="CONSTRAINT_OR_TYPE_FAILURE", local=True,
                    definition="A certified exact local role assignment under a teacher-typed overt theme.")
    return {"id": key, "origin": "TEACHER_INJECTED", "finite_oracle_pair_conflict": certificate,
            "contract": {"frame": frame.key, "source_optional": source.optional, "source_labeled": False},
            "target": sample["target"], "actual_replay": results, "causal_scope": causal}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reproduction", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    study = Research(args.build, args.out)
    from sl02.runtime import deny_network, open_engine, verify_environment
    auditor = deny_network()
    inputs = args.reproduction / "LEARNING_CASES.private.jsonl.gz"
    cases = [item for item in rows(inputs) if item["cohort"] == "missing"
             and item["arms"]["local_oracle"]["status"] == "NO_REFERENCE_ASSIGNMENT"]
    assert len(cases) == 5
    data = {key.replace("-", "_"): value for key, value in study.assets.items()}
    frozen, _, _ = verify_environment(study.fda, **{key: value for key, value in data.items() if key != "source_overlay"})
    params = {key: study.checkpoint[key] for key in ("event_weights", "root_weights", "role_weights")}
    with open_engine(frozen, arm="ABCD", **data, **params) as engine:
        completed = [run_case(study, engine, item) for item in cases]
    result = {}
    for arm in completed[0]["actual_replay"]:
        counts = Counter()
        for case in completed:
            outcome = case["actual_replay"][arm]
            counts["case_count"] += 1
            counts["exact_gold_assignments_exist"] += outcome["gold_in_role_domain"]
            counts["nonzero_gradient_cases"] += outcome["gradient_nonzero"]
            counts["incomplete_capture"] += bool(outcome["dropped"])
            counts["case_with_absent_source_domain"] += bool(outcome["role_layouts_without_source"])
        result[arm] = counts
    private = args.out / "SPAN_BOUNDARY_INTERVENTIONS.private.jsonl.gz"
    lines(private, completed)
    evidence = {"cases": len(completed), "observed_exact_pair_conflicts": sum(
                    len(value["finite_oracle_pair_conflict"]["pairs"]) for value in completed),
                "source_clause_cases_optional_unlabeled": len(completed),
                "arms": result, "causal": Counter(case["causal_scope"]["grade"] for case in completed),
                "candidate_custody_sha256": sha(inputs), "private_intervention_sha256": sha(private),
                "network_attempts": auditor, "runtime_sha256": study.manifest["runtime_hash"],
                "scope": "Isolated variants execute frozen E3. The target-aligned theme remains teacher-provided in all five causal arms. Source omission is allowed by the registered frame but is not a revised natural layout."}
    emit(args.out / "LEARNING_BOUNDARIES.json", evidence)
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    main()
