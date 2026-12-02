"""Codex, 2026-12-02. Stage, replay, and grade frozen dialogue interventions."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import sys
from time import perf_counter


FDA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FDA))

from fda.core import Observation, State, digest
from fda.diagnosis import Hypothesis, evaluate
from fda.interventions import Replay, assess, coalition_values, exact_shapley
from fda.profiles import dialogue


HISTORY_INPUT = "2db30d2d1ec62bdd67c51bffad98d52952f13daf3753f03f16e969d6ebd93e61"
HISTORY_REFERENCE = "a4d8d7e3de5dae8e965fe36d0dc14554d0ec403c1bb1403cca0b27a7f6d399d4"
COHORT_SIZES = {"historical_positive": 181, "historical_unsupported": 128, "historical_39": 39}
FACTORIAL = {"baseline": (), "premise": ("premise",), "query": ("query",), "joint": ("premise", "query")}


def filehash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verified(path, expected):
    if filehash(path) != expected:
        raise ValueError(f"digest mismatch: {path.name}")
    return expected


def jsonlines(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def lookup(path):
    rows = jsonlines(path)
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"duplicate IDs: {path.name}")
    return result


def write_rows(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")


def write_json(path, value):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True)
        stream.write("\n")


def node(name, typ):
    return {"kind": "entity", "name": name, "type": typ}


def compose(op, graph):
    return {"kind": "operator", "operator": op, "args": [graph]}


def locate_graph(theme, location, types):
    location_node = node(location, types[location]) if location is not None else {"kind": "variable", "name": "哪里"}
    return {"kind": "event", "predicate": "located", "roles": {
        "theme": node(theme, types[theme]), "location": location_node,
    }}


def spans(text, record):
    """Validate each named participant against the original input characters."""
    if record["schema"] != 1 or not record.get("surface_rule"):
        raise ValueError("unversioned span annotation")
    values = {}
    for role, payload in record["roles"].items():
        lo, hi = payload["span"]
        val = payload["value"]
        if not (0 <= lo < hi <= len(text) and text[lo:hi] == val):
            raise ValueError("span annotation differs from source turn")
        values[role] = val
    if set(values) != ({"theme"} if record["kind"] == "query" else {"theme", "location"}):
        raise ValueError("span annotation has unsupported roles")
    return values


def typed_cards(turns, annotation, *, unsupported=False):
    """A locative effect projection compiled from independently marked source spans."""
    if annotation is None:
        return [], "QUERY_UNANNOTATED"
    query = spans(turns[-1], annotation["query"])
    theme = query["theme"]
    cards = []
    claim_turns = {} if unsupported else {row["turn"]: row for row in annotation["premises"]}
    if any(not 0 <= index < len(turns) - 1 for index in claim_turns):
        raise ValueError("premise projection is not earlier than the query")
    relations = {key: spans(turns[key], row) for key, row in claim_turns.items()}
    subjects = {row["theme"] for row in relations.values()} | {theme}
    places = {role["location"] for role in relations.values()}
    types = {n: "container" if n in subjects else "room" for n in places}
    types.update({n: "artifact" for n in subjects - places})
    types[theme] = "artifact"
    for index, names in relations.items():
        graph = locate_graph(names["theme"], names["location"], types)
        kind = claim_turns[index]["kind"]
        if kind == "correction":
            graph = compose("correction", graph)
        cards.append({"turn": index, "kind": kind, "graph": graph,
                      "source_rule": claim_turns[index]["surface_rule"]})
    cards.append({"turn": len(turns)-1, "kind": "query", "graph": compose("question", locate_graph(theme, None, types)),
                  "source_rule": annotation["query"]["surface_rule"]})
    if unsupported:
        return cards, "QUERY_ONLY_CONTROL"
    return cards, "SOURCE_SPANS_ALL" if len(claim_turns) == len(turns) - 1 else "PARTIAL_SOURCE_SPANS"


def legacy_card(graph, turn):
    if graph is None:
        return None
    op = graph.get("operator")
    leaf = graph["args"][0] if op in {"question", "correction"} and len(graph["args"]) == 1 else graph
    if leaf.get("predicate") != "located" or set(leaf.get("roles", {})) != {"theme", "location"}:
        return None
    roles = leaf["roles"]
    if not all(isinstance(value, str) for value in roles.values()):
        return None
    theme, location = roles["theme"], roles["location"]
    typed = locate_graph(theme, None if op == "question" else location, {theme: "artifact", location: "container"})
    return {"turn": turn, "kind": op if op == "correction" else "query" if op else "premise",
            "graph": compose(op, typed) if op else typed, "source_rule": "pinned-legacy-turn-reference"}


def prepare(args):
    build = args.history_build
    private = build / "semantic-learning-01/private"
    world = private / "custody/frozen"
    sealed_receipt = json.loads((world / "PUBLIC_CUSTODY.json").read_bytes())
    frozen_paths = {name: verified(world / name, sha) for name, sha in sealed_receipt["hashes"].items()}
    release = json.loads((args.research / "semantic-learning-01/RELEASE_MANIFEST.json").read_bytes())
    for label, name in (("inputs_sha256", "inputs.jsonl"), ("references_sha256", "references.jsonl")):
        if frozen_paths[name] != release["sealed"][label]:
            raise ValueError("sealed manifests disagree")
    sealed_answers = private / "custody/replay_candidate/answers.jsonl"
    historical_answers = private / "historical-sessions/ss01.jsonl"
    for path, expected_input in ((sealed_answers, frozen_paths["inputs.jsonl"]), (historical_answers, HISTORY_INPUT)):
        receipt = json.loads(path.with_suffix(".run.json").read_bytes())
        if (receipt["input_sha256"] != expected_input or receipt["route"] != "b" or receipt["budget"] != 2048
                or receipt["weights_sha256"] != release["weights_sha256"]):
            raise ValueError("archived dialogue custody differs from release")
        verified(path, receipt["answer_sha256"])

    archived = lookup(sealed_answers)
    inputs = lookup(world / "inputs.jsonl")
    refs = lookup(world / "references.jsonl")
    if archived.keys() != inputs.keys() or refs.keys() != inputs.keys():
        raise ValueError("sealed dialogue inventory membership differs")
    annotations = lookup(args.span_annotations)
    plan, key = [], []
    for identity, inp in inputs.items():
        steps = refs[identity]["reference"].get("turns", [])
        answer = steps[-1].get("answer", {}) if steps else {}
        mode = answer.get("mode")
        if mode not in {"last_location", "unknown"}:
            continue
        unsupported = mode == "unknown"
        cards, quality = typed_cards(inp["turns"], annotations.get(identity), unsupported=unsupported)
        if unsupported:
            for turn, step in enumerate(steps[:-1]):
                blocked = step.get("block_positive", {})
                terms = blocked.get("roles", {})
                if blocked.get("predicate") == "located" and set(terms) == {"theme", "location"}:
                    subject, place = terms["theme"], terms["location"]
                    if subject in inp["turns"][turn] and place in inp["turns"][turn]:
                        graph = locate_graph(subject, place, {subject: "artifact", place: "room"})
                        cards.append({"turn": turn, "kind": "forced_positive_control", "graph": graph,
                                      "source_rule": "pinned-blocked-reference-projection"})
        group = "historical_unsupported" if unsupported else "historical_positive"
        plan.append({**inp, "cards": cards, "cohort": group, "annotation_scope": quality})
        key.append({"id": identity, "answer": answer, "archived": archived[identity]["turns"],
                    "blocked": [row.get("block_positive") for row in steps], "cohort": group})

    past = build / "semantic-solver-01/private/sealed"
    before = build / "semantic-solver-02/private/offline-final/historical-39-final-exact-answers.json"
    baseline_receipt = json.loads((args.research / "semantic-solver-02/evidence/R06_MEMORY_FROZEN_WEIGHTS.json").read_bytes())
    verified(before, baseline_receipt["prediction_sha256"])
    verified(past / "inputs.jsonl", HISTORY_INPUT)
    verified(past / "references.jsonl", HISTORY_REFERENCE)
    past_answers = lookup(historical_answers)
    past_refs = lookup(past / "references.jsonl")
    past_inputs = lookup(past / "inputs.jsonl")
    ss02 = json.loads(before.read_bytes())["SS02_HYBRID"]
    for identity, old in ss02.items():
        earlier = past_refs[identity]["reference"]["turns"]
        if "answer" not in earlier[-1]:
            raise ValueError("historical39 question is not on the final turn")
        # Historical per-turn graph projections predate FDA. No answer value crosses into replay.
        cards = [card for index, row in enumerate(earlier) if (card := legacy_card(row.get("graph"), index))]
        plan.append({**past_inputs[identity], "cards": cards, "cohort": "historical_39",
                     "annotation_scope": "PINNED_GRAPH" if len(cards) == len(earlier) else "UNSUPPORTED_LEGACY_FRAME"})
        key.append({"id": identity, "answer": earlier[-1]["answer"], "archived": past_answers[identity]["turns"],
                    "baseline": old, "cohort": "historical_39"})
    if Counter(row["cohort"] for row in plan) != COHORT_SIZES:
        raise ValueError("historical dialogue counts differ from frozen custody")

    args.run.mkdir(parents=True, exist_ok=False)
    write_rows(args.run / "plan.jsonl", plan)
    write_rows(args.run / "judge.jsonl", key)
    write_json(args.run / "CUSTODY.json", {"sealed": frozen_paths, "historical_inputs_sha256": HISTORY_INPUT,
               "historical_references_sha256": HISTORY_REFERENCE, "ss02_predictions_sha256": filehash(before),
               "historical_predictions_sha256": filehash(historical_answers), "sealed_predictions_sha256": filehash(sealed_answers),
               "span_annotations_sha256": filehash(args.span_annotations), "plan_sha256": filehash(args.run / "plan.jsonl"),
               "judge_sha256": filehash(args.run / "judge.jsonl"), "cohorts": dict(COHORT_SIZES)})


def select_arms(case):
    cards = {row["turn"]: row for row in case["cards"]}
    last = len(case["turns"]) - 1
    arms = {"baseline": ({}, "full"), "restore": ({}, "full")}
    if last in cards:
        arms["query"] = ({last: cards[last]}, "full")
    if case["annotation_scope"] in {"SOURCE_SPANS_ALL", "PINNED_GRAPH"} and last in cards:
        arms["premise"] = ({i: r for i, r in cards.items() if i < last}, "full")
        arms["joint"] = (cards, "full")
        arms["sham"] = ({last: {"kind": "query"}}, "full")
        if repair := {i: r for i, r in cards.items() if r["kind"] == "correction"}:
            arms["correction_only"] = (repair, "full")
            repairs_without = {i: r for i, r in cards.items() if i not in repair}
            arms["correction_withheld"] = (repairs_without, "full")
            if case["cohort"] == "historical_39":
                arms["correction_existing_descriptor"] = ({i: dict(r, align_existing_descriptor=True)
                                                           for i, r in repair.items()}, "full")
        if case["cohort"] == "historical_positive":
            base_query = cards[last]["graph"]["args"][0]
            roles = base_query["roles"]
            # A variable in the wrong role cannot stand in for the requested theme's location.
            wrong = dict(cards[last], graph=compose("question", {**base_query, "roles": {
                "theme": roles["location"], "location": roles["theme"],
            }}), kind="negative-wrong-role")
            arms["wrong_role"] = ({**arms["premise"][0], last: wrong}, "full")
    if case["cohort"] == "historical_unsupported" and any(r["kind"] == "forced_positive_control" for r in cards.values()):
        arms["forced_positive_control"] = (cards, "full")
    return arms


def predict(args):
    from adapters.dialogue import stage_signals, start_session

    receipt = json.loads(args.frozen_receipt.read_bytes())
    if receipt["runtime_commit"] != "4124ac5a6c02c5b6a6d704c931a602df9872c003":
        raise ValueError("wrong frozen runtime")
    for rel, expected in receipt["runtime_blob_sha256"].items():
        verified(args.research.parent / rel, expected)
    for key in ("source", "overlay", "context_overlay"):
        verified(getattr(args, key), receipt["assets"][key])
    verified(args.checkpoint, receipt["checkpoint_sha256"])
    for name in ("semantic-conversion-02", "semantic-solver-01", "semantic-solver-02", "semantic-learning-01"):
        sys.path.insert(0, str(args.research / name))
    counts = Counter()

    def listen(event, _):
        if event.startswith("socket."):
            counts[event] += 1
            raise RuntimeError("dialogue diagnosis denied a network socket")

    sys.addaudithook(listen)
    from sl01.live import LearningEngine
    from sl01.params import SparseAdaGrad

    values = SparseAdaGrad.restore(json.loads(args.checkpoint.read_bytes()))
    engine = LearningEngine(args.source, overlay=args.overlay, context_overlay=args.context_overlay,
                            learned=values.weights, capture=False, knowledge=True)
    start = perf_counter()
    phase_turn_counts = Counter()
    assert all(connection.execute("PRAGMA query_only").fetchone()[0] == 1
               for connection in (engine.sources.parent, engine.sources.overlay))
    cases = jsonlines(args.plan)
    ids = set()
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            for case in cases:
                if set(case) != {"id", "turns", "cohort", "annotation_scope", "cards"} or case["id"] in ids:
                    raise ValueError("replay accepts unique prompt IDs and typed projection plans")
                ids.add(case["id"])
                arms = {}
                for arm, (cards, mode) in select_arms(case).items():
                    traces = start_session(engine, case["turns"], replacements=cards, mode=mode,
                                           frozen=receipt, arm=arm, case_id=case["id"])
                    phase_turn_counts[arm] += len(traces)
                    arms[arm] = {"turns": traces, "signals": stage_signals(traces)}
                # Pair the passive instrumentation modes on the same underlying request and state.
                if len(ids) % 11 == 1:
                    for mode in ("off", "counters"):
                        traces = start_session(engine, case["turns"], mode=mode,
                                               frozen=receipt, arm=mode, case_id=case["id"])
                        phase_turn_counts[mode] += len(traces)
                        arms[mode] = {"turns": traces, "signals": stage_signals(traces)}
                row = {k: case[k] for k in ("id", "cohort", "annotation_scope")}
                row["arms"] = arms
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    finally:
        engine.sources.close()
    write_json(args.output.with_suffix(".run.json"), {"seconds": perf_counter()-start, "cases": len(ids),
               "turns_by_arm": dict(phase_turn_counts), "plan_sha256": filehash(args.plan),
               "predictions_sha256": filehash(args.output), "frozen_receipt_sha256": filehash(args.frozen_receipt),
               "checkpoint_sha256": receipt["checkpoint_sha256"], "runtime_commit": receipt["runtime_commit"],
               "assets": receipt["assets"], "socket_attempts": dict(counts),
               "route": "b", "budget": 2048, "readonly_sqlite": True})


def legacy_result(wanted, observed):
    gold = wanted if isinstance(wanted, list) else [wanted]
    result = "correct" if observed in gold else "unknown" if observed is None else "wrong"
    return result, result == "correct"


def grade(args):
    sys.path.insert(0, str(args.research / "semantic-conversion-01/benchmark"))
    sys.path.insert(0, str(args.research / "semantic-learning-01/evaluation"))
    import score_frozen
    from freeze import fold
    score_frozen.UNKNOWN_CLEAN = {fold(x) for x in score_frozen.UNKNOWN}

    custody = json.loads((args.run / "CUSTODY.json").read_bytes())
    results = args.run / "replays.jsonl"
    receipt = json.loads(results.with_suffix(".run.json").read_bytes())
    if receipt["plan_sha256"] != custody["plan_sha256"]:
        raise ValueError("prediction used a different input-only plan")
    verified(args.run / "judge.jsonl", custody["judge_sha256"])
    verified(results, receipt["predictions_sha256"])
    out = defaultdict(lambda: defaultdict(Counter))
    judges, cases = lookup(args.run / "judge.jsonl"), lookup(results)
    if judges.keys() != cases.keys():
        raise ValueError("predictions and references differ in membership")
    custody_hash = filehash(args.run / "CUSTODY.json")
    annotations = []
    pipeline = dialogue()
    protocol = filehash(Path(__file__))
    timings = defaultdict(list)
    for identity, case in cases.items():
        key = judges[identity]
        cohort = case["cohort"]
        if key["cohort"] != cohort:
            raise ValueError("cohort identity changed during replay")
        summary = out[cohort]
        summary["annotation"][case["annotation_scope"]] += 1
        old = cohort == "historical_39"
        stale_regression = False
        arms = case["arms"]
        history, measured = key["archived"], arms["baseline"]["turns"]
        if len(history) != len(measured):
            raise ValueError("turn inventory differs from archive")
        hist_match = all(all(left[k] == right["outcome"][k] for k in ("state", "status", "answer"))
                         for left, right in zip(history, measured, strict=True))
        summary["archive_parity"]["matched" if hist_match else "mismatched"] += 1
        baseline = arms["baseline"]["signals"]
        q = baseline["question_graphs_retained"] > 0
        p = baseline["positive_claims_observed"] > 0
        summary["baseline_frontier"][f"question_graph={q};positive_premise={p}"] += 1
        for stage in ("query_retrieval_attempted", "query_support_observed", "answer_emitted", "parser_limit"):
            summary["baseline_progress"][stage] += int(baseline[stage])
        summary["premise_attempts"].update(baseline["premise_attempt_outcomes"])
        invariant = digest([custody_hash, protocol, receipt["frozen_receipt_sha256"], "b", 2048, identity])
        versions, interventions = {}, {}
        for arm, data in arms.items():
            turns = data["turns"]
            actual = turns[-1]["outcome"]["answer"]
            outcome, passed = legacy_result(key["answer"], actual) if old else score_frozen.answer_result(key["answer"], actual, fold)
            summary["scores:" + arm][outcome] += 1
            summary["retrieval:" + arm].update(data["signals"]["query_reasons"])
            summary["premise_attempts:" + arm].update(data["signals"]["premise_attempt_outcomes"])
            if data["signals"]["query_retrieval_attempted"]:
                summary["joint_stage_counts:" + arm]["retrieval_attempted"] += 1
            if data["signals"]["query_support_observed"]:
                summary["joint_stage_counts:" + arm]["has_support"] += 1
            for turn in turns[:-1]:
                counts = turn["counts"]
                if "diagnostic_surface_blocked" in counts:
                    signal = f"has_frame_form={counts['diagnostic_surface_has_frame_form']};surface_blocked={counts['diagnostic_surface_blocked']}"
                    summary["premise_surface:" + arm][signal] += 1
                if align := counts.get("descriptor_alignment"):
                    summary["descriptor_alignment:" + arm][align] += 1
            target = bool(passed)
            factors = FACTORIAL.get(arm, ()) if arm in {"off", "counters", "restore", "sham", *FACTORIAL} else (arm,)
            if arm == "correction_existing_descriptor":
                factors = ("correction_graph", "existing_descriptor")
            versions[arm] = Replay(identity, invariant, factors, target, float(not target),
                                   digest([note["outcome_sha256"] for note in turns]),
                                   f"{identity}/{arm}")
        for arm in arms.keys() - {"baseline", "restore", "sham", "off", "counters"}:
            interventions[arm] = assess(versions["baseline"], versions[arm], versions["restore"], sham=versions.get("sham"))
            summary["assessment:" + arm][interventions[arm]["status"]] += 1
        for mode in ("off", "counters", "restore", "sham"):
            if member := versions.get(mode):
                summary["trace_or_control_parity:" + mode]["matched" if member.outcome_hash == versions["baseline"].outcome_hash else "mismatched"] += 1
        if "off" in arms:
            for mode in ("off", "counters", "baseline"):
                timings[mode].extend(t["elapsed_ms"] for t in arms[mode]["turns"])
        if FACTORIAL.keys() <= versions.keys() and all(interventions[arm]["status"] not in {"RESTORE_MISMATCH", "SHAM_CHANGED_OUTCOME"} for arm in ("query", "premise", "joint")):
            table = coalition_values((versions[arm] for arm in FACTORIAL), ("premise", "query"), value="target")
            combo = tuple(int(versions[arm].target_pass) for arm in FACTORIAL)
            summary["factorial"][str(combo)] += 1
            for factor, value in exact_shapley(table, ("premise", "query")).items():
                summary["factorial_shapley_sum"][factor] += value

        if old:
            was, _ = legacy_result(key["answer"], key["baseline"][-1]["answer"])
            now, _ = legacy_result(key["answer"], history[-1]["answer"])
            summary["archive_transition"][f"{was}:{now}"] += 1
            if was == "unknown" and now == "wrong":
                stale_regression = True
                summary["correction_subset"]["cases"] += 1
                scan = measured[-2] if len(measured) > 1 else None
                if scan and scan["counts"]["parser_retained"] == 0:
                    summary["correction_subset"]["no_retained_correction_turn_interpretation"] += 1
                if scan and scan["outcome"]["state"]["revision_after"] == scan["outcome"]["state"]["revision_before"]:
                    summary["correction_subset"]["correction_revision_unchanged"] += 1
                if scan and scan["world_before_sha256"] == scan["world_after_sha256"]:
                    summary["correction_subset"]["correction_world_unchanged"] += 1
                support = [link for branch in measured[-1]["outcome"]["question"]["hypotheses"]
                           if history[-1]["answer"] in branch["values"] for link in branch["support"]]
                if support and all(l["turn"] == "turn-000001" for l in support):
                    summary["correction_subset"]["all_answer_support_from_first_turn"] += 1
                for arm in ("correction_only", "correction_withheld", "correction_existing_descriptor", "joint"):
                    if arm in interventions:
                        summary["correction_subset"][arm + ":" + interventions[arm]["status"]] += 1
        elif cohort == "historical_unsupported":
            for arm, obj in arms.items():
                if obj["signals"]["positive_claims_observed"]:
                    summary["blocked_control"][arm + ":observed_positive_claim"] += 1
        want_answer = cohort != "historical_unsupported"
        admitted_premise = bool(baseline["premise_attempt_outcomes"].get("APPLIED"))
        evidence = f"{identity}/baseline"
        stages = [
            Observation("premise_parse", State.FAIL if stale_regression else State.PASS if admitted_premise else State.UNKNOWN,
                        "NO_RETAINED_CORRECTION_INTERPRETATION" if stale_regression else "UPSTREAM_PREMISE_PARSE", "observed prior turns", (evidence,)),
            Observation("premise_update", State.FAIL if stale_regression else State.PASS if p else State.FAIL if want_answer else State.NA,
                        "STALE_PREMISE" if stale_regression else "F16" if not p else "POSITIVE_PREMISE_OBSERVED", "retained session state", (evidence,)),
            Observation("query_parse", State.PASS if q else State.FAIL if want_answer else State.NA,
                        "NO_RETAINED_QUESTION_GRAPH" if not q else "RETAINED_QUESTION_GRAPH", "retained graph set", (evidence,)),
            Observation("retrieve", State.PASS if baseline["query_support_observed"] else State.FAIL if baseline["query_retrieval_attempted"] and want_answer else State.NA,
                        "QUERY_SUPPORT", "frozen memory hypotheses", (evidence,)),
            Observation("derive", State.PASS if baseline["answer_emitted"] else State.UNKNOWN,
                        "QUERY_VALUES", "frozen answer projection", (evidence,)),
            Observation("realize", State.PASS if versions["baseline"].target_pass else State.FAIL,
                        "ORIGINAL_SCORER", "frozen answer comparator", (evidence,)),
        ]
        hypotheses = []
        if not q and want_answer:
            hypotheses.append(Hypothesis("F08", "question representation absent from retained results", (evidence,)))
        rebind = interventions.get("correction_existing_descriptor")
        if rebind and stale_regression:
            hypotheses.append(Hypothesis("F16", "correction parser-to-memory record with prior matching descriptor", (evidence,), experiment=rebind))
        diagnosis = evaluate(pipeline, stages, hypotheses)
        for symptom in diagnosis["frontier"]:
            summary["observed_dag_frontier"][symptom["stage"]] += 1
        if want_answer and not versions["baseline"].target_pass:
            summary["confirmed_primary"][diagnosis["primary_cause"]] += 1
            summary["confirmed_nonexclusive"].update(diagnosis["supported_causes"])
        annotations.append({"id": identity, "cohort": cohort, "archive_match": hist_match,
                            "baseline": baseline, "annotation_scope": case["annotation_scope"],
                            "interventions": interventions, "diagnosis": diagnosis})
    write_rows(args.run / "cause_evidence.jsonl", annotations)
    distributions = {key: {"turns": len(v), "p50_ms": sorted(v)[round((len(v)-1)*.5)],
                           "p95_ms": sorted(v)[round((len(v)-1)*.95)]} for key, v in timings.items()}
    aggregate = {"schema": "fda.dialogue.v1", "cohorts": out, "scope_sizes": COHORT_SIZES,
                 "custody_sha256": custody_hash, "replays_sha256": receipt["predictions_sha256"], "run": receipt,
                 "cause_evidence_sha256": filehash(args.run / "cause_evidence.jsonl"), "matched_mode_runtime": distributions,
                 "private_trace_bytes": results.stat().st_size}
    write_json(args.aggregate, aggregate)
    print(json.dumps({"scope_sizes": COHORT_SIZES, "prediction_seconds": receipt["seconds"],
                      "cohorts": {k:{name: v for name, v in values.items()
                                    if name in {"archive_parity", "factorial", "baseline_frontier", "correction_subset"}}
                                  for k, values in out.items()}}, ensure_ascii=False))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="step", required=True)
    for key, fn, paths in (
        ("prepare", prepare, ("history-build", "research", "span-annotations", "run")),
        ("predict", predict, ("research", "frozen-receipt", "source", "overlay", "context-overlay", "checkpoint", "plan", "output")),
        ("grade", grade, ("research", "run", "aggregate")),
    ):
        opt = subs.add_parser(key)
        opt.set_defaults(callback=fn)
        for path in paths:
            opt.add_argument("--" + path, type=Path, required=True)
    arguments = parser.parse_args()
    arguments.callback(arguments)
