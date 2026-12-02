"""Codex, 2026-12-02. Read-only census of frozen graph traces, private rows and public totals."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.graph import (axes, feature_collision, graph_outcome, json_rows, keyed,
                            load_evaluators, local_evidence, recursive_projection, sha, stable_select)

DEV_HASHES = {
    "prompts.jsonl": "fd5b9d1c594fe75a94da5c705217a0e9e797b8ea8528f6ba4f0c093988117dee",
    "labels.jsonl": "de97a1845586f48e899c37c6eb6f0d2ca84de5ec80c5bf3485d42b0e7aa4b853",
}
W_HASHES = {
    "W0": "1fdfc1adb1d1d50a6622ebb684f751a8d3013648a13f91eb4118ce9a567d5216",
    "W1": "e2cef513143bcf45c8722c99ace8a9d3ad1d5544e5d832623ce937bf561c6c6c",
}
CHALLENGE_HASHES = {
    "input.jsonl": "33dd57a2ac98d9ef5c034e3313a7195684abc165fb3260bea71e107f1058894a",
    "reference.jsonl": "a04ed24391c679ce4b00e5de93a678e74457c6be3555df447d48499024446887",
}
CANDIDATE_RUNTIME = "4124ac5a6c02c5b6a6d704c931a602df9872c003"
BASELINE_RUNTIME = "0d9d49a5ccd496ed7506dea767534c54096de4ae"


def read(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def write_line(stream, value):
    stream.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")


def verify(path, expected):
    actual = sha(path)
    if expected != actual:
        raise ValueError(f"unexpected SHA-256: {path}")
    return actual


class Census:
    def __init__(self, sink, score, frozen, fold):
        self.sink, self.score, self.frozen, self.fold = sink, score, frozen, fold
        self.totals = defaultdict(Counter)
        self.strata = defaultdict(lambda: defaultdict(Counter))
        self.arm_cases = defaultdict(dict)
        self.private_panel = defaultdict(list)
        self.receipts = defaultdict(list)
        self.facets = defaultdict(lambda: defaultdict(Counter))

    def observe(self, cohort, arm, metric, ident, turn, text, label, refs, view, match, record_ref, *, budget):
        # Some old challenge rows forced [] even on instrumentation absence.
        if (view.get("trace") or {}).get("root_instrumented") is False and not view.get("generated"):
            view = dict(view, generated=None)
        result = graph_outcome(view, refs, match)
        context = axes(text, refs, label, view, route="b", budget=budget, beam=16)
        local = local_evidence(view, refs, self.frozen.facets, self.frozen.observed_spans,
                               self.fold, self.score.normalize_operator)
        collision = feature_collision(view, refs, match)
        partial_layers = {}
        if metric == "structure_only":
            expected = self.frozen.facets(refs[0], self.fold, self.score.normalize_operator)
            actual = self.frozen.facets(view.get("top1"), self.fold, self.score.normalize_operator)
            for name, gold in expected.items():
                got = actual[name]
                partial_layers[name] = {"gold": len(gold), "observed": len(got), "matched": len(gold & got),
                                        "missing": len(gold - got), "extra": len(got - gold)}
                self.facets[f"{cohort}/{arm}"][name].update(partial_layers[name])
        native = {}
        if "native_source" in label:
            self.frozen.measure_native(native := Counter(), label["native_source"], text, view, self.score)
        record = {"cohort": cohort, "arm": arm, "metric": metric, "case_id": ident, "turn": turn,
                  "scope": "frozen reference projection", "record_ref": record_ref,
                  "axes": context, "local": local, "feature_collision": collision,
                  "native_layers": native, "partial_layers": partial_layers, **result}
        write_line(self.sink, record)
        arm_key = f"{cohort}/{arm}/{metric}"
        stats = self.totals[arm_key]
        stats.update(["denominator", "stage/" + result["stage"]])
        stats.update(k for k in ("generated", "retained", "top1", "accepted_correct", "accepted_wrong", "accepted")
                     if result[k] is True)
        stats.update(k for k, v in result["flags"].items() if v)
        stats.update(["cause/UNLOCALIZED"] if result["primary_cause"] else [])
        stats.update({"feature_collision_eligible": bool(collision and collision.get("observed")),
                      "feature_collision_hit": bool(collision and collision.get("same_vector_and_offset"))})
        stats.update(["local_layout/" + local["local_layout"]])
        for field in ("expected_predicate_at_reference_path_seen_in_root", "expected_predicate_any_path_seen_in_root",
                      "any_anchor_span_recorded", "joint_role_assignment_seen"):
            if field in local:
                tag = "missing_correct_root/" if result["generated"] is not True else ""
                stats.update([tag + field + "/" + str(local[field])])
        stats.update(native)
        family_tree = self.strata[arm_key]
        for axis, value in context.items():
            for item in value if isinstance(value, list) else (value,):
                tally = family_tree[f"{axis}/{item}"]
                tally.update(["denominator", "stage/" + result["stage"]])
                tally.update(f"flag/{k}" for k, v in result["flags"].items() if v)
        if (ident, turn) in self.arm_cases[arm_key]:
            raise ValueError("duplicate structural unit")
        self.arm_cases[arm_key][ident, turn] = (result["stage"], result["accepted_correct"], result["accepted_wrong"])
        if arm in {"W1", "SL01"} and metric == "historical_17":
            return
        if arm in {"W1", "SL01"} and metric != "structure_only":
            self.private_panel[cohort].append({"id": ident, "turn": turn,
                "cohort": cohort, "text": text, "reference": refs,
                "primary_stage": result["stage"], "family": context["family"], "split": context["split"],
                "baseline": result, "archived_top1": view.get("top1", view.get("forced_graph")),
                "archived_retained_sha256": vector_hash(view.get("retained")),
                "archived_result_graph": view.get("graph", view.get("accepted_graph")),
                "archived_status": view.get("status"), "record_ref": record_ref})

    def pair(self, first, second):
        left, right = self.arm_cases[first], self.arm_cases[second]
        if left.keys() != right.keys():
            raise ValueError("incomplete cohort pairing")
        decision = lambda row: "correct" if row[1] else "wrong" if row[2] else "abstained"
        return {"denominator": len(left), "stage_transitions": dict(Counter(
            f"{left[key][0]} -> {right[key][0]}" for key in left)), "decision_transitions": dict(Counter(
                f"{decision(left[key])} -> {decision(right[key])}" for key in left))}


def vector_hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def development(census, old):
    base = old / "development"
    manifest = read(base / "MANIFEST.json")
    for name, expected in DEV_HASHES.items():
        verify(base / name, expected)
        assert manifest[{"prompts.jsonl": "prompts_sha256", "labels.jsonl": "labels_sha256"}[name]] == expected
    labels, prompts = (keyed(json_rows(base / name)) for name in ("labels.jsonl", "prompts.jsonl"))
    if labels.keys() != prompts.keys() or len(labels) != 4011:
        raise ValueError("wrong development custody membership")
    match = partial(recursive_projection, score=census.score)
    for arm, folder in (("W0", "r00-zero"), ("W1", "w1-replay")):
        captures = old / "training" / folder
        receipt = read(captures / "REPLAY.json")
        assert (receipt["prompts_sha256"], receipt["frozen_checkpoint"], receipt["count"],
                receipt["route"], receipt["budget"], receipt["beam"], receipt["source_paths_supplied"],
                receipt["root_trace"], receipt["knowledge"], receipt["disable"],
                receipt["disabled_learning_stages"]) == (
                    DEV_HASHES["prompts.jsonl"], W_HASHES[arm], 4011, "b", 768, 16, True, True, False, [], [])
        seen = set()
        shards = sorted(captures.glob("capture-*.jsonl"))
        for shard, expected_receipt in zip(shards, receipt["shards"], strict=True):
            summary = read(shard.with_suffix(".receipt.json"))
            assert summary == expected_receipt and summary["weights"] == W_HASHES[arm] and not summary["network_events"]
            blob = verify(shard, summary["output_sha256"])
            census.receipts[arm].append({"sha256": blob, "rows": summary["rows"]})
            shard_count = 0
            for row in json_rows(shard):
                shard_count += 1
                ident = row["id"]
                if ident in seen:
                    raise ValueError("duplicated developmental replay case")
                seen.add(ident)
                label = labels[ident]
                if not label["references"]:
                    # Native samples belong to the native diagnostic, retain a separate local receipt.
                    write_line(census.sink, {"cohort": "development", "arm": arm, "case_id": ident,
                        "metric": "native_local_reference_only", "record_ref": f"{blob}:{ident}",
                        "raw_role_labels": len(label["local_labels"]),
                        "local_layouts_recorded": len(row.get("role_layouts", ())),
                        "root_ref_available": False})
                    continue
                census.observe("development", arm, "strict", ident, 0, prompts[ident]["text"],
                               label, label["references"], row, match, f"{blob}:{ident}", budget=768)
            if shard_count != summary["rows"]:
                raise ValueError("development shard count differs from receipt")
        assert seen == labels.keys()
        assert census.totals[f"development/{arm}/strict"]["denominator"] == 4004


def historical_custody(census, old, research):
    base = old / "custody" / "frozen"
    manifest = read(base / "PUBLIC_CUSTODY.json")
    release = read(research / "semantic-learning-01" / "RELEASE_MANIFEST.json")
    refs, prompts = [keyed(json_rows(base / filename)) for filename in ("references.jsonl", "inputs.jsonl")]
    for path in ("references.jsonl", "inputs.jsonl"):
        verify(base / path, manifest["hashes"][path])
        assert release["sealed"][path.split(".")[0] + "_sha256"] == manifest["hashes"][path]
    assert refs.keys() == prompts.keys() and len(refs) == 1242

    for arm, naming, runtime in (("SS02", "replay_baseline_verified", BASELINE_RUNTIME),
                                 ("SL01", "replay_candidate", CANDIDATE_RUNTIME)):
        folder = base.parent / naming
        filename = folder / "answers.jsonl"
        receipt = read(filename.with_suffix(".run.json"))
        frozen_replay = read(folder / "FROZEN_REPLAY.json")
        assert frozen_replay["runtime_commit"] == runtime and frozen_replay["run"] == receipt
        pins = frozen_replay["runtime_blob_sha256"]
        for path, expected in pins.items():
            verify(folder / "snapshot" / path, expected)
        assert receipt["budget"] == 2048 and receipt["route"] == "b" and receipt["trace"]
        assert receipt["input_sha256"] == manifest["hashes"]["inputs.jsonl"] and not receipt["network_events"]
        if arm == "SL01":
            assert receipt["weights_sha256"] == release["weights_sha256"]
        blob = verify(filename, receipt["answer_sha256"])
        census.receipts["historical_custody"].append({
            "arm": arm, "rows": receipt["turns"], "sha256": blob, "snapshot_files_verified": len(pins),
            "frozen_commit": runtime, "input_sha256": receipt["input_sha256"],
            "reference_sha256": manifest["hashes"]["references.jsonl"]})
        outputs = keyed(json_rows(filename))
        assert outputs.keys() == refs.keys()
        for ident, row in outputs.items():
            dataset = refs[ident]
            gold = dataset["reference"]
            for turn, (text, label, view) in enumerate(zip(prompts[ident]["turns"],
                      gold.get("turns", [gold]), row["turns"], strict=True)):
                if not label.get("graph"):
                    continue  # Dialogue turns use their original evaluator in a separate adapter.
                strict = label.get("legacy_projection", True)
                local_label = dict(dataset)
                if label.get("native"):
                    local_label.update(native_source=label["native"])
                metric, match = ("strict", census.score.full) if strict else (
                    "structure_only", partial(census.frozen.structural_full,
                        normalize_operator=census.score.normalize_operator, fold=census.fold))
                census.observe("historical_custody", arm, metric, ident, turn, text, local_label,
                               [label["graph"]], view, match, f"{blob}:{ident}:{turn}", budget=2048)
        for metric, expected in (("strict", 770), ("structure_only", 63)):
            assert census.totals[f"historical_custody/{arm}/{metric}"]["denominator"] == expected


def challenge(census, old, branch_source, research):
    for name, expected in CHALLENGE_HASHES.items():
        verify(branch_source / name, expected)
    refs, prompts = [keyed(json_rows(branch_source / file)) for file in ("reference.jsonl", "input.jsonl")]
    assert refs.keys() == prompts.keys() and len(refs) == 600
    history = read(research / "semantic-solver-02" / "evidence" / "LEGACY17_FROZEN_A7.json")
    assert history["reference_sha256"] == CHALLENGE_HASHES["reference.jsonl"]
    hashes = {row["old_case_id_sha256"] for row in history["observations"]}
    historical_ids = {ident for ident in refs if sha256(ident.encode()).hexdigest() in hashes}
    assert len(historical_ids) == len(hashes) == 17
    match = partial(recursive_projection, score=census.score)
    release = read(research / "semantic-learning-01" / "RELEASE_MANIFEST.json")
    for arm, file in (("SS02", "baseline"), ("SL01", "candidate"),
                     ("W1_ONLY", "weight-only"), ("R05_ONLY", "contract-only")):
        answer = old / "historical-600" / f"{file}.jsonl"
        receipt = read(answer.with_suffix(".run.json"))
        assert (receipt["cases"], receipt["route"], receipt["budget"], receipt["input_sha256"]) == (
            600, "b", 2048, CHALLENGE_HASHES["input.jsonl"])
        assert receipt["query_only_assets"] and not receipt["socket_attempts"] and not receipt["changed_modules_during_run"]
        assert receipt["weights_sha256"] == (release["weights_sha256"] if arm in {"SL01", "W1_ONLY"} else None)
        module_pins = receipt["runtime_module_sha256"]
        # The receipt lists observed package imports. Verify those against the corresponding historical snapshot.
        folder = old / "custody" / ("replay_baseline_verified" if arm == "SS02" else "replay_candidate") / "snapshot" / "research"
        packages = {"scvc02": "semantic-conversion-02", "solver01": "semantic-solver-01",
                    "solver02": "semantic-solver-02", "sl01": "semantic-learning-01"}
        for module, expected in module_pins.items():
            package, _, member = module.partition(".")
            path = folder / packages[package] / package / ((member or "__init__") + ".py")
            # SS02's standalone benchmark ran from the final worktree and used different solver module bytes
            # from the earlier sealed parent snapshot. Match that receipt to the corresponding final tree bytes.
            if not path.exists() or sha(path) != expected:
                path = research / packages[package] / package / ((member or "__init__") + ".py")
            verify(path, expected)
        blob = verify(answer, receipt["answer_sha256"])
        census.receipts["challenge"].append({"arm": arm, "sha256": blob, "rows": 600,
            "module_pins_verified": len(module_pins), "input_sha256": receipt["input_sha256"],
            "reference_sha256": CHALLENGE_HASHES["reference.jsonl"]})
        outputs = keyed(json_rows(answer))
        assert outputs.keys() == refs.keys()
        for ident, row in outputs.items():
            view, = row["turns"]
            text, = prompts[ident]["turns"]
            label = refs[ident]
            ref = [label["reference"]["graph"]]
            census.observe("challenge", arm, "strict", ident, 0, text, label, ref, view, match,
                           f"{blob}:{ident}:0", budget=2048)
            if ident in historical_ids:
                census.observe("challenge", arm, "historical_17", ident, 0, text, label, ref, view, match,
                               f"{blob}:{ident}:0", budget=2048)
        assert census.totals[f"challenge/{arm}/historical_17"]["denominator"] == 17


def panel(census, out):
    chosen, surfaces = [], set()
    policy = {"development": (260, 12), "historical_custody": (110, 9), "challenge": (80, 9)}
    for cohort, (fails, controls) in policy.items():
        population = census.private_panel[cohort]
        selection = []
        for label, count in (("failure", fails), ("positive_control", controls)):
            target = label == "positive_control"
            eligible = []
            unique = set()
            for row in sorted(population, key=lambda row: sha256(row["id"].encode()).digest()):
                text = census.fold(row["text"])
                if row["baseline"]["accepted_correct"] == target and text not in surfaces and text not in unique:
                    eligible.append(row)
                    unique.add(text)
            if len(eligible) < count:
                raise ValueError("insufficient distinct graph probes")
            picks = stable_select(eligible, count)
            selection.extend({**row, "selection_class": label} for row in picks)
            surfaces.update(census.fold(row["text"]) for row in picks)
        chosen.extend(selection)
    with (out / "probe_inputs.jsonl").open("x", encoding="utf8", newline="\n") as prompts, (
            out / "probe_labels.jsonl").open("x", encoding="utf8", newline="\n") as refs:
        for num, row in enumerate(chosen):
            nonce = f"graph-{num:04d}"
            write_line(prompts, {"id": nonce, "text": row.pop("text"), "cohort": row["cohort"]})
            write_line(refs, {**row, "historical_case_id": row["id"], "id": nonce})
    return {"selection": policy, "input_sha256": sha(out / "probe_inputs.jsonl"),
            "reference_sha256": sha(out / "probe_labels.jsonl"),
            "deduplication": "one unit per legacy folded text across sampled cohorts, deterministic by stage/family"}


def main():
    p = ArgumentParser(description=__doc__)
    for option in ("research", "sl01-private", "challenge", "output"):
        p.add_argument("--" + option, type=Path, required=True)
    args = p.parse_args()
    start = perf_counter()
    args.output.mkdir(parents=True, exist_ok=False)
    score, frozen, fold = load_evaluators(args.research)
    with (args.output / "CAUSE_EVIDENCE_GRAPH.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        census = Census(stream, score, frozen, fold)
        development(census, args.sl01_private)
        historical_custody(census, args.sl01_private, args.research)
        challenge(census, args.sl01_private, args.challenge, args.research)
    pairs = [("development/W0/strict", "development/W1/strict"),
             ("historical_custody/SS02/strict", "historical_custody/SL01/strict"),
             ("historical_custody/SS02/structure_only", "historical_custody/SL01/structure_only"),
             ("challenge/SS02/strict", "challenge/SL01/strict"),
             ("challenge/SS02/historical_17", "challenge/SL01/historical_17")]
    output = {"schema": "fda.graph-census.v1", "scope": "historical diagnosis, cohorts not mutually exclusive",
              "totals": census.totals, "strata": census.strata, "comparison": {
                  f"{left} -> {right}": census.pair(left, right) for left, right in pairs},
              "asset_receipts": census.receipts, "panel": panel(census, args.output),
              "structural_only_facets": {arm: {key: {**row, "f1": 2 * row["matched"] / (row["gold"] + row["observed"])
                  if row["gold"] + row["observed"] else None} for key, row in facets.items()}
                  for arm, facets in census.facets.items()},
              "scorers_sha256": {"legacy": sha(Path(score.__file__)), "SL01": sha(Path(frozen.__file__))},
              "private_case_index_sha256": sha(args.output / "CAUSE_EVIDENCE_GRAPH.jsonl"),
              "seconds": perf_counter() - start}
    write_json(args.output / "GRAPH_CENSUS.json", output)
    print(json.dumps({"totals": census.totals, "seconds": output["seconds"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
