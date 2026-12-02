"""Codex, 2026-12-02. Index exact supervision reachability in preserved E3 inputs and captures."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import gzip
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda2.core import digest
from fda2.knowledge import file_sha


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        yield from map(json.loads, stream)


def cases_in(path):
    index = {}
    for line, row in enumerate(records(path), 1):
        key = row["id"]
        if key in index:
            raise ValueError(f"Duplicate record at line {line} in {path.name}")
        index[key] = line, row
    return index


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    sl = a.build / "semantic-learning-02"
    corpus = sl / "private/corpus-expanded"
    captures = sl / "private/training"
    task = sl / "worktree/research/semantic-learning-02"
    custody = json.loads((corpus / "TRAINING_CUSTODY.json").read_bytes())
    published = json.loads((task / "TRAINING_LEDGER.json").read_bytes())
    release = json.loads((sl / "private/release-E3/RELEASE_MANIFEST.json").read_bytes())
    old_epoch = captures / "epoch4.json"
    case_scores = captures / "epoch4.private-cases.jsonl"
    row_paths = {"input": corpus / "prompts.jsonl", "labels": corpus / "labels.jsonl", "epoch_case": case_scores}
    base_pins = {kind: file_sha(path) for kind, path in row_paths.items()}
    assert base_pins["input"] == custody["prompts_sha256"]
    assert base_pins["labels"] == custody["labels_sha256"]
    exact_epoch = next(row for row in published["rounds"] if row["measured_checkpoint"] == 3)
    assert exact_epoch["measured_epoch_file_sha256"] == file_sha(old_epoch)
    assert exact_epoch["private_case_summary_sha256"] == base_pins["epoch_case"]
    source_index = {kind: cases_in(path) for kind, path in row_paths.items()}
    assert all(members.keys() == source_index["input"].keys() for members in source_index.values())
    out = a.out
    out.mkdir(parents=True, exist_ok=False)
    index_path = out / "SUPERVISION_INDEX.private.jsonl.gz"
    members = set()
    shards = {}
    histograms = defaultdict(Counter)
    expected = json.loads(old_epoch.read_bytes())
    expected_prediction = {row["prediction_sha256"] for row in expected["replays"]}
    with gzip.open(index_path, "xt", encoding="utf8", newline="\n", compresslevel=3) as sink:
        for shard in sorted((captures / "r3").glob("shard-*.jsonl.gz")):
            receipt = json.loads(shard.with_name(shard.name + ".receipt.json").read_bytes())
            capture_hash = file_sha(shard)
            assert capture_hash == receipt["prediction_sha256"] and capture_hash in expected_prediction
            assert receipt["input_sha256"] == base_pins["input"]
            shards[shard.name] = {"sha256": capture_hash, "cases": receipt["cases"],
                                  "checkpoint_sha256": receipt["parameters_file_sha256"]}
            shard_cases = 0
            for line, row in enumerate(records(shard), 1):
                ident = row["id"]
                if ident in members:
                    raise ValueError("Duplicate training replay member")
                members.add(ident)
                shard_cases += 1
                input_line, prompt = source_index["input"][ident]
                labels_line, labels = source_index["labels"][ident]
                score_line, score = source_index["epoch_case"][ident]
                origin = labels["development_origin"]
                split = labels["split"]
                assert split == score["split"]
                assert score["candidate_sha256"] == digest(row["turns"][0]["retained"])
                stage_status = {
                    key: value for key, value in score["score"].items()
                    if value and key.split("/")[0] in {"roles", "events", "root"}
                    and key.split("/")[-1].isupper()
                }
                missing = bool(stage_status.get("roles/NO_REFERENCE_ASSIGNMENT"))
                counters = histograms[origin + "/" + split]
                counters["cases"] += 1
                counters["case_with_partial_role_labels"] += bool(labels.get("local_labels"))
                counters["case_with_graph_reference"] += bool(labels["references"])
                counters["case_with_missing_target_role_domain"] += missing
                counters["case_with_local_role_domain_OK"] += bool(stage_status.get("roles/OK"))
                counters["capture_omitted_events"] += bool(row["training"]["parents"])
                counters["missing_role_but_other_role_domain_OK"] += bool(missing and stage_status.get("roles/OK"))
                counters["missing_role_but_event_domain_OK"] += bool(missing and stage_status.get("events/OK"))
                counters["missing_role_but_root_domain_OK"] += bool(missing and stage_status.get("root/OK"))
                counters["missing_role_other_supervision_unobserved"] += bool(
                    missing and not any(stage_status.get(section + "/OK") for section in ("roles", "root", "events")))
                for name in stage_status:
                    counters["cases/" + name] += 1
                if not stage_status:
                    counters["case_no_recorded_objective"] += 1
                sink.write(json.dumps({
                    "id": ident, "cohort": origin, "split": split, "input_sha256": digest(prompt["text"]),
                    "reference_sha256": digest(labels), "observed_objectives": stage_status,
                    "case_candidates_sha256": score["candidate_sha256"], "case_generated_sha256": score["generated_sha256"],
                    "capture_scope_dropped": row["training"]["parents"],
                    "citation": {"capture": {"shard": shard.name, "row": line},
                                 "inputs_row": input_line, "labels_row": labels_line, "eval_row": score_line},
                }, ensure_ascii=False, separators=(",", ":")) + "\n")
            assert shard_cases == receipt["cases"]
    assert len(shards) == len(expected_prediction) and members == source_index["input"].keys()
    aggregate = {"task": "FDA-02", "kind": "rewitnessed historical SL02 E3 training capture", "cases": len(members),
                 "input_catalog_directory": "build/semantic-learning-02/private/corpus-expanded/",
                 "capture_directory": "build/semantic-learning-02/private/training/r3/",
                 "evaluation_case_file": "build/semantic-learning-02/private/training/epoch4.private-cases.jsonl",
                 "baseline_runtime": release["candidate_commit"], "archive_weights_sha256": release["weights_sha256"],
                 "capture_receipts": shards, "row_source_sha256": base_pins, "private_index_sha256": file_sha(index_path),
                 "by_origin_split": histograms,
                 "scope": ["Prior actual E3 exposures joined exactly. Distinct row IDs and verified reference and replay SHAs.",
                           "OK proves a certified positive assignment or domain, not a nonzero gradient.",
                           "Absent objective in the capture is not a proof of no learning.",
                           "The B6 intervention and regeneration results are a different, newly executed receipt."]}
    (out / "LEARNING_CENSUS.json").write_text(json.dumps(aggregate, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf8")
    print(json.dumps({"cases": len(members), "cohorts": histograms, "private_index_sha256": aggregate["private_index_sha256"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
