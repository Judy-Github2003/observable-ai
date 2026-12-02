"""Codex, 2026-12-02. Collect public aggregates after the runtime freeze."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import copyfile


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def records(path):
    open_stream = gzip.open if path.suffix == ".gz" else open
    with open_stream(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def collect_score(path):
    value = load(path)
    return {
        "score_receipt_sha256": digest(path),
        "cases": value["cases"],
        "mode": value["mode"],
        "reference_sha256": value["reference_sha256"],
        "comparator_sha256": value["score_frozen_sha256"],
        "case_output_sha256": value["case_output_sha256"],
        "arms": {
            key: {"totals": arm["totals"], "strata": arm["strata"]}
            for key, arm in value["arms"].items()
        },
        "paired_against_stock": value["pairs_against_first"],
        "descriptive_matched_acceptance": value["descriptive_matched_acceptance_by_top_score"],
    }


def legacy_challenge(shards, index):
    old_ids = {row["old_case_id_sha256"] for row in load(index)["observations"]}
    assert len(old_ids) == 17
    counts = defaultdict(Counter)
    for row in records(shards):
        if sha256(row["id"].encode()).hexdigest() in old_ids:
            counts[row["arm"]].update(row["score"])
    assert all(count["graph_N"] == 17 for count in counts.values()) and len(counts) == 2
    return {"index_sha256": digest(index), "arms": dict(counts)}


def sealed_failure_boundary(final):
    scores = defaultdict(dict)
    for row in records(final / "SEALED_SCORE.private.jsonl"):
        scores[row["arm"]][row["id"]] = row["score"]
    output = {}
    for arm, prefix in (("stock", "sealed-stock-"), ("E3", "sealed-ABCD-")):
        graph = Counter()
        qa = Counter()
        flags = Counter()
        seen = set()
        for shard in sorted(final.glob(prefix + "*.jsonl.gz")):
            for row in records(shard):
                case = row["id"]
                assert case not in seen
                seen.add(case)
                score = scores[arm][case]
                turn = row["turns"][-1]
                if score.get("graph_N"):
                    graph["cases"] += 1
                    graph["any_generated_graph"] += bool(turn["generated"])
                    graph["any_retained_graph"] += bool(turn["retained"])
                    graph["no_correct_root_and_no_generated_graph"] += not (
                        score["correct_generated"] or turn["generated"]
                    )
                    graph["no_correct_root_despite_other_generated_graph"] += (
                        not score["correct_generated"] and bool(turn["generated"])
                    )
                    graph["correct_root_generated"] += score["correct_generated"]
                    flags[turn["status"]] += 1
                if score.get("question_positive_N"):
                    qa["cases"] += 1
                    qa["query_retrieval_observed"] += bool(score.get("question_retrieval_observed"))
                    qa["retrieval_without_correct_answer"] += bool(
                        score.get("question_retrieval_observed") and not score.get("correct_positive")
                    )
        assert seen == scores[arm].keys()
        output[arm] = {"graph_boundary": graph, "graph_statuses": flags, "answerable_final_turn": qa}
    return {
        "method": "Separate grader read of already frozen outputs. No new prediction or training.",
        "limit": "No generated graph is an observational bound. Causal factors require replay on development data.",
        "results": output,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--public", required=True, type=Path)
    args = parser.parse_args()
    private = args.build / "private"
    final = private / "final-replays"
    path = args.public
    stage_totals = Counter()
    paired_receipts = []
    for receipt in sorted(final.glob("FDA1242-ABCD-*.receipt.json")):
        row = load(receipt)
        assert row["paired"] and not row["socket_attempts"]
        stage_totals.update({key: row[key] for key in ("cases", "turns", "inconsistent")})
        paired_receipts.append({
            "name": receipt.name,
            "sha256": digest(receipt),
            "prediction_sha256": row["prediction_sha256"],
            "trace_capture_dropped": row["trace_capture_dropped"],
        })
    assert stage_totals == {"cases": 1242, "turns": 1834, "inconsistent": 0}
    doc = {
        "status": "REVIEW_FAILED",
        "source_census": load(path / "BASELINE_RECEIPT.json")["FDA_private_index_count"],
        "historical_e0_diagnosis": "evidence/EXPOSED_FAILURE_DIAGNOSIS.json",
        "frozen_scores": {
            key: collect_score(final / f"{source}_SCORE.json")
            for key, source in (
                ("independent", "SEALED"), ("fda_historical", "FDA1242"),
                ("ss02_historical", "SS02"), ("challenge_historical", "CHALLENGE600"),
            )
        },
        "legacy_17_challenge_subset": legacy_challenge(
            final / "CHALLENGE600_SCORE.private.jsonl",
            args.build / "worktree/research/semantic-solver-02/evidence/LEGACY17_FROZEN_A7.json",
        ),
        "historical_observation_equality": {
            "totals": stage_totals,
            "modes": ["off", "counters", "full"],
            "field_scope": "Functional outputs, candidate order, state and work budget; exclude timing and diagnostics.",
            "trace_counts_may_be_capped": True,
            "receipts": paired_receipts,
        },
        "independent_postfreeze_boundary": sealed_failure_boundary(final),
        "commitment_pressure": load(private / "d/ABCD_final_metrics.json"),
        "custody": {
            "primary": "build/semantic-learning-02/private/final-replays/",
            "sealed_inputs_and_references": "build/semantic-learning-02/private/release-E3/",
            "older_fda_source": "build/failure-diagnosis-01/private/CAUSE_EVIDENCE.jsonl",
        },
    }
    save(path / "FDA_CENSUS.json", doc)
    save(path / "evidence/PERFORMANCE.json", {
        arm: {"data": load(final / f"PERFORMANCE_{arm}.json"),
              "private_receipt_sha256": digest(final / f"PERFORMANCE_{arm}.json")}
        for arm in ("stock", "ABCD")
    })
    budget_score = private / "weight-comparison/BUDGET_ABLATION.json"
    budget = collect_score(budget_score)
    budget["run_cost"] = {
        arm: [
            {key: receipt[key] for key in ("budget", "cases", "turns", "timing", "input_sha256",
                                        "prediction_sha256", "parameters_file_sha256")}
            for receipt in value["replay_receipts"]
        ]
        for arm, value in load(budget_score)["arms"].items()
    }
    budget["scope"] = "Exposed KVA panel. Frozen stock and untrained ABCD. Same input, source pins and route."
    save(path / "evidence/BUDGET_ABLATION.json", budget)
    copyfile(private / "release-E3/RELEASE_MANIFEST.json", path / "RELEASE_MANIFEST.json")
    print(json.dumps(doc["independent_postfreeze_boundary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
