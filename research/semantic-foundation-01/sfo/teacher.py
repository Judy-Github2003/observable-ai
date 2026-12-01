"""Codex, 2026-12-01: offline candidate validation and provenance receipts."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from .aes import EvidenceLedger, digest, file_digest
from .catalogue import CREATED_AT, write_json
from . import runtime_rules, teacher_annotations as annotations


VERSION = "oa-offline-teacher/1.0.0"
SOURCE_ID = "OA-SF01-CODEX"
ACTOR = "Codex"
TEACHER_PREFIX = "OA:SF01:TEACHER:"
RULE_PREFIX = "OA:SF01:G:"
RUNTIME_OBSERVATION = "OA-SF01-EXPLICIT-STUDENT"
RUNTIME_AUDIT_PATH = "evidence/TEACHER_DEV_CONTROL.json"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATHS = ("sfo/runtime_rules.py", "sfo/runtime_lexicon.py", "sfo/teacher_annotations.py")


def project_source(root, brief_sha, audit_path):
    # Authored content and a task brief identify this batch. Repository rights still apply.
    files = [{"path": name, "sha256": file_digest(root / name),
              "bytes": (root / name).stat().st_size} for name in SOURCE_PATHS]
    files += [{"path": "taskpack/CODEX_PROMPT.md", "sha256": brief_sha}]
    if audit_path:
        files += [{"path": RUNTIME_AUDIT_PATH, "sha256": file_digest(audit_path),
                   "bytes": audit_path.stat().st_size}]
    return {
        "source_id": SOURCE_ID, "version": VERSION,
        "source_type": "SYNTHETIC_GENERATOR",
        "title": "SEMANTIC-FOUNDATION-01 Codex-authored experimental grammar",
        "authors": ["Codex"], "organization": "Observable AI / ARLS",
        "official_url": "https://github.com/Judy-Github2003/observable-ai/tree/research/semantic-foundation-01",
        "retrieved_at": CREATED_AT,
        "language_profiles": [runtime_rules.PROFILE],
        "annotation_units": ["experimental grammar declaration", "constructed validation cases"],
        "annotation_scheme": "OA-SF01 research Grammar 1.0",
        "known_limitations": ["Author, implementation and curated examples are correlated.",
                              "Authoritative linguistic and independent adjudication pending."],
        "rights": {
            "code_license": None, "raw_data_license": None, "annotation_license": None,
            "model_license": None, "access_agreement": "Project-authorized offline development",
            "redistribution_raw": "Project-authored cases in this source tree",
            "redistribution_derived": "Review artifacts retained under project terms",
        },
        "quality_profile": {
            "provenance": "Project source files and exact task brief checksums",
            "authority": "Project teacher, no upstream adjudication authority",
            "guideline_clarity": "Experimental typed DSL and operation-level scope",
            "annotator_independence": "Same project author",
            "agreement": "UNKNOWN",
            "adjudication": "Independent review pending",
            "coverage": "Simplified Mandarin in a controlled written trial",
            "reproducibility": "Frozen source files, task brief checksum and deterministic build code",
            "source_independence": "Shares author with Grammar DSL and controls",
            "representativeness": "Constructed cases and scoped rules",
            "version_stability": "Versioned experimental source record",
            "license_certainty": "Project-authored artifacts; no third-party corpus content",
        },
        "retrieval_status": "LOCAL_EXISTING",
        "files": files,
    }


def evidence(kind, identity, claim, source_refs, *, prompt_sha, output_sha):
    initial = {"TEACHER_CURATED": "TEACHER_CURATED", "SYNTHETIC": "SYNTHETIC",
               "FORMAL_VALIDATION": "HYPOTHESIS", "MODEL_PROPOSAL": "MODEL_PROPOSED",
               "STUDENT_EXECUTION": "HYPOTHESIS"}[kind]
    return {
        "evidence_id": identity, "evidence_kind": kind, "status": initial,
        "claim_id": claim, "source_refs": source_refs,
        "independence": {"reviewer_type": "project author",
                         "correlation_risks": ["Same project author as candidate and engineered controls"]},
        "scope": {"language_profile": runtime_rules.PROFILE, "domain": "research prototype",
                  "annotation_scheme": "OA-SF01 research Grammar 1.0"},
        "created_by": ACTOR, "created_at": CREATED_AT,
        "prompt_sha256": prompt_sha, "model_id": None, "output_sha256": output_sha,
    }


def reference(name, record_id, hashes):
    return {"source_id": SOURCE_ID, "version": VERSION, "record_id": record_id,
            "file_sha256": hashes[name]}


def short_name(rule):
    if not re.fullmatch(r"OA:SF01:G:[a-z][a-z0-9-]*", rule["grammar_id"]):
        raise ValueError("invalid grammar identity")
    return rule["grammar_id"].removeprefix(RULE_PREFIX)


def scope(rule):
    operation = rule["operation"]
    return {
        "domain": "child proposition remains separately inspectable"
        if operation in {"attitude", "connect", "prefix", "pivotal", "request"}
        else "local construction",
        "aspect_slot": rule["params"].get("asp"),
        "modality_and_polarity": "preserve selected operator and target",
        "state_effect_authority": "separate commitment and activation checks",
    }


def contrasts(case):
    positive, negative, contrast = case
    if not all(isinstance(field, str) and field.strip() for field in case) or positive == negative:
        raise ValueError("distinct authored positive, counterexample and feature contrast required")
    return {
        "examples": [{"text": positive, "kind": "SYNTHETIC", "test_state": "AUTHOR_INTENT"}],
        "counterexamples": [{"text": negative, "kind": "SYNTHETIC",
                             "intended_check": "reject or distinguish target reading",
                             "test_state": "AUTHOR_INTENT"}],
        "minimal_pairs": [{"positive": positive, "contrast": negative, "feature": contrast,
                           "kind": "AUTHORED_CONTRAST", "independent": False}],
    }


def grammar_entry(rule, *, effects):
    short = short_name(rule)
    case = annotations.CASES.get(short)
    if case is None:
        raise ValueError(f"missing contrast for {short}")
    value_type, description = annotations.OPERATIONS[rule["operation"]]
    theory, reference_url = annotations.THEORY.get(rule["level"], ("类型化合成合同", None))
    roles = {"subject": "subject", "obj": "object", "extra": "selected by predicate frame"}
    roles_at = {index: roles[name] for name, index in rule["params"].items()
                if name in roles}
    slots = [{"ordinal": index, "category": category,
              "required": True, "role": roles_at.get(index)}
             for index, category in enumerate(rule["slots"])]
    return {
        "grammar_id": rule["grammar_id"], "version": rule["version"],
        "language_profile": rule["language_profile"], "level": rule["level"],
        "name": short, "aliases": [rule["family"]],
        "theory_views": [{"comparative_note": theory, "reference": reference_url,
                          "status": "THEORY_CROSSWALK"}],
        "form": {"runtime_rule": rule, "register": "modern Mandarin research cohort",
                 "constituents": slots, "contiguity": "adjacent chart constituent spans",
                 "supports_nested_children": True,
                 "omission": rule["params"].get("omitted", False)},
        "meaning": {"composition_contract": description, "target_type": value_type},
        "constraints": {"fixed_slot_order": True, "category_unification": True,
                        "valency_types": "use selected Predicate where present",
                        "ambiguous_readings": "preserve through chart until supported resolution",
                        "role_namespace": "OA-SF01 project predicates"},
        "semantic_slots": slots,
        "composition_operation": {"operator": rule["operation"], "output": value_type,
                                  "failure": ["TYPE_MISMATCH", "UNRESOLVED_BINDING", "NO_PARSE"]},
        "scope_behavior": scope(rule),
        "discourse_conditions": {"local_connection": rule["params"].get("relation")},
        "pragmatic_conditions": {"dialogue_action": rule["operation"]
                                 if rule["lhs"] == "R" else None},
        **contrasts(case),
        "variants": [{"grammar_id": entry["grammar_id"]} for entry in effects if entry != rule],
        "competing_analyses": [{"status": "UNASSESSED",
                               "policy": "An alternate compatible reading remains eligible if the chart supports it."}],
        "limitations": ["This entry declares a prototype reading under the typed release contract.",
                        "Authored controls are dependent and are not upstream gold."],
        "evidence_ids": rule["evidence_ids"] + [f"{rule['grammar_id']}:synthetic"],
        "source_ids": [SOURCE_ID],
        "status": "TEACHER_CURATED",
        "student_mapping": {"class": rule["grammar_id"], "def": rule["operation"],
                            "semantic_ir": value_type,
                            "activation": "VALIDATE_THEN_ACTIVATE",
                            "independent_linguistic_review": "PENDING"},
        "review_history": [{"actor": ACTOR, "operation": "CURATED_FROM_DECLARATION",
                            "independent": False}],
    }


def pending_entry(key, record):
    grammar_id = f"OA:SF01:CANDIDATE:{key}"
    level = record["level"]
    theory, reference_url = annotations.THEORY.get(level, ("类型化合成合同", None))
    return {
        "grammar_id": grammar_id, "version": "1.0.0", "level": level,
        "language_profile": runtime_rules.PROFILE, "name": record["name"],
        "theory_views": [{"comparative_note": theory, "reference": reference_url,
                          "status": "THEORY_CROSSWALK"}],
        "form": {"constituent_hypothesis": record["form"], "register": "modern Mandarin"},
        "meaning": {"hypothesis": record["contrast"]},
        "constraints": {"adjudication_required": record["needed"]},
        "semantic_slots": [{"proposed_role_or_slot": x} for x in record["form"]],
        "scope_behavior": {"status": "UNASSESSED"},
        "composition_operation": None,
        **contrasts((record["positive"], record["negative"], record["contrast"])),
        "limitations": [record["needed"]],
        "evidence_ids": [f"{grammar_id}:synthetic"], "source_ids": [SOURCE_ID],
        "status": "CANDIDATE",
        "student_mapping": {"activation": "REVIEW_REQUIRED"},
        "review_history": [{"actor": ACTOR, "operation": "QUARANTINED_FOR_REVIEW", "independent": False}],
    }


def ingest_model_proposal(payload, source_registry):
    """Quarantine an optional local teacher response envelope without executing its text."""
    provider, proposed = payload["provider"], payload["proposals"]
    if not isinstance(provider, str) or not provider.strip() or not proposed:
        raise ValueError("teacher provider identity and non-empty proposals required")
    registry = {(r["source_id"], r["version"]): r for r in source_registry}
    accepted_ids = set()
    for candidate in proposed:
        if candidate["candidate_id"] in accepted_ids or not candidate["source_refs"]:
            raise ValueError("distinct proposals with claimed source refs required")
        if candidate.get("status") not in (None, "MODEL_PROPOSED"):
            raise ValueError("external teacher cannot set evidential authority")
        for ref in candidate["source_refs"]:
            source = registry.get((ref["source_id"], ref["version"]))
            if not source or not ref["record_id"] or ref["file_sha256"] not in {
                record["sha256"] for record in source.get("files", [])
            }:
                raise ValueError("unresolved source reference in external proposal")
        accepted_ids.add(candidate["candidate_id"])
    return {"provider": provider, "model": payload.get("model"),
            "model_version": payload.get("model_version"),
            "prompt_sha256": payload.get("prompt_sha256"),
            "provided_run_date": payload.get("run_date"),
            "request_configuration": "Keep authorization parameters out of the receipt",
            "status": "MODEL_PROPOSED", "activation": "NEVER_AUTO_ACTIVATE",
            "model_output_sha256": digest(proposed), "candidate_ids": sorted(accepted_ids)}


def bind_execution_observations(audit_path, root, rules, grammars, ledger, hashes, brief_sha):
    payload = json.loads(audit_path.read_text(encoding="utf-8"))
    observed_by_rule = {item["grammar_id"]: item for item in payload["observations"]}
    expected = {rule["grammar_id"] for rule in rules}
    if len(observed_by_rule) != len(payload["observations"]) or set(observed_by_rule) != expected:
        raise ValueError("dev audit does not cover the pinned runtime cohort")
    if payload["checking_code_sha256"] != file_digest(root / "sfo/teacher_audit.py"):
        raise ValueError("dev audit checker is from another revision")
    pins = payload["code_pins"]
    for module in ("runtime.py", "inject.py", "runtime_lexicon.py", "runtime_rules.py", "runtime_semantics.py"):
        code = (root / "sfo" / module).read_bytes().replace(b"\r\n", b"\n")
        if pins[module] != sha256(code).hexdigest():
            raise ValueError("dev audit is from another runtime revision")
    verified_positive_controls = 0
    for row in grammars:
        grammar_id = row["grammar_id"]
        if grammar_id not in observed_by_rule:
            continue
        obs = observed_by_rule[grammar_id]
        for fixture, case in (("positive", row["examples"][0]), ("contrast", row["counterexamples"][0])):
            if obs[fixture]["text"] != case["text"] or obs[fixture]["model_calls"] != 0:
                raise ValueError("contrast audit input or no-model contract mismatch")
        state = ("RESOLVED_AND_CONTRAST" if obs["selected_positive"] and
                 obs["positive"]["status"] == "RESOLVED" and obs["negative_contrast"] else "LIMITED")
        ev_id = f"{grammar_id}:development-execution"
        ev = evidence("STUDENT_EXECUTION", ev_id, grammar_id,
                      [reference(RUNTIME_AUDIT_PATH, grammar_id, hashes)],
                      prompt_sha=brief_sha, output_sha=digest(obs))
        ev["created_by"] = RUNTIME_OBSERVATION
        ev["independence"]["reviewer_type"] = "explicit student replay of dependent controls"
        ledger.register(ev, actor=RUNTIME_OBSERVATION, reason=f"Observed development control: {state}",
                        affected_items=[grammar_id])
        row["evidence_ids"].append(ev_id)
        row["student_mapping"]["selected_development_value_kinds"] = sorted({
            proof["value_kind"] for proof in obs["positive"]["construction_proofs"]
            if proof["selected"] and proof["value_kind"]})
        row["review_history"].append({"actor": RUNTIME_OBSERVATION,
                                      "operation": "DEVELOPMENT_REPLAY", "status": state,
                                      "independent": False})
        verified_positive_controls += state == "RESOLVED_AND_CONTRAST"
    return {"release_id": payload["release_id"], "governance_engine": payload["governance_engine"],
            "authored_rule_pairs": len(observed_by_rule),
            "resolved_positives_with_expected_contrast": verified_positive_controls,
            "sha256": hashes[RUNTIME_AUDIT_PATH]}


def compilation_receipt(rules, grammars, curated, source, hashes, brief_sha, root):
    source_identity = [{"source_id": SOURCE_ID, "version": VERSION,
                        "files": source["files"]}]
    unit_ids = []
    units = []
    grouped = defaultdict(list)
    for rule in rules:
        grouped[rule["operation"]].append(rule)
    for operation, batch in sorted(grouped.items()):
        unit_id = f"OA:SF01:ELU-PROPOSAL:{operation}"
        unit_ids.append(unit_id)
        units.append({
            "unit_id": unit_id, "version": "1.0.0",
            "learning_objective": annotations.OPERATIONS[operation][1],
            "knowledge_refs": [rule["grammar_id"] for rule in batch],
            "source_lineage": [reference("sfo/runtime_rules.py", operation, hashes)],
            "content_origin": "TEACHER_CURATED",
            "checks": [{"kind": "schema and cross-reference", "required": True},
                       {"kind": "typed runtime positive/negative controls", "required": True},
                       {"kind": "source disconnected evaluation", "required": True}],
            "evidence_ids": [TEACHER_PREFIX + operation],
            "activation_policy": "REVIEW_REQUIRED",
            "validation_contract": {"independent_linguistic_review": "PENDING",
                                    "release_gate_owns_activation": True},
        })
    receipt = {
        "version": VERSION, "created_at": CREATED_AT,
        "source_lock": source_identity,
        "teacher": {"provider": "Codex", "model_version": "UNKNOWN",
                    "separate_teacher_api_requests": 0,
                    "request_configuration": "UNKNOWN", "visible_raw_model_response": "UNAVAILABLE",
                    "prompt_template": "Taskpack CODEX_PROMPT.md",
                    "prompt_template_sha256": brief_sha,
                    "reviewable_teacher_output_sha256": digest(grammars)},
        "transformers": {name: file_digest(root / name) for name in
                         ("sfo/aes.py", "sfo/catalogue.py", "sfo/teacher.py") + SOURCE_PATHS},
        "selection": {
            "curated_contracts": len(curated), "pending_hypotheses": len(grammars) - len(curated),
            "distinct_declared_runtime_families": len({rule["family"] for rule in rules}),
            "levels": dict(Counter(record["level"] for record in grammars)),
            "authored_examples_and_controls": sum(len(record["examples"]) + len(record["counterexamples"])
                                                   for record in grammars),
            "formal_checks": ["rule IDs unique", "ids and method references resolve", "paired controls present",
                              "source pins match", "AES snapshot replayed"],
        },
        "independence": {"verdict": "PENDING", "meaning": "Contract checks establish structural consistency.",
                         "reviewable": unit_ids},
        "outputs": {"catalogue_canonical_sha256": digest(grammars),
                    "teaching_unit_proposals_canonical_sha256": digest(units)},
        "release": {"status": "SEPARATE_VALIDATED_EXPERIMENT",
                    "release_gate_owns_activation": True},
    }
    return receipt, units


def build(brief_sha, *, root=PROJECT_ROOT, audit_path=None):
    rules = runtime_rules.entries()
    families = defaultdict(list)
    for rule in rules:
        families[rule["family"]].append(rule)
    if len({rule["grammar_id"] for rule in rules}) != len(rules):
        raise ValueError("duplicate rule identity")
    curated = [grammar_entry(rule, effects=families[rule["family"]]) for rule in rules]
    grammars = curated + [pending_entry(k, row) for k, row in annotations.PENDING_LAYERS.items()]
    source = project_source(root, brief_sha, audit_path)
    hashes = {item["path"]: item["sha256"] for item in source["files"]}
    ledger = EvidenceLedger([source], {ACTOR: {
        "group": "OA-SF01-Codex", "record_kinds": ["TEACHER_CURATED", "SYNTHETIC",
                                                   "FORMAL_VALIDATION", "MODEL_PROPOSAL"],
        "may_review": True, "independent": False,
    }, RUNTIME_OBSERVATION: {
        "group": "OA-SF01-Codex", "record_kinds": ["STUDENT_EXECUTION"],
        "may_review": False, "independent": False,
    }})
    ops = defaultdict(list)
    for rule in rules:
        ops[rule["operation"]].append(rule["grammar_id"])
    ops["lexical"] = ["OA:SF01:CLASS", "OA:SF01:VALENCY"]
    for op, ids in sorted(ops.items()):
        native_path = "sfo/runtime_lexicon.py" if op == "lexical" else "sfo/runtime_rules.py"
        ev = evidence("TEACHER_CURATED", TEACHER_PREFIX + op, TEACHER_PREFIX + op,
                      [reference(native_path, op, hashes)], prompt_sha=brief_sha,
                      output_sha=hashes[native_path])
        ledger.register(ev, actor=ACTOR, reason="Authored explicit executable contract",
                        affected_items=ids)
    for row in grammars:
        grammar_id = row["grammar_id"]
        ev = evidence("SYNTHETIC", f"{grammar_id}:synthetic", grammar_id,
                      [reference("sfo/teacher_annotations.py", grammar_id, hashes)],
                      prompt_sha=brief_sha,
                      output_sha=digest([row["examples"], row["counterexamples"], row["minimal_pairs"]]))
        ledger.register(ev, actor=ACTOR, reason="Authored positive and contrast controls",
                        affected_items=[grammar_id])
    execution = (bind_execution_observations(audit_path, root, rules, curated, ledger, hashes, brief_sha)
                 if audit_path else None)
    frozen = ledger.snapshot()
    known = {ev["evidence_id"] for ev in frozen["records"]}
    for row in grammars:
        if not set(row["evidence_ids"]) <= known:
            raise ValueError("Grammar evidence reference does not resolve")
    EvidenceLedger.replay(frozen, policy_sha256=frozen["policy_sha256"])
    receipt, units = compilation_receipt(rules, grammars, curated, source, hashes, brief_sha, root)
    receipt["outputs"]["evidence_ledger_head"] = frozen["head_sha256"]
    receipt["development_execution_observations"] = execution
    return grammars, frozen, receipt, units


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", type=Path, required=True, help="Extracted taskpack CODEX_PROMPT.md")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--runtime-audit", type=Path)
    parser.add_argument("--model-proposal", type=Path, help="Optional local, authorized teacher response JSON")
    parser.add_argument("--proposal-sources", type=Path, help="JSON array of versioned source records")
    parser.add_argument("--proposal-receipt", type=Path)
    args = parser.parse_args()
    if len({bool(args.model_proposal), bool(args.proposal_sources), bool(args.proposal_receipt)}) > 1:
        parser.error("--model-proposal, --proposal-sources and --proposal-receipt must be used together")
    if args.model_proposal:
        input_hash = file_digest(args.model_proposal)
        source_records = json.loads(args.proposal_sources.read_text(encoding="utf-8"))
        proposal = json.loads(args.model_proposal.read_text(encoding="utf-8"))
        pending = ingest_model_proposal(proposal, source_records)
        pending["received_payload_file_sha256"] = input_hash
        pending["source_registry_sha256"] = file_digest(args.proposal_sources)
        pending["reviewer"] = "PENDING"
        write_json(args.proposal_receipt, pending)
    grammars, frozen, receipt, units = build(file_digest(args.brief), audit_path=args.runtime_audit)
    for path, data in (("grammar_curated.json", grammars), ("evidence_registry.json", frozen),
                       ("evidence/TEACHER_PRODUCTION.json", receipt),
                       ("evidence/TEACHING_UNIT_PROPOSALS.json", units)):
        write_json(args.output_dir / path, data)
    print(json.dumps(receipt["selection"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
