"""Codex, 2026-12-02. Diagnose native supervision loss using frozen alignments and candidate records."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
from pathlib import Path
import gzip
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.learning import content_id, vector_norm


def sha(path):
    with path.open("rb") as reader:
        return file_digest(reader, "sha256").hexdigest()


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        yield from map(json.loads, stream)


def exact_alignment(text, reference, translations):
    fields = {name: reference.get(name) for name in ("span", "anchor", "clause")}
    raw_to_compact = [0]
    for char in text:
        raw_to_compact.append(raw_to_compact[-1] + len(char.translate(translations)) * (not char.isspace()))
    for name, span in fields.items():
        raw = reference.get("raw_" + name)
        if not (raw and span and 0 <= raw[0] < raw[1] <= len(text)):
            return False
        if [raw_to_compact[i] for i in raw] != span:
            return False
    start, end = reference["raw_span"]
    normalized = "".join(char for char in text[start:end] if not char.isspace()).translate(translations)
    return any(normalized == candidate.get("name") for candidate in reference.get("references", ()))


def scope_assessment(prompt, label, capture, translations):
    """Compare exact native roles, anchors and clause bounds to recorded events."""
    role_refs = [item for item in label.get("local_labels", ()) if item.get("kind") == "role"]
    aligned = [item for item in role_refs if exact_alignment(prompt, item, translations)]
    target = defaultdict(dict)
    for item in aligned:
        target[item["predicate"], tuple(item["anchor"])][item["role"]] = item
    observed = defaultdict(lambda: {"layouts": [], "role_domains": [], "local_events": 0})
    for event in capture["local"]:
        data = event["data"]
        key = (data.get("frame", data.get("predicate")), tuple(data.get("anchor", ())))
        if key not in target:
            continue
        if event["code"] == "ANCHOR_SLOTS":
            observed[key]["layouts"].append({"clause": event["span"], "slots": data["slots"],
                                             "layout": data["layout"], "typed_counts": data["typed_counts"]})
        elif event["code"] == "AFTER_CONSTRAINT_FILTER":
            observed[key]["role_domains"].append(data)
        elif event["code"] == "LOCAL_EVENT":
            observed[key]["local_events"] += 1
    matching_roles = matched_aligned_layouts = layout_hits = domain_hits = typed_empty = exact_clause_typed_empty = 0
    for key, roles in target.items():
        attempt = observed[key]
        for item in attempt["layouts"]:
            layout_hits += 1
            clause_match = any(item["clause"] == ref["clause"] for ref in roles.values())
            empty_guard = not item["typed_counts"] or any(not size for size in item["typed_counts"].values())
            matched_aligned_layouts += clause_match
            typed_empty += empty_guard
            exact_clause_typed_empty += clause_match and empty_guard
        domain_hits += len(attempt["role_domains"])
        for domain in attempt["role_domains"]:
            for role, reference in roles.items():
                matching_roles += any(
                    row.get("span") == reference["span"] and any(
                        row["graph"].get("name") == name.get("name") for name in reference["references"]
                    ) for row in domain["domains"].get(role, ())
                )
    return {"references": len(role_refs), "aligned": len(aligned), "targets": len(target),
            "layout_hits": layout_hits, "exact_clause_layout_hits": matched_aligned_layouts,
            "emitter_typed_empty_layouts_observed": typed_empty,
            "exact_clause_typed_empty_layouts_observed": exact_clause_typed_empty,
            "domain_hits": domain_hits, "observed_exact_role_options": matching_roles,
            "capture_losses": capture["parents"]}


def earliest(capture, objective_codes):
    if capture["references"] != capture["aligned"] or not capture["aligned"]:
        return "NO_TARGET_ALIGNMENT"
    if objective_codes["OK"]:
        return "LOSS_PATH_COMPUTED"
    if objective_codes["NO_REFERENCE_ASSIGNMENT"]:
        return "NO_GOLD_IN_DOMAIN"
    if objective_codes["UNFACTORABLE"]:
        return "UNFACTORABLE_DECLARED_DOMAIN"
    if capture["capture_losses"]:
        return "TRACE_INCOMPLETE"
    if not capture["layout_hits"] and not capture["domain_hits"]:
        return "NO_MATCHING_LAYOUT_OR_ROLE_DOMAIN_OBSERVED"
    if not capture["domain_hits"]:
        return "LAYOUT_OBSERVED_ROLE_DOMAIN_ABSENT"
    return "ROLE_DOMAIN_OBSERVED_NO_OBJECTIVE"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sl = args.build / "semantic-learning-02"
    release = sl / "private/release-E3"
    manifest = json.loads((release / "RELEASE_MANIFEST.json").read_bytes())
    for name in ("tools/train_local.py", "tools/run_research.py", "sl02/runtime.py"):
        assert sha(release / "app" / name) == manifest["runtime_and_replay_tools_sha256"][name]
    sys.path[:0] = [str(release / "app"), str(release / "app/tools"), str(sl / "ref-fda/fda-task")]
    from adapters.live import frozen_imports
    frozen = sl / "ref-fda/frozen"
    frozen_imports(frozen / "research")
    from scvc02.engine import SPAN_TRANSLATION
    from train_local import role_forests
    corpus = sl / "private/corpus-expanded"
    custody = json.loads((corpus / "TRAINING_CUSTODY.json").read_bytes())
    labels_path = corpus / "labels.jsonl"
    prompts_path = corpus / "prompts.jsonl"
    assert sha(labels_path) == custody["labels_sha256"]
    assert sha(prompts_path) == custody["prompts_sha256"]
    labels = {row["id"]: row for row in rows(labels_path) if row["development_origin"] == "native_fit"}
    assert len(labels) == 985
    prompts = {row["id"]: row["text"] for row in rows(prompts_path) if row["id"] in labels}
    epochs = sl / "private/training"
    phase = json.loads((epochs / "epoch3.json").read_bytes())
    epoch4_scores_path = epochs / "epoch4.private-cases.jsonl"
    previous = {row["id"]: row["score"] for row in rows(epoch4_scores_path) if row["id"] in labels}
    base = json.loads((frozen / "checkpoint.json").read_bytes())["weights"]
    offsets = phase["optimizers"]["roles"]["weights"]
    weights = {**base, **{key: base.get(key, 0) + value for key, value in offsets.items()}}
    args.out.mkdir(parents=True, exist_ok=False)
    destination = args.out / "NATIVE_TRAIN_OBJ_TRACE.private.jsonl.gz"
    counts, absent, comparison, layout_guards = Counter(), Counter(), Counter(), Counter()
    members = set()
    with gzip.open(destination, "xt", encoding="utf8", newline="\n") as writer:
        for shard in sorted((epochs / "r3").glob("shard-*.jsonl.gz")):
            receipt = json.loads(shard.with_name(shard.name + ".receipt.json").read_bytes())
            assert sha(shard) == receipt["prediction_sha256"] and receipt["input_sha256"] == custody["prompts_sha256"]
            for line, row in enumerate(rows(shard), 1):
                key = row["id"]
                if key not in labels:
                    continue
                assert key not in members
                members.add(key)
                score = previous[key]
                recorded_codes = {name: value for name, value in score.items()
                                  if value and "/" in name and name.split("/")[-1].isupper()}
                assessment = scope_assessment(prompts[key], labels[key], row["training"], SPAN_TRANSLATION)
                objectives = Counter()
                gradients = []
                for status, forest in role_forests(row["training"], labels[key]):
                    result = forest.evaluate_nll(weights) if forest is not None else {"status": status, "gradient": {}}
                    objectives[result["status"]] += 1
                    gradients.append({"status": result["status"], "loss": result.get("loss"),
                                      "gradient_l2": vector_norm(result["gradient"]),
                                      "gradient": result["gradient"]})
                current = earliest(assessment, objectives)
                counts[current] += 1
                observed_status = [item for item in gradients if item["status"] == "OK"]
                comparison["status_counts_equal"] += {"roles/" + name: val for name, val in objectives.items()
                                                      if val} == recorded_codes
                comparison["cases_with_nonzero_recomputed_role_gradient"] += any(
                    result["gradient_l2"] > 1e-12 for result in observed_status)
                if not recorded_codes:
                    absent[current] += 1
                    if current == "LAYOUT_OBSERVED_ROLE_DOMAIN_ABSENT":
                        layout_guards["cases_with_same_anchor_and_frame"] += 1
                        layout_guards["cases_with_exact_clause"] += bool(assessment["exact_clause_layout_hits"])
                        layout_guards["cases_with_observed_emitter_empty_domain_guard"] += bool(
                            assessment["emitter_typed_empty_layouts_observed"])
                        layout_guards["cases_with_observed_exact_clause_empty_domain_guard"] += bool(
                            assessment["exact_clause_typed_empty_layouts_observed"])
                writer.write(json.dumps({
                    "sample_id": key, "origin": "HISTORICAL_REPLAY", "reference_id": content_id(labels[key]),
                    "prompt_sha256": content_id(prompts[key]), "alignment": assessment,
                    "first_observed_supervision_boundary": current, "archived_codes": recorded_codes,
                    "recomputed_codes": objectives, "observed_gradients": gradients,
                    "capture_ref": {"shard_sha256": receipt["prediction_sha256"], "line": line},
                }, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    assert members == labels.keys() and sum(absent.values()) == 947
    result = {
        "native_train_prompts": len(members), "archived_no_objective": sum(absent.values()),
        "first_observed_boundary": counts, "within_947": absent, "objective_recomputation": comparison,
        "layout_guards_within_830": layout_guards,
        "training_dimensions_are_separate": [
            "Native references cover local roles, not complete events/root graphs.",
            "Exact raw-to-compact alignment is a reference validation, not a layout execution.",
            "No recorded layout/domain remains observational under the frozen capture and search bounds.",
            "No observed objective yields no recorded joint gradient. Recomputed gradients of observed forests are separate.",
        ],
        "source_hashes": {"corpus": custody["labels_sha256"], "training_scores": sha(epoch4_scores_path),
                          "frozen_role_state": phase["optimizers"]["roles"]["sha256"],
                          "private_case_lines": sha(destination)},
    }
    (args.out / "LEARNING_NATIVE_FANOUT.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
