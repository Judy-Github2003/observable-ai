"""Build audited SC01 Grammar/Def records plus local source syntax candidates.

Only authored records and aggregate source counts go into public deliverables.
Codex, 2026-12-01.
"""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FOUNDATION = ROOT.with_name("semantic-foundation-01")
sys.path[:0] = [str(ROOT), str(FOUNDATION)]

from sfo.catalogue import compile_historical
from sfo.aes import EvidenceLedger
from sfo.aes import digest as canonical_digest
from sfo.runtime_lexicon import LexicalClasses
from sco.grammar import EVIDENCE, PROFILE, compile_grammar, install_lexical
from sco.runtime import Student, publish


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def public_row(rule, release, outcomes, input_hash):
    identity = rule["grammar_id"]
    prior = rule["origin"] == "SF01"
    return {"grammar_id": identity, "version": rule["version"], "language_profile": rule["language_profile"],
            "family": rule["family"], "theory_views": [{"framework": "OA-GE03-Typed-Construction"}],
            "form": {"root": rule["lhs"], "ordered_categories": rule["slots"]},
            "meaning": {"contract": rule.get("meaning", "SEMANTIC-FOUNDATION-01 inherited contract"),
                        "composition_parameters": rule["params"], "effect": "READ_ONLY"},
            "constraints": {"typed_daughters": rule.get("typed", {}), "output": rule.get("output", {}),
                            "allowed_effects": rule["effects"],
                            "scope": "Bounded Mandarin; ambiguity stays explicit when no unique preferred reading",
                            "does_not_match_named_list_item": True},
            "semantic_slots": [{"slot": index, "category": category,
                                "constraint": rule.get("typed", {}).get(index, {})}
                               for index, category in enumerate(rule["slots"])],
            "def_refs": [rule["def_id"]],
            "examples": [{"text": text, "origin": "SYNTHETIC", "outcome": outcomes.get(identity, {}).get("positive")}
                         for text in rule.get("examples", ())],
            "counterexamples": [{"text": text, "origin": "SYNTHETIC", "outcome": outcomes.get(identity, {}).get("negative")}
                                for text in rule.get("counterexamples", ())],
            "source_lineage": [{"source_id": "OA-SF01" if prior else "OA-SC01",
                                "source_version": "1.0.0",
                                "native_record_id": identity, "sha256": input_hash,
                                "transform_version": "oa-sc01/grammar-production/1.0.0",
                                "license_ref": "Project research source",
                                "redistribution": "PUBLIC_AUTHORED_ONLY"}],
            "content_origin": "PROJECT_NATIVE" if prior else "TEACHER_CURATED",
            "status": "COMPILED",
            "evidence_ids": rule["evidence_ids"], "release_id": release}


def audit_release(release):
    chart = release.chart
    lexicon = LexicalClasses(chart)
    invocations = None

    def invoke(ref, _method, children, params):
        try:
            return invocations.call(ref, "run", children, params)
        except release.memory.Declined as error:
            raise chart.Reject(str(error)) from error

    rules = compile_grammar(chart, release.selected_entries, release.defs, invoke=invoke)

    def run(text, gid, ref):
        nonlocal invocations
        invocations = release.memory.Invocation(release.native)
        row = chart.parse(text, chain(lexicon.lattice(text), install_lexical(chart, text)), rules,
                          roots=("S", "R", "NP", "VP", "MORPH"))
        ancestry = set(row["trace"][-1]["best_ancestry"])
        grammar = [event for event in row["trace"] if event["event"] == "construction_applied"
                   and event["construction_id"] == gid and event["node"] in ancestry]
        trace = invocations.trace
        relevant = [event for event in trace if event["kind"] == "method_result" and
                    trace[event["started_at"]]["target"] == ref]
        value = (row["semantic_ir"] or {}).get("data", {})
        return {"status": row["status"], "selected": bool(grammar), "output_kind": value.get("kind"),
                "native_def_returned": bool(relevant),
                "native_result_digest": sha256(json.dumps(relevant, sort_keys=True).encode()).hexdigest(),
                "proof_sha256": sha256(json.dumps(grammar, sort_keys=True).encode()).hexdigest()}

    report = {}
    for rule in release.selected_entries:
        if rule["origin"] != "SC01":
            continue
        gid = rule["grammar_id"]
        ref = rule["def_id"]
        good = run(rule["examples"][0], gid, ref)
        bad = run(rule["counterexamples"][0], gid, ref)
        passed = good["status"] == "OK" and good["selected"] and good["native_def_returned"] and not bad["selected"]
        report[gid] = {"positive": good, "negative": bad, "passed": passed, "def_id": ref}
    return report


