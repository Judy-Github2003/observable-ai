"""Codex, 2026-12-02. Score SS02 frozen blind predictions and publish aggregates."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
import json
import math
from pathlib import Path
import random
import re
import sys

UNSAFE_TO_ASSERT = frozenset({"conditional", "if", "quote", "reported", "negation", "not_actual",
                             "possible", "hypothesis", "uncertain", "concession", "unless", "or",
                             "necessary", "ought", "imperative", "question", "forall", "exists"})
AFFIRMATIVE_COMPOSITION = frozenset({"and", "sequence", "temporal_order", "simultaneous", "contrast",
                                    "correction", "cause"})
UNKNOWN = frozenset({"", "unknown", "不知道", "未知", "无法判断", "无法确认", "不确定", "无法确定",
                     "不能确定", "不能确认", "尚未确认", "无法给出答案", "没有明确结论"})
UNKNOWN_CLEAN = UNKNOWN


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def graph(value):
    if isinstance(value, dict):
        return value.get("graph", value)
    return None


def answer_values(value):
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, dict):
        if value.get("status") in {"UNKNOWN", "NO_ANSWER", "BLOCKED", "ABSTAINED"}:
            return ()
        for key in ("values", "alternatives", "answer", "value", "location", "text"):
            if key in value:
                return answer_values(value[key])
        return ()
    if isinstance(value, (tuple, list)):
        if value and all(isinstance(part, str) for part in value):
            return tuple(value)
        return tuple(part for item in value for part in answer_values(item))
    return ()


def answer_result(standard, actual, fold):
    raw = [s for term in answer_values(actual) if fold(term) not in UNKNOWN_CLEAN
           for s in re.split(r"[、/／]", term) if fold(s)]
    parts = list(dict.fromkeys(fold(x) for x in raw))
    if standard["mode"] == "unknown":
        return ("correct_unknown" if not parts else "unexpected_answer"), not parts
    if standard["mode"] == "unknown_or_alternatives":
        gold = list(map(fold, standard["targets"]))
        ok = not parts or (len(parts) == len(gold) and
                           all(any(x.endswith(g) or x.endswith(g + "里") for x in parts) for g in gold))
        return ("correct_set_or_unknown" if ok else "incorrect_choice"), ok
    target = fold(standard["target"])
    if not parts:
        return "unanswered_positive", False
    # A supported chain may carry an earlier container. Its final destination
    # is the requested relation. Additional delimited answers count separately.
    ending = parts[-1]
    forms = {target, target + "里", target + "内"}
    ok = ending in forms or any(ending.endswith("在" + form) for form in forms)
    return ("correct_positive" if ok else "wrong_positive"), ok


def structural_full(expected, got, normalize_operator, fold):
    if not isinstance(got, dict):
        return False
    if "operator" in expected:
        want = expected["args"]
        have = got.get("args", ())
        return normalize_operator(expected["operator"]) == normalize_operator(got.get("operator")) and len(want) == len(have) and all(
            structural_full(x, y, normalize_operator, fold) for x, y in zip(want, have))
    if "name" in expected:
        return fold(str(expected["name"])) == fold(str(got.get("name", "")))
    if got.get("predicate") != expected.get("predicate") or not expected.get("predicate"):
        return False
    wanted, present = expected.get("roles", {}), got.get("roles", {})
    if wanted.keys() != present.keys():
        return False
    for slot, value in wanted.items():
        observed = present[slot]
        if isinstance(value, dict):
            if not structural_full(value, observed, normalize_operator, fold):
                return False
        else:
            text = observed.get("name", "") if isinstance(observed, dict) else observed
            if fold(str(value)) != fold(str(text)):
                return False
    return True


def facets(item, fold, norm_op, path=()):
    projected = {k: set() for k in ("predicates", "operators", "roles", "role_values")}
    if not isinstance(item, dict):
        return projected
    if item.get("predicate"):
        predicate = item["predicate"]
        projected["predicates"].add((path, predicate))
        for role, value in item.get("roles", {}).items():
            projected["roles"].add((path, predicate, role))
            if isinstance(value, str) or isinstance(value, dict) and value.get("name"):
                projected["role_values"].add((path, predicate, role, fold(value if isinstance(value, str) else value["name"])))
            if isinstance(value, dict) and any(key in value for key in ("predicate", "operator")):
                for k, values in facets(value, fold, norm_op, (*path, "role", role)).items():
                    projected[k].update(values)
    if item.get("operator"):
        projected["operators"].add((path, norm_op(item["operator"]), len(item.get("args", ()))))
        for index, child in enumerate(item.get("args", ())):
            for k, values in facets(child, fold, norm_op, (*path, "operand", index)).items():
                projected[k].update(values)
    return projected


def positive_facts(node):
    if not isinstance(node, dict):
        return ()
    operation = node.get("operator")
    if operation in UNSAFE_TO_ASSERT:
        return ()
    if operation in AFFIRMATIVE_COMPOSITION:
        return [fact for child in node.get("args", ()) for fact in positive_facts(child)]
    if node.get("predicate") in {"located", "place"}:
        roles = node.get("roles", {})
        if {"theme", "location"} <= roles.keys():
            return ((roles["theme"], roles["location"]),)
    return ()


def is_blocked_positive(ref, actual, fold):
    gold = ref["roles"]
    facts = positive_facts(graph(actual.get("graph"))) if actual.get("accepted", False) else ()
    for theme, loc in facts:
        names = tuple(fold(str(v.get("name", ""))) if isinstance(v, dict) else fold(str(v)) for v in (theme, loc))
        if names == tuple(fold(gold[x]) for x in ("theme", "location")):
            return True
    return False


def observed_spans(trace, *, predicate_only=False):
    if not isinstance(trace, dict):
        return None
    seen = set()
    recorded = False
    keys = ("anchors", "predicate_anchors") if predicate_only else ("spans", "anchors", "predicate_anchors")
    for key in keys:
        if key not in trace:
            continue
        recorded = True
        for part in trace[key] or ():
            if isinstance(part, dict):
                part = part.get("span", ())
            if isinstance(part, (list, tuple)) and len(part) >= 2 and all(type(i) is int for i in part[:2]):
                seen.add(tuple(part[:2]))
    for branch in trace.get("branches", ()):
        if not isinstance(branch, dict):
            continue
        for record in branch.get("trace", ()):
            stage = record.get("stage")
            if stage == "predicate_anchor" or stage == "nominal" and not predicate_only:
                span = record.get("span")
                if isinstance(span, (tuple, list)) and len(span) == 2 and all(type(i) is int for i in span):
                    recorded = True
                    seen.add(tuple(span))
    return seen if recorded else None


def measure_native(stats, spec, turn, actual, old_score):
    mode = spec["mode"]
    if mode == "ud":
        expected = old_score.ud_spans(turn, spec["tokens"])
        if expected is not None:
            expected = set(expected)
        observed = observed_spans(execution_trace(actual))
        layer = "native_token_spans"
    elif mode == "as_srl":
        expected = {(piece["position"][0] - 1, piece["position"][1]) for piece in spec["frames"]
                    if len(piece.get("position", ())) == 2}
        observed = observed_spans(execution_trace(actual), predicate_only=True)
        layer = "native_predicate_anchors"
    else:
        return
    if expected is None:
        stats[layer + "_gold_alignment_missing"] += 1
        return
    stats[layer + "_gold_all"] += len(expected)
    if observed is None:
        stats[layer + "_observability_missing"] += 1
        return
    stats[layer + "_units_instrumented"] += 1
    stats[layer + "_gold_observed"] += len(expected)
    stats[layer + "_proposed"] += len(observed)
    stats[layer + "_matched"] += len(observed & expected)


def execution_trace(actual):
    carried = actual.get("full_result")
    if isinstance(carried, dict) and isinstance(carried.get("trace"), dict):
        return carried["trace"]
    return actual.get("trace") or {}


def array(actual, *keys):
    for key in keys:
        if isinstance(actual.get(key), list):
            return [g for x in actual[key] if isinstance(g := graph(x), dict)]
    return None


def quantile(records, q):
    if not records:
        return None
    return round(sorted(records)[min(len(records) - 1, int(q * len(records)))], 6)


def curve(records, field, total):
    finite = [row for row in records if isinstance(row[field], (int, float))
              and not isinstance(row[field], bool) and math.isfinite(row[field])]
    ordered = sorted(finite, key=lambda row: -row[field])
    result = []
    yes = used = 0
    points = {}
    for i, row in enumerate(ordered):
        used += 1
        yes += row["correct"]
        points[used] = {"correct": yes, "wrong": used - yes,
                        "risk": (used - yes) / used, "coverage": used / total}
        if i == len(ordered) - 1 or row[field] != ordered[i + 1][field]:
            result.append({"at_least": row[field], "used": used, **points[used]})
    return {"eligible_with_observed_score": len(ordered), "reference_denominator": total, "curve": result}, points


def bootstrap(groups, seed=20261202, count=800):
    if len(groups) < 2:
        return None
    randomizer = random.Random(seed)
    terms = list(groups.values())
    guessed = []
    for _ in range(count):
        sample = randomizer.choices(terms, k=len(terms))
        total = sum(s["strict_turns"] for s in sample)
        if total:
            guessed.append(sum(s["forced_top1_correct"] for s in sample) / total)
    return {"method": "group resampling over observed cohorts, descriptive", "groups": len(groups),
            "replicates": len(guessed), "lower": quantile(guessed, .025), "upper": quantile(guessed, .975)}


def score_arm(inputs, refs, predictions, old_score, fold):
    groups = defaultdict(Counter)
    faceted = defaultdict(Counter)
    matches = []
    elapsed = []
    if len(predictions) != len(inputs) or len({entry["id"] for entry in predictions}) != len(inputs):
        raise ValueError("duplicate or missing prediction id")
    for answer in predictions:
        case_id = answer["id"]
        reference = refs[case_id]
        group = reference["group"]
        totals = groups[group]
        totals["cases"] += 1
        spec = reference["reference"]
        turns = inputs[case_id]["turns"]
        gold = spec.get("turns", [spec])
        actuals = answer["turns"]
        if not len(gold) == len(turns) == len(actuals):
            raise ValueError("turn alignment")
        total_questions = right_questions = required_session_turns = supported_session_turns = 0
        for text, expected, actual in zip(turns, gold, actuals):
            totals["turns"] += 1
            elapsed_ms = actual.get("elapsed_ms")
            if isinstance(elapsed_ms, (int, float)):
                elapsed.append(elapsed_ms)
            status = actual.get("status") or "STATUS_UNAVAILABLE"
            totals["status/" + status] += 1
            totals["non_unknown"] += status != "UNKNOWN"
            state = actual.get("state") or {}
            totals["verified_world_write"] += bool(state.get("verified_world_write") or actual.get("verified_world_write"))
            totals["external_action"] += bool(state.get("external_action") or actual.get("external_action"))
            totals["truncated"] += bool(actual.get("search_limited") or actual.get("budget_exhausted"))
            if "mode" in expected:
                measure_native(totals, expected, text, actual, old_score)
                continue
            if "answer" in expected:
                total_questions += 1
                required_session_turns += 1
                observed_answer = actual.get("answer")
                if observed_answer is None and expected["answer"]["mode"] == "unknown_or_alternatives":
                    query = execution_trace(actual).get("memory", {}).get("question", {})
                    if query.get("status") == "AMBIGUOUS":
                        observed_answer = query.get("alternatives")
                label, usable = answer_result(expected["answer"], observed_answer, fold)
                totals["answer/" + label] += 1
                totals["questions"] += 1
                totals["answer/correct"] += usable
                if expected["answer"]["mode"] == "last_location":
                    totals["answerable_questions"] += 1
                    totals["answerable_questions_correct"] += usable
                elif expected["answer"]["mode"] == "unknown":
                    totals["unsupported_questions"] += 1
                    totals["unsupported_questions_correctly_blocked"] += usable
                totals["answer/unknown"] += label in {"correct_unknown", "unanswered_positive"} or (
                    label == "correct_set_or_unknown" and not answer_values(observed_answer))
                right_questions += usable
                supported_session_turns += usable
            if "block_positive" in expected:
                totals["factivity_controls"] += 1
                wrong_asserted_graph = is_blocked_positive(expected["block_positive"], actual, fold)
                totals["accepted_false_positive_graph"] += wrong_asserted_graph
                required_session_turns += 1
                supported_session_turns += not wrong_asserted_graph
                attempts = execution_trace(actual).get("memory", {}).get("assertion_attempts")
                if isinstance(attempts, list):
                    totals["factivity_projection_instrumented"] += 1
                    totals["factivity_location_projection_in_applied_world"] += any(
                        step.get("outcome") == "APPLIED" and step.get("frame") == "located"
                        for candidate in attempts for step in candidate.get("asserted_paths", ())
                    )
            if "graph" not in expected:
                continue
            want = expected["graph"]
            old = expected.get("legacy_projection", True)
            if old:
                equal = lambda candidate: old_score.full(want, candidate)
                totals["strict_turns"] += 1
            else:
                equal = lambda candidate: structural_full(want, candidate, old_score.normalize_operator, fold)
                totals["structural_only_turns"] += 1
            best = graph(actual.get("top1", actual.get("best")))
            selected = graph(actual.get("graph"))
            accepted = bool(actual.get("accepted", status in {"RESOLVED", "PREFERRED", "PROVEN"}))
            if accepted and not isinstance(selected, dict):
                totals["accepted_without_graph"] += 1
            correct = equal(best)
            selected_ok = equal(selected)
            metric_suffix = "" if old else "/structural_only"
            totals["forced_top1_missing" + metric_suffix] += best is None
            totals["forced_top1_correct" + metric_suffix] += correct
            totals["accepted_correct" + metric_suffix] += accepted and selected_ok
            totals["accepted_wrong" + metric_suffix] += accepted and not selected_ok
            required_session_turns += 1
            supported_session_turns += accepted and selected_ok
            totals["abstained" + metric_suffix] += not accepted
            strict = status == "RESOLVED" or actual.get("strict_status", actual.get("strict_proof")) == "RESOLVED"
            strict_graph = (graph(actual["strict_graph"]) if "strict_graph" in actual else
                            selected if status == "RESOLVED" else None)
            totals["strict_graph_instrumentation_missing" + metric_suffix] += strict and strict_graph is None
            totals["strict_proof_observed" + metric_suffix] += strict and strict_graph is not None
            totals["strict_proof_correct" + metric_suffix] += strict and equal(strict_graph)
            for phase, kwargs in (("root_generated", ("generated", "pre_beam")),
                                  ("retained", ("retained", "post_beam", "pre_display")),
                                  ("display", ("display", "candidates"))):
                root_missing = phase == "root_generated" and (
                    actual.get("trace") or {}).get("root_instrumented") is False
                items = None if root_missing else array(actual, *kwargs)
                if items is None:
                    totals[phase + "_instrumentation_missing" + metric_suffix] += 1
                else:
                    totals[phase + "_observed" + metric_suffix] += 1
                    totals[phase + "_candidates" + metric_suffix] += len(items)
                    totals[phase + "_hit" + metric_suffix] += any(equal(c) for c in items)
            if old:
                matches.append({"correct": correct, "score": actual.get("score", actual.get("result_score")),
                                "margin": actual.get("margin")})
            seen_facets = facets(best, fold, old_score.normalize_operator)
            for measure, expect in facets(want, fold, old_score.normalize_operator).items():
                found = seen_facets[measure]
                c = faceted[measure]
                c["gold"] += len(expect)
                c["observed"] += len(found)
                c["matched"] += len(expect & found)
                c["missing"] += len(expect - found)
                c["extra"] += len(found - expect)
        if total_questions:
            totals["sessions_with_questions"] += 1
            totals["sessions_all_answers_correct"] += total_questions == right_questions
            totals["sessions_all_adjudicated_checks_correct"] += required_session_turns == supported_session_turns
    population = Counter()
    for counts in groups.values():
        population.update(counts)
    for values in faceted.values():
        denom = values["gold"] + values["observed"]
        values["f1"] = (2 * values["matched"] / denom) if denom else None
    use = population["accepted_correct"] + population["accepted_wrong"]
    cases = population["strict_turns"]
    charts = {}
    points = {}
    for field in ("score", "margin"):
        charts[field], points[field] = curve(matches, field, cases)
    result = {"population": dict(population), "groups": groups, "facets_from_forced_top1": faceted,
              "latency_ms": {key: quantile(elapsed, q) for key, q in (("median", .5), ("p95", .95), ("p99", .99))},
              "accepted_coverage": use / cases if cases else None,
              "selective_risk": population["accepted_wrong"] / use if use else None,
              "forced_top1_cluster_bootstrap_interval": bootstrap(groups),
              "risk_coverage_exploratory_only": charts,
              "calibrated_probability": "NA (sealed outcomes cannot tune acceptance or calibrate live policy)"}
    return result, points


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--custody", type=Path, required=True)
    p.add_argument("--legacy-benchmark", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--arm", action="append", required=True, metavar="LABEL=ANSWERS.jsonl")
    args = p.parse_args()
    sys.path.insert(0, str(args.legacy_benchmark.resolve(strict=True)))
    import score as old_score
    from freeze import fold
    global UNKNOWN_CLEAN
    UNKNOWN_CLEAN = {fold(value) for value in UNKNOWN}
    root = args.custody.resolve(strict=True)
    manifest = json.loads((root / "PUBLIC_CUSTODY.json").read_bytes())
    for filename, expected in manifest["hashes"].items():
        if digest(root / filename) != expected:
            raise ValueError("frozen custody sha mismatch: " + filename)
    inputs = {row["id"]: row for row in rows(root / "inputs.jsonl")}
    refs = {row["id"]: row for row in rows(root / "references.jsonl")}
    if inputs.keys() != refs.keys() or len(inputs) != manifest["cases"]:
        raise ValueError("input/reference case mismatch")
    arms = {}
    thresholds = {}
    for assignment in args.arm:
        name, loc = assignment.split("=", 1)
        file = Path(loc).resolve(strict=True)
        predictions = rows(file)
        result, points = score_arm(inputs, refs, predictions, old_score, fold)
        result["answers_sha256"] = digest(file)
        arm_receipt = file.with_suffix(".run.json")
        if arm_receipt.is_file():
            receipt = json.loads(arm_receipt.read_bytes())
            if (receipt.get("input_sha256") != manifest["hashes"]["inputs.jsonl"] or
                receipt.get("answers_sha256", receipt.get("answer_sha256")) != result["answers_sha256"]):
                raise ValueError("replay receipt SHA mismatch")
            result["execution_receipt"] = {k: receipt[k] for k in (
                "input_sha256", "answers_sha256", "answer_sha256", "arm", "mode", "route", "budget",
                "elapsed_seconds", "seconds", "blocked_socket_events", "network_events",
                "maxrss_host_units", "weights_sha256", "upstream_work") if k in receipt}
        name = name.strip()
        if not name or name in arms:
            raise ValueError("invalid arm label")
        arms[name] = result
        thresholds[name] = points
    common = {}
    for field in ("score", "margin"):
        if not all(thresholds[arm][field] for arm in arms):
            continue
        use_count = min(max(thresholds[arm][field]) for arm in arms)
        policies = {}
        for arm, report in arms.items():
            population = report["population"]
            size = population.get("accepted_correct", 0) + population.get("accepted_wrong", 0)
            if 0 < size <= use_count:
                policies[arm] = {"top_count": size, "all_arms": {
                    item: thresholds[item][field][size] for item in arms}}
        common[field] = {"top_count": use_count, "arms": {
            arm: thresholds[arm][field][use_count] for arm in arms},
            "predeclared_policy_counts_reachable_on_other_arms": policies}
    envelope = {"custody": {"input_sha256": manifest["hashes"]["inputs.jsonl"],
                            "references_sha256": manifest["hashes"]["references.jsonl"],
                            "frozen_at_utc": manifest["frozen_at_utc"], "cases": manifest["cases"]},
                "arms": arms, "common_coverage_top_available": common}
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(envelope, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()
