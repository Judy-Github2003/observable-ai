"""Assemble publication-safe aggregate receipts from private paired exams.

Codex, 2026-12-02. Freeze hashes and metric denominators remain public. Raw
prompts, gold, individual predictions and case IDs stay outside publication.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import median

from freeze import file_sha, read_lines
from score import compare, percentile


MODULE = Path(__file__).resolve().parents[1]
GROUPS = {"hold-a": "main_holdout", "hold-b": "main_holdout", "hold-joint": "main_holdout",
          "ext-dev-b-r2": "extended_dev", "ext-hold-b-r2": "extended_holdout"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def no_answers(score):
    return {key: value for key, value in score.items() if key != "ref_projection_exact_by_id"}


def anon_historical(score):
    scores = score["authentic_66"]
    scores["paired_v2_vs_sc02"] = {name: len(ids) for name, ids in scores["paired_v2_vs_sc02"].items()}
    for value in scores.values():
        value.pop("correct_ids", None)
    return score


def build(private):
    output = MODULE / "evidence"
    freeze = load(output / "RELEASE_FREEZE.json")
    split_file = private / "frozen-exam/split_manifest.json"
    if freeze["benchmark_split_sha256"] != file_sha(split_file):
        raise ValueError("release split pin mismatch")
    manifest = load(split_file)
    public_manifest = {key: value for key, value in manifest.items() if key != "raw_files"}
    public_manifest["source_file_hashes"] = {
        path.replace("\\", "/").split("/build/")[-1]: sha for path, sha in manifest["raw_files"].items()
    }
    offsets = load(private / "frozen-overlap-audit.json")
    projection = load(private / "offline-parent-lexical.manifest.json")
    collect, scores = {}, {}
    for run, split in GROUPS.items():
        result = private / run / "output"
        isolation = load(result / "isolation.json")
        if not isolation["namespace_separated"] or isolation["named_model_calls"] or isolation["staged_gold"]:
            raise ValueError("invalid isolation facts")
        files = isolation["staged_inputs_sha256"]
        for source, sha in freeze["files"].items():
            if files["app/" + source] != sha:
                raise ValueError("staged student sources differ from the release freeze")
        checks = {
            "state/release.sqlite": projection["database_sha256"],
            "state/source_contracts.sqlite": freeze["source_overlay"]["sha256"],
            "inputs/questions.json": manifest["groups"][split]["input_sha256"],
        }
        if any(files[key] != sha for key, sha in checks.items()):
            raise ValueError("guest inputs or compiled semantic assets differ")
        raw = load(private / (run + ".scores.json"))
        checked = load(private / (run + ".strict.scores.json"))
        scores[run] = checked["ref_projection_exact_by_id"]
        audit = offsets["splits"][split]
        latencies = []
        statuses = Counter()
        for row in read_lines(result / "answers.jsonl"):
            for turn in row["turns"]:
                latencies.append(turn["elapsed_ms"])
                statuses[turn["status"]] += 1
        collect[run] = {
            "release_id": freeze["release_id"], "original_scoring": no_answers(raw),
            "projection_and_overlap_corrected": no_answers(checked),
            "strict_fully_novel_units": len(set(audit["allowed_ids"]) - audit["matched_turn_indices"].keys()),
            "strict_novel_native_sessions": checked["groups"].get("dialogue_sessions:native_dialogue", {}).get(
                "strict_novel_sessions", 0),
            "isolated": isolation, "timing_ms": {"samples": len(latencies), "p50": median(latencies),
                                                  "p95": percentile(latencies, 95)},
            "statuses": dict(statuses),
        }
    report = {
        "version": "2.0", "release_id": freeze["release_id"], "benchmark_manifest": public_manifest,
        "offline_parent_projection": projection, "frozen_runs": collect,
        "prefreeze_development_trials": {k: no_answers(load(private / (k + ".scores.json")))
                                         for k in ("dev-r2-a", "dev-r2-b", "dev-r2-joint", "dev-ablate")},
        "development_trials_scope": "Pre-freeze diagnostics, not part of the frozen holdout",
        "paired_main_full_projection": {
            f"{first}_vs_{second}": compare(scores[first], scores[second])
            for first, second in (("hold-a", "hold-b"), ("hold-a", "hold-joint"), ("hold-b", "hold-joint"))
        },
        "historical_269_turn_replay": anon_historical(load(private / "history-b.final.scores.json")),
        "historical_isolation": load(private / "history-b/output/isolation.json"),
        "lexical_known_target_diagnostic": load(private / "lexical_diagnostics.json"),
        "failures_and_recovery": ["Two large native extensions initially failed in concurrent in-memory "
            "WSL stdin transfer before runtime (tar could not read stream). Disk-backed binary transfer "
            "to fresh run directories recovered. Frozen code and question/Gold files were unchanged.",
            "SC02 overlap audit rechecked frozen split using semantic_payload. One main dev unit removed "
            "and mixed dialogue prefixes distinguished from strict clean sessions. Existing inputs stay frozen.",
            "Re-evaluation canonicalized directed sequence to before for the reference tested family. Native "
            "DocFEE event identifiers were aligned to actual teacher frame keys. Original scores retained."],
        "limits": ["Authored graph projections omit unscored properties such as lexical type and some aspect, "
                   "native labels are source-specific partial gold.",
                   "Final labels and student inputs are separate; the host holdout is not cryptographically "
                   "sealed from its operators.",
                   "No independent natural-corpus full graph gold. MCL-WiC bilingual task, OOV "
                   "MiCLS and RiSAWOZ independent native scores were not part of this matrix.",
                   "Historical project and old dialogue statuses are retained but the V2-to-old 66 field "
                   "projection alone is directly comparable across legacy semantic formats."],
    }
    write(output / "EXACT_CONTEXT_CONTROL.json", load(private / "exact_control.json"))
    write(output / "BENCHMARK_EXECUTION.json", report)
    return {run: {"strict_units": v["strict_fully_novel_units"], "timing_ms": v["timing_ms"]}
            for run, v in collect.items()}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.private.resolve()), ensure_ascii=False))