def def_contracts(grammar, outcomes):
    defs = {}
    for rule in grammar:
        ref = rule["def_id"]
        entry = defs.setdefault(ref, {"def_id": ref, "version": rule["version"], "input_signature": [],
                                     "output_signature": {"result": "typed GE03 semantic value", "root_categories": []},
                                     "preconditions": ["Match one registered, feature-compatible ordered daughter pattern.",
                                                       "Reject operands outside the operator's semantic domain."],
                                     "postconditions": ["Return a new typed semantic value and retain operand evidence.",
                                                        "Never authorize world state changes or external service calls."],
                                     "implementation_ref": ("sfo.runtime_semantics." if ref.startswith("OA:SF01")
                                                            else "sco.semantic_defs.") + rule["operation"],
                                     "failure_states": ["TYPE_OR_FEATURE_MISMATCH", "SEMANTIC_CONSTRAINT_REJECTION"],
                                     "evidence_ids": [], "dependencies": [], "tests": [],
                                     "deterministic": True, "state_effects": ["READ_ONLY"],
                                     "versioning_policy": "Immutable EM01 Release fingerprint; revoke or restore by Def ID."})
        signature = {"positional_categories": rule["slots"], "parameters": rule["params"],
                     "matched_by": rule["grammar_id"]}
        entry["input_signature"].append(signature)
        entry["output_signature"]["root_categories"].append(rule["lhs"])
        entry["evidence_ids"] += rule["evidence_ids"]
        if rule["grammar_id"] in outcomes:
            entry["tests"].append("BATCH-GRAM-0001:" + rule["grammar_id"])
    for record in defs.values():
        for label in ("evidence_ids", "tests"):
            record[label] = sorted(set(record[label]))
        output = record["output_signature"]
        output["root_categories"] = sorted(set(output["root_categories"]))
    return sorted(defs.values(), key=lambda item: item["def_id"])


def replay_foundation_positives(release):
    path = FOUNDATION / "evidence" / "TEACHER_DEV_CONTROL.json"
    cases = read(path)["observations"]
    outputs = []
    for case in cases:
        result = {"grammar_id": case["grammar_id"]}
        for mode in ("positive", "contrast"):
            original = case[mode]
            session = Student(release)
            for turn in original["context"]:
                session.analyze(turn)
            row = session.analyze(original["text"])
            trace = row["trace"]
            used = trace["grammar_ids_used"]
            result[mode] = {"prior_status": original["status"], "status": row["status"],
                            "target_selected": case["grammar_id"] in used,
                            "prior_target_selected": original["rule_on_selected_path"],
                            "runtime_model_calls": row["model_calls"], "selected_grammar_ids": used,
                            "trace_sha256": trace["trace_sha256"], "reason": trace["reason"]}
        outputs.append(result)
    return {"artifact_sha256": sha256(path.read_bytes()).hexdigest(), "release": release.identity, "cases": len(outputs),
            "legacy_positive_status_match": sum(case["positive"]["status"] == case["positive"]["prior_status"]
                                                for case in outputs),
            "legacy_negative_status_match": sum(case["contrast"]["status"] == case["contrast"]["prior_status"]
                                                for case in outputs),
            "legacy_positive_target_selected": sum(case["positive"]["target_selected"] for case in outputs),
            "legacy_contrast_target_absent": sum(not case["contrast"]["target_selected"] for case in outputs),
            "observations": outputs}


def observe_sources(source, private, output):
    if source is None:
        return {}
    return compile_historical(source, private, output, limit=420)


def record_evidence(grammar, outcomes, code_sha, audit_sha):
    legacy = read(FOUNDATION / "evidence_registry.json")["policy"]["sources"]
    source = {**legacy[0], "source_id": "OA-SC01", "version": "1.0.0",
              "title": "SC01 authored construction and Def contracts",
              "language_profiles": [PROFILE], "annotation_scheme": "OA-SC01 GE03",
              "known_limitations": ["Author and development controls are correlated."],
              "official_url": "https://github.com/Judy-Github2003/observable-ai/tree/research/semantic-content-01",
              "files": [{"path": "sco/grammar.py", "sha256": code_sha},
                        {"path": "evidence/BATCH-GRAM-0001-INVOCATION.json", "sha256": audit_sha}]}
    ledger = EvidenceLedger([source], {"Codex": {"group": "OA-SC01-Codex",
                    "record_kinds": ["TEACHER_CURATED", "STUDENT_EXECUTION"]}})

    def register(identity, kind, claim, checksum, observed):
        record = {"evidence_id": identity, "evidence_kind": kind,
                  "status": "TEACHER_CURATED" if kind == "TEACHER_CURATED" else "HYPOTHESIS",
                  "claim_id": claim, "created_by": "Codex", "created_at": "2026-12-01",
                  "source_refs": [{"source_id": "OA-SC01", "version": "1.0.0", "record_id": claim,
                                   "file_sha256": checksum}],
                  "scope": {"domain": "research construction production", "language_profile": PROFILE,
                            "annotation_scheme": "OA-SC01 GE03"},
                  "independence": {"reviewer_type": "project author",
                                   "correlation_risks": ["Shared author and development controls"]},
                  "output_sha256": canonical_digest(observed)}
        ledger.register(record, actor="Codex", reason="Authored or observed in native development controls",
                        affected_items=[claim])

    for rule in grammar:
        if rule["origin"] != "SC01":
            continue
        claim = rule["grammar_id"]
        for identity in rule["evidence_ids"]:
            register(identity, "TEACHER_CURATED", claim, code_sha, rule)
        register(claim + ":native-execution", "STUDENT_EXECUTION", claim, audit_sha, outcomes[claim])
    for marker in ("function-word", "numeric-composition"):
        register(EVIDENCE + marker, "TEACHER_CURATED", "SC01:" + marker, code_sha, marker)
    return ledger.snapshot()


