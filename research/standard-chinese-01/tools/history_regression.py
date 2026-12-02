"""Codex, 2026-12-03. Replay historical prompts with original SL02 turn/state routing."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager
from gzip import open as compressed
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import os
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stcn.bridge import integrate
from stcn.grammar import parse
from stcn.io import E3, TASK, line, local_assets, read, rows, save, sha
from stcn.lexical import Lexicon
from stcn.runtime import open_runtime, verb_forms
from stcn.segment import segment


def panels(build):
    history = build / "fda-repair-01/private"
    release = build / "semantic-learning-02/private/release-E3"
    extra = history / "extra-panels"
    return {
        "history650": (
            release / "predict-only/inputs.jsonl", release / "grading-only/references.jsonl",
            history / "history-e3",
        ),
        "dialogue309": (
            extra / "dialogue309.prompts.jsonl", extra / "dialogue309.references.jsonl",
            history / "dialogue309-e3",
        ),
        "history39": (history / "legacy39/PROMPTS.private.jsonl", None, history / "legacy39/E3"),
        "history770": (
            extra / "history770.prompts.jsonl", extra / "history770.references.jsonl",
            history / "legacy770-e3",
        ),
    }


@contextmanager
def attach_at_native_parse(engine, lexicon, weights, observed, *, enforce_boundaries=True,
                           use_nominals=True, use_clauses=True):
    """Preserve original session state and turn routing while substituting the parser frontend."""
    original = engine.parse
    known = verb_forms(engine)

    def integrated(text, *args, **kwargs):
        if len(text) > 384:
            observed["legacy_budget_passthrough"] += 1
            return original(text, *args, **kwargs)
        paths = segment(text, lexicon, weights=weights, k=4)
        choices = [(path, parse(path["tokens"], verb_forms=known)) for path in paths]
        if not choices:
            raise ValueError("Segmenter emitted no covering path on historical input")
        path, forest = max(choices, key=lambda choice: choice[0]["score"] + 0.35 * bool(choice[1].get("clauses")))
        observed["segmented_parse_calls"] += 1
        observed["selected_chart_clauses"] += bool(forest.get("clauses"))
        observed["selected_chart_roots"] += bool(forest.get("roots"))
        with integrate(engine, text, path["tokens"], forest, mode="off") as bridge:
            if not enforce_boundaries:
                bridge.exact = lambda span: True
            if not use_nominals:
                bridge.by_np.clear()
                bridge.phrase_roots.clear()
            if not use_clauses:
                bridge.by_clause.clear()
            result = original(text, *args, **kwargs)
            observed["bridge_calls"] += 1
            for code, count in bridge.counts.items():
                observed["bridge/" + code] += count
            return result

    engine.parse = integrated
    try:
        yield
    finally:
        del engine.parse


def predict(args):
    loc = local_assets(args.build)
    weights = read(args.seg_weights)
    tool = loc["app"] / "tools/run_research.py"
    with open_runtime(loc) as (engine, assets, upstream, network):
        from fda.core import RunContext, digest
        spec = spec_from_file_location("_stcn_native_replay", tool)
        replay = module_from_spec(spec)
        spec.loader.exec_module(replay)
        lexicon = Lexicon(engine=engine, ud_index=args.ud_index)
        intervention = dict(enforce_boundaries=not args.allow_split,
                            use_nominals=args.withhold_chart not in {"all", "nominals"},
                            use_clauses=args.withhold_chart not in {"all", "clauses"})
        native = SimpleNamespace(cap=1300, run="stcn01-history", training_capture=False, route="b",
                                 budget=2048, historical_trace=True)
        software = {path.name: sha(path) for path in sorted((TASK / "stcn").glob("*.py"))}
        weights_hash = sha(args.seg_weights)
        index_hash = sha(args.ud_index)

        def replay_row(ident, turns, release):
            context = RunContext(digest(turns), upstream, assets, {"route": "b", "budget": 2048},
                                 release=release, route="b")
            return replay.replay_case(engine, ident, turns, context, native, "off")[0]

        def counter_control(ident, turns, release):
            turns = replay_row(ident, turns, release)["turns"]
            last = turns[-1]
            state = last.get("state") or {}
            return {"status": last.get("status"), "selected_graph": bool(last.get("graph")),
                    "retained_candidates": len(last.get("retained", ())),
                    "verified_world_write": bool(state.get("verified_world_write")),
                    "external_action": bool(state.get("external_action"))}

        count_control = ["三百人提交了技术文档。"]
        baseline_control = counter_control("count-as-actor", count_control, "E3")
        control_obs = Counter()
        with attach_at_native_parse(engine, lexicon, weights, control_obs,
                                    **intervention):
            target_control = counter_control("count-as-actor", count_control, "STCN01")
        save(args.out / "CONTROL.json", {"surface": count_control[0], "E3": baseline_control,
                                        "STCN_B": target_control, "bridge": control_obs})
        for name in args.panel:
            prompts, _, baseline = panels(args.build)[name]
            dest = args.out / name
            dest.mkdir()
            observed = Counter()
            stage = dest / "pred-0.jsonl.gz.pending"
            result = dest / "pred-0.jsonl.gz"
            expected = read(baseline / "REPLAY_RECEIPT.json")
            if sha(prompts) != expected["input_sha256"]:
                raise ValueError(f"Historical input bytes differ for {name}")
            with attach_at_native_parse(engine, lexicon, weights, observed,
                                        **intervention), compressed(
                stage, "xt", encoding="utf-8", newline="\n", compresslevel=3,
            ) as stream:
                for index, (ident, turns) in enumerate(replay.inputs(prompts, 0, 1), start=1):
                    value = replay_row(ident, turns, "STCN01")
                    line(stream, value)
                    observed["cases"] += 1
                    observed["turns"] += len(turns)
                    for turn in value["turns"]:
                        state = turn.get("state") or {}
                        observed["verified_world_writes"] += bool(state.get("verified_world_write"))
                        observed["external_actions"] += bool(state.get("external_action"))
                    if index % 100 == 0:
                        print(f"{name} replayed {index} cases.", flush=True)
            stage.replace(result)
            observed["native_calls_delta_vs_turns"] = (
                observed["segmented_parse_calls"] + observed["legacy_budget_passthrough"] - observed["turns"]
            )
            receipt = {
                "arm": "B", "run": "STCN01-history", "profile": "natural",
                "input_sha256": sha(prompts), "prediction_sha256": sha(result),
                "oracle_or_labels_supplied_to_runner": False, "cases": observed["cases"],
                "turns": observed["turns"], "route": "b", "budget": 2048,
                "weights_sha256": sha(loc["weights"]), "asset_hashes": assets,
                "segmentation_weights_sha256": weights_hash, "ud_train_index_sha256": index_hash,
                "stcn_source_sha256": software, "native_replay_sha256": sha(tool),
                "boundary_gate_enforced": not args.allow_split,
                "chart_nominal_proposals_enabled": intervention["use_nominals"],
                "chart_clause_proposals_enabled": intervention["use_clauses"],
                "socket_attempts": network, "observed": observed, "sources": {},
            }
            if observed["cases"] != expected["cases"]:
                raise ValueError(f"Historical case count differs for {name}")
            if network:
                raise ValueError("Historical replay attempted network access")
            save(result.with_name(result.name + ".receipt.json"), receipt)
            save(dest / "REPLAY_RECEIPT.json", receipt | {"predictions": [receipt]})
            print(f"{name} completed {observed['cases']} cases and {observed['turns']} turns.", flush=True)


def lost_answer_trace(baseline, candidate):
    """Summarize paired misses after grading, without exporting utterances or gold."""
    def grouped(path):
        return {row["id"]: row["turns"] for shard in path.glob("pred-*.jsonl.gz") for row in rows(shard)}

    a, b = grouped(baseline), grouped(candidate)
    misses = [row["id"] for row in rows(candidate / "EXACT_GRADING.private.jsonl")
              if row["verdicts"] == ["correct", "unknown"]]
    result = Counter()
    status = Counter()
    reasons = Counter()
    for key in misses:
        previous, current = a[key], b[key]
        if len(previous) != len(current):
            raise ValueError("Paired historical sessions differ in length")
        result["cases"] += 1
        result["changed_prior_retained_graphs"] += any(
            left["retained"] != right["retained"] for left, right in zip(previous[:-1], current[:-1]))
        result["changed_prior_state"] += any(
            left["state"] != right["state"] for left, right in zip(previous[:-1], current[:-1]))
        result["e3_terminal_observed_consensus"] += previous[-1]["state"]["answer_status"] == "OBSERVED_CONSENSUS"
        last = current[-1]
        status[previous[-1]["status"] + "->" + last["status"]] += 1
        question = (last.get("support") or {}).get("question") or {}
        result["b_terminal_pending_correction"] += bool(question.get("sl02_pending_correction"))
        reasons.update(str(h.get("reason")) for h in question.get("hypotheses", ()))
    return {"affected": result, "terminal_parse_status": status, "terminal_hypothesis_reasons": reasons}

def grade(args):
    from shutil import copyfile, which

    fr01 = args.build / "fda-repair-01/worktree/research/fda-repair-01/tools"
    environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    launcher = sys.executable if Path(sys.executable).is_file() else which("python")
    if not launcher:
        raise RuntimeError("No Python executable")
    names = panels(args.build)
    public = {"status": "HISTORICAL_ONLY", "source_e3_commit": E3,
              "route": "Original historical session and grader, selected STCN B tokenization and chart at actual solver parse calls",
              "known_count_actor": read(args.out / "CONTROL.json"), "panels": {}}
    public["known_count_actor"]["bridge"].pop("bridge_candidate_hashes", None)
    for name, (prompts, labels, baseline) in names.items():
        candidate = args.out / name
        score = candidate / "grade.json"
        if not (candidate / "REPLAY_RECEIPT.json").is_file():
            public["panels"][name] = {"status": "NOT_REPLAYED", "expected_cases": read(baseline / "REPLAY_RECEIPT.json")["cases"]}
            continue
        if name == "history39":
            copyfile(prompts, candidate / "PROMPTS.private.jsonl")
            copyfile(prompts.parent / "CUSTODY.json", candidate / "CUSTODY.json")
            cmd = [str(fr01 / "history39.py"), "grade", "--build", str(args.build), "--out", str(candidate),
                   "--e3", str(baseline), "--b", str(candidate), "--report", str(score)]
        else:
            cmd = [str(fr01 / "grade_history.py"), "--build", str(args.build), "--profile", name, "--labels", str(labels),
                   "--out", str(score), "--arm", "E3", str(baseline), "--arm", "STCN_B", str(candidate)]
        if not score.is_file():
            subprocess.run([launcher, "-B", "-X", "utf8", *cmd], env=environment, timeout=240, check=True)
        graded = read(score)
        receipt = read(candidate / "REPLAY_RECEIPT.json")
        entry = {"status": "REPLAYED", "cases": receipt["cases"], "turns": receipt["turns"],
                 "prompt_sha256": receipt["input_sha256"], "asset_hashes": receipt["asset_hashes"],
                 "e3_weights_sha256": receipt["weights_sha256"], "stcn_source_sha256": receipt["stcn_source_sha256"],
                 "segmentation_weights_sha256": receipt["segmentation_weights_sha256"],
                 "ud_train_index_sha256": receipt["ud_train_index_sha256"], "socket_attempts": receipt["socket_attempts"],
                 "boundary_gate_enforced": receipt.get("boundary_gate_enforced", True),
                 "chart_nominal_proposals_enabled": receipt.get("chart_nominal_proposals_enabled", True),
                 "chart_clause_proposals_enabled": receipt.get("chart_clause_proposals_enabled", True),
                 "actual_route_observations": {key: value for key, value in receipt["observed"].items()
                                               if key != "bridge_candidate_hashes"},
                 "private_grade_sha256": sha(score),
                 "prediction_sha256": receipt["prediction_sha256"]}
        if name == "history39":
            entry.update({k: graded[k] for k in ("evaluation", "natural", "natural_E3_matches_historical_aggregate")})
            entry["correct_to_unknown_trace"] = lost_answer_trace(baseline, candidate)
        else:
            entry.update({"mode": graded["mode"], "reference_sha256": graded["reference_sha256"],
                          "grade_frozen_source_sha256": graded["score_frozen_sha256"],
                          "arms": {key: {k: value[k] for k in ("totals", "strata")}
                                   for key, value in graded["arms"].items()},
                          "pairs_against_first": graded["pairs_against_first"]})
        public["panels"][name] = entry
    public["total_panel_cases"] = sum(p.get("cases", 0) for p in public["panels"].values())
    public["total_panel_turns"] = sum(p.get("turns", 0) for p in public["panels"].values())
    public["scope"] = "Prior exposed panels, overlap possible. Native SL02 turn boundaries and state are preserved. These scores do not validate STCN segmentation of unsplit multi-sentence input."
    if args.attribution:
        public["history39_attribution"] = []
        for location in args.attribution:
            attribution = read(location)
            panel = attribution["panels"]["history39"]
            if panel["prompt_sha256"] != public["panels"]["history39"]["prompt_sha256"]:
                raise ValueError("Attribution must use the same historical prompt bytes")
            public["history39_attribution"].append({k: panel[k] for k in (
                "cases", "turns", "boundary_gate_enforced", "chart_nominal_proposals_enabled",
                "chart_clause_proposals_enabled", "actual_route_observations", "natural", "prediction_sha256",
                "private_grade_sha256")})
    save(args.report, public)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("predict", "grade"))
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--report", type=Path, default=TASK / "evidence/HISTORICAL_REGRESSION.json")
    p.add_argument("--ud-index", type=Path)
    p.add_argument("--attribution", nargs="+", type=Path, default=[],
                   help="Add separately graded historical counterfactual receipts to the output")
    p.add_argument("--allow-split", action="store_true",
                   help="Diagnostic only: relax exact token boundaries at the solver bridge")
    p.add_argument("--withhold-chart", choices=("all", "nominals", "clauses"),
                   help="Diagnostic only: withhold chart productions from the solver bridge")
    p.add_argument("--seg-weights", type=Path, default=TASK / "parameters/segmentation.fit1.json")
    p.add_argument("--panel", nargs="+", choices=tuple(panels(Path("."))), default=list(panels(Path("."))))
    args = p.parse_args()
    if args.phase == "predict":
        args.out.mkdir(parents=True, exist_ok=True)
        if not args.ud_index:
            p.error("--ud-index is required for prediction")
        predict(args)
    else:
        grade(args)
