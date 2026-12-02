"""Codex, 2026-12-02. Assemble measured FDA-02 results and keep gate limitations explicit."""
from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copyfile

from study_env import HOME_DIR


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    args = parser.parse_args()
    ev = HOME_DIR / "evidence"
    layout = args.build
    measured = read(ev / "SEMANTIC_HISTORY.json")
    timing = read(ev / "SEMANTIC_PERFORMANCE.json")
    runtime = read(ev / "SEMANTIC_RUNTIME.json")
    isolated = read(ev / "SEMANTIC_OFFLINE.json")
    compiled = read(ev / "KNOWLEDGE_CAUSAL.json")
    trial = read(ev / "LEARNABILITY_FUNNEL.json")
    assert sum(runtime["cases"].values()) == 650 and not runtime["replay_differences"]
    assert measured["case_count"] == 770 and isolated["turns_all_observations"] == 128
    legacy = read(layout / "operations/FROZEN_OFFLINE.json")
    assert legacy["turns"] == 540
    save(ev / "MODE_EQUIVALENCE.json", {
        "status": "PASS_WITH_SCOPE",
        "FDA_1242_light": measured["light_mode_equivalence"],
        "warm_22_four_modes": timing["fixed_warm_22"],
        "kernel_public_four_modes": {
            "all_mode_turns": isolated["turns_all_observations"],
            "pinned_guest_receipt": isolated["receipt"],
        },
        "old_results_targeted": {"sealed": 650, "FDA_strict": 770, "same_functional_projections": True},
        "limitation": "Full vs targeted comparisons are panel-scoped, not global equivalence across all routes.",
    })
    copyfile(ev / "SEMANTIC_PERFORMANCE.json", ev / "PERFORMANCE.json")
    save(ev / "OFFLINE_RUNTIME.json", {"status": "PASS_WITH_SCOPE", "instrumented_fda02": isolated,
                                       "fresh_frozen_e3_control": legacy,
                                       "scope": "Parent 5.35GB DB is audited via immutable Windows replay, not carried into kernel jail."})
    copyfile(layout / "private/B2_stock/NATIVE_FACTORIAL.json", ev / "NATIVE_FACTORIAL_STOCK.json")
    receipt_names = {
        "B1": "KNOWLEDGE_CAUSAL.json", "B2": "NATIVE_FACTORIAL_E3.json", "B3": "COMPOSITION_FACTORIAL.json",
        "B4": "SEMANTIC_B4.json", "B5": "DIALOGUE_FACTORIAL.json", "B6": "LEARNABILITY_FUNNEL.json",
        "B7": "REFERENCE_DIFFICULTY.json", "cross-domain": "CROSS_DOMAIN.json",
    }
    refs = {
        "B1": "private/knowledge/b1-causal/knowledge.private.json.gz",
        "B2": "private/B2_E3.jsonl.gz",
        "B3": "private/B3_composition_v2.jsonl.gz",
        "B4": "private/B4/",
        "B5": "private/B5_factorial_judged.jsonl.gz",
        "B6": "private/learning/final-verified/LEARNING_CASES.private.jsonl.gz",
        "B7": "private/census/capability-v1/",
        "cross-domain": "evidence/CROSS_DOMAIN_TRACES.jsonl",
    }
    scope = {
        "B1": [compiled["fda_v2_activation"]],
        "B2": [read(ev / receipt_names["B2"])["integrity"]],
        "B3": [read(ev / receipt_names["B3"])["counts"]],
        "B4": [{"targeted": 7, "limited_to": "fixed ranking inputs and finite budget/beam changes"}],
        "B5": [read(ev / receipt_names["B5"])["qualifications"]],
        "B6": [trial["causal_v2_levels"]],
        "B7": [{"overlay": "evaluation-only", "historical_scores_changed": 0}],
        "cross-domain": [{"horn": "CAUSAL_END_TO_END", "inventory_dry_run": "CAUSAL_END_TO_END"}],
    }
    with (ev / "CAUSAL_RECEIPTS.jsonl").open("w", encoding="utf8", newline="\n") as sink:
        for group, receipt in receipt_names.items():
            if not (ev / receipt).is_file():
                raise FileNotFoundError(receipt)
            sink.write(json.dumps({"group": group, "aggregate": receipt, "evidence_path": refs[group],
                                   "result_summary": scope[group]}, ensure_ascii=False) + "\n")
    save(ev / "ROUND_LEDGER.json", {
        "task": "FDA-02", "state": "PARTIAL", "baseline": "29045a17034cee7a6878996fe74e2bef7b2b650e",
        "rounds": [
            {"round": "R0", "status": "PASS", "result": "Task and nested ZIP manifests verified, frozen code rehashed, 369 inherited tests rerun.", "evidence": "BASELINE_RECEIPT.json"},
            {"round": "R1", "status": "PASS", "result": "Provenance DAG, occurrence/version/ref checks, bounded scopes, replay and causal controls. First schema check accepted cross-domain traces but rejected structured scope definition on actual E3 trace. Schema now explicitly validates either textual or structured declarations.", "evidence": "CROSS_DOMAIN.json"},
            {"round": "R2", "status": "PARTIAL", "result": "Four real chain witnesses. Legacy release creation and general SQL to final missing.", "evidence": "COVERAGE_MATRIX.json"},
            {"round": "R3", "status": "PARTIAL", "result": "B1–B7 real interventions or scoped evaluator probes. B3 83 blocked alignment cases.", "evidence": "CAUSAL_RECEIPTS.jsonl"},
            {"round": "R4", "status": "PARTIAL", "result": "640 paired diagnostic items and finite local training. Same-example gradients recovered, no transfer observed after isolated update.", "evidence": "LEARNABILITY_FUNNEL.json"},
            {"round": "R5", "status": "PARTIAL", "result": "Publication and ZIP are separately attested. The first clean-extraction attempt failed because embedded Windows Python reported a directory as sys.executable. The package launcher now uses a verified executable on PATH; updated clean replay passed.", "evidence": "GATES.json"},
        ],
    })
    save(ev / "GATES.json", {"final_status": "PARTIAL", "console_lifecycle": "REVIEW after recorded finish",
                            "gates": [
        {"id": "G0", "status": "PASS", "evidence": ["BASELINE_RECEIPT.json", "POST_RUN_INTEGRITY.json"]},
        {"id": "G1", "status": "PARTIAL", "evidence": ["PATH_INVENTORY.csv", "COVERAGE_MATRIX.json"],
         "gaps": ["legacy source production", "per-candidate cache and SQL provenance", "formal and archived alternative routes"]},
        {"id": "G2", "status": "PASS_WITH_SCOPE", "evidence": ["TEST_RESULTS.txt", "CROSS_DOMAIN_TRACES.jsonl"],
         "scope": "Declared schema fields, graph edge/identity/integrity checks and explicit loss of observability."},
        {"id": "G3", "status": "PASS_WITH_SCOPE", "evidence": ["MODE_EQUIVALENCE.json"],
         "scope": "FDA full light cohort and four-mode subpanels. Wider semantic routes untested."},
        {"id": "G4", "status": "PARTIAL", "evidence": ["CAUSAL_RECEIPTS.jsonl", "CROSS_DOMAIN.json"],
         "gaps": ["some historical composition inputs lack licensed exact span/scope conditions", "B1 single attested path, not full sources"]},
        {"id": "G5", "status": "PARTIAL", "evidence": ["CAPABILITY_MATRIX.csv", "LEARNABILITY_FUNNEL.json", "REFERENCE_DIFFICULTY.json"],
         "gaps": ["separate grader and stratified probes; no independent native reference census across domains", "finite teacher-forcing transfer remains unproven"]},
        {"id": "G6", "status": "PASS_WITH_SCOPE", "evidence": ["OFFLINE_RUNTIME.json", "SYNC_RECEIPT.md", "ZIP verification sidecar"],
         "scope": "Kernel exercise runs certified staged assets. The full Windows parent was audited separately."},
    ]})


if __name__ == "__main__":
    main()