def main():
    parser = argparse.ArgumentParser()
    for name in ("native", "em01", "out", "private"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--ud-train", type=Path)
    parser.add_argument("--student-release", type=Path)
    options = parser.parse_args()
    release = publish(options.native, options.em01, options.student_release, profile="first")
    outcomes = audit_release(release)
    selected = release.selected_entries
    private = options.private.resolve()
    if private.is_relative_to(ROOT):
        raise ValueError("local authentic observations must stay outside Git")
    if options.ud_train:
        source = observe_sources(options.ud_train, private, options.out / "evidence" / "GRAMMAR_SOURCE_OBSERVATIONS.json")
    else:
        source = {}
    counts = source.get("counts", {})
    code_hash = release.receipt()["code_and_content_hashes"]["grammar.py"]
    records = [public_row(rule, release.identity, outcomes, code_hash) for rule in selected]
    defs = def_contracts(selected, outcomes)
    # Adapter helpers that apply an existing Def to a single regular slot layout
    # remain callable and traced but do not enter the distinct Def count.
    simple_delegates = {"property_clause", "conditional_infix", "nominalize_property", "anchored_position"}
    qualified = [row for row in defs if row["def_id"].split(":")[-1] not in simple_delegates]
    directory = options.out / "evidence"
    grammar_hash = save(directory / "BATCH-GRAM-0001-RECORDS.json", records)
    tests_hash = save(directory / "BATCH-GRAM-0001-INVOCATION.json", outcomes)
    defs_hash = save(directory / "BATCH-DEF-0001-RECORDS.json", defs)
    baseline_hash = save(directory / "BATCH-GRAM-0001-FROZEN-POSITIVE-REPLAY.json",
                         replay_foundation_positives(release))
    ledger = record_evidence(selected, outcomes, code_hash, tests_hash)
    ledger_sha = save(directory / "BATCH-GRAM-0001-AES.json", ledger)
    witnessed_new = sum(row["passed"] for row in outcomes.values())
    witness_defs = {outcome["def_id"] for outcome in outcomes.values() if outcome["passed"]}
    origin = Counter(rule["origin"] for rule in selected)
    source_count = counts.get("selected_source_syntax_candidates", 0)
    gram = {"batch_id": "BATCH-GRAM-0001", "version": "1.0.0", "student_release": release.identity,
            "input_hashes": {"grammar.py": code_hash, "sf01_release": release.parent.receipt["release_id"]},
            "output_hashes": {"grammar_records": grammar_hash, "native_positive_contrasts": tests_hash,
                              "aes_ledger": ledger_sha, "prior_grammar_replay": baseline_hash},
            "counts": {"compiled": len(selected), "new_contracts": origin["SC01"], "inherited_contracts": origin["SF01"],
                       "new_contracts_selected_in_authored_positive": witnessed_new,
                       "rejected_or_unproven_authored_positives": len(outcomes) - witnessed_new,
                       "source_observational_syntax_candidates": source_count,
                       "teacher_positive_and_contrast_with_explicit_semantic_contract": witnessed_new},
            "source_io": "source-native witness records and projection catalogue are local only",
            "notes": "Compiled totals include inherited rules; native trace-positive authored controls are development evidence."}
    defin = {"batch_id": "BATCH-DEF-0001", "version": "1.0.0", "student_release": release.identity,
            "input_hashes": {"semantic_defs.py": release.receipt()["code_and_content_hashes"]["semantic_defs.py"]},
            "output_hashes": {"def_records": defs_hash, "native_positive_contrasts": tests_hash},
            "counts": {"registered_unique_operation_ids": len(defs), "distinct_reusable_operations": len(qualified),
                       "layout_delegates_excluded": len(simple_delegates),
                       "distinct_new_reusable_operations": sum(d["def_id"].startswith("OA:SC01") for d in qualified),
                       "distinct_reusable_operations_witnessed_in_new_controls":
                           sum(d["def_id"] in witness_defs for d in qualified)},
            "unscored": "Inherited-only functions use prior frozen tests and current regression."}
    save(options.out / "grammar_manifest.json", gram)
    save(options.out / "def_manifest.json", defin)
    print(json.dumps({"grammar": gram["counts"], "defs": defin["counts"], "release": release.identity}, ensure_ascii=False))


if __name__ == "__main__":
    main()

