"""Score frozen references, strictly separating full graphs, native layers and status.

Codex, 2026-12-02. This is evaluator-only. No student dependency may import it.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from math import ceil, sqrt
from pathlib import Path
from statistics import median
import sys

from freeze import digest, file_sha, fold, read_lines


OPERATORS = {
    "not": "negation", "if": "conditional", "because": "cause",
    "and_then": "before", "sequence": "before", "simultaneous": "overlap",
}
ROLE_NAMES = {"ARG0": {"agent", "experiencer", "holder", "source", "pledgor"},
              "ARG1": {"theme", "patient", "stimulus", "content", "pledged_asset"},
              "ARG2": {"recipient", "destination", "location", "pledgee", "source", "beneficiary"},
              "ARGM-TMP": {"time"}, "ARGM-LOC": {"location"}, "ARGM-MNR": {"manner"},
              "ARGM-CAU": {"cause"}}
FINANCIAL_EVENTS = {"股权质押": "pledge", "质押": "pledge", "股权冻结": "freeze-assets",
                    "股权解冻": "lift-freeze", "股权增持": "increase-holding",
                    "股东增持": "increase-holding", "股权减持": "reduce-holding",
                    "股东减持": "reduce-holding"}
FINANCIAL_ROLES = {"质押方": "pledgor", "出质方": "pledgor", "质押权人": "pledgee",
                   "质权人": "pledgee", "质押股票": "pledged_asset", "质押股数": "pledged_asset"}


def graph_nodes(graph):
    if isinstance(graph, dict):
        yield graph
        for part in (*graph.get("args", ()), *graph.get("roles", {}).values()):
            yield from graph_nodes(part)


def name(arg):
    if isinstance(arg, str):
        return arg
    if not arg:
        return None
    return arg.get("name")


def normalize_operator(value):
    return OPERATORS.get(value, value)


def full(expected, got):
    """Equality for the teacher-specified graph projection (scope, predicate and role identity)."""
    if not isinstance(got, dict):
        return False
    if "operator" in expected:
        actual = got.get("args", [])
        arguments = expected["args"]
        return (normalize_operator(got.get("operator")) == normalize_operator(expected["operator"])
                and len(actual) == len(arguments) and all(full(e, g) for e, g in zip(arguments, actual)))
    if expected.get("predicate") != got.get("predicate"):
        return False
    want, have = expected.get("roles", {}), got.get("roles", {})
    if expected["predicate"] == "see" and "agent" in want:
        want = {("experiencer" if role == "agent" else role): actor for role, actor in want.items()}
    return set(want) == set(have) and all(fold(name(have[k]) or "") == fold(v) for k, v in want.items())


def facets(counters, target, actual, metric):
    expected, predicted = set(target), set(actual)
    counters[metric + "_gold"] += len(expected)
    counters[metric + "_predicted"] += len(predicted)
    counters[metric + "_correct"] += len(expected & predicted)
    counters[metric + "_exact"] += bool(expected) and expected == predicted


def parse_symbols(trace):
    return {tuple(s) for s in trace.get("spans", [])} | {
        (l, h) for l, h, _ in trace.get("anchors", [])}


def ud_spans(text, tokens):
    text = "".join(text.split())
    pos = 0
    spans = []
    for _, word, part, _, _ in tokens:
        low = text.find(word, pos)
        if low == -1:
            return None
        high = low + len(word)
        if part != "PUNCT":
            spans.append((low, high))
        pos = high
    return spans


def native_as_srl(counters, gold, result, text, forms):
    clean_text = "".join(text.split())
    anchors = [(l, h, frame) for l, h, frame in result["trace"].get("anchors", [])]
    selected = {node["predicate"] for node in graph_nodes(result.get("graph")) if "predicate" in node}
    target_pred = {(rng[0] - 1, rng[1]) for g in gold["frames"] if len(rng := g["position"]) == 2}
    pred_found = {(l, h) for l, h, _ in anchors}
    pred_selected = {(l, h) for l, h, frame in anchors if frame in selected}
    counters["predicate_anchor_gold"] += len(target_pred)
    counters["predicate_candidate_hits"] += len(target_pred & pred_found)
    counters["predicate_selected_hits"] += len(target_pred & pred_selected)
    target_roles, candidate_roles, selected_roles = set(), set(), set()
    for native in gold["frames"]:
        mark = tuple(native["position"])
        for arg in native["arguments"]:
            tag = arg["role"].upper()
            tag = "ARG" + tag[1:] if tag.startswith("A") and not tag.startswith("ARG") else tag
            labels = ROLE_NAMES.get(tag)
            if not labels:
                continue
            target_roles.add((mark, tag, tuple(arg["position"])))
            for option in result.get("candidates", []):
                matching = [node for node in graph_nodes(option.get("graph")) if
                            native["pred"] in forms.get(node.get("predicate"), ())]
                if len(matching) != 1:  # cannot credit a role if event anchor is ambiguous
                    continue
                for role, bound in matching[0].get("roles", {}).items():
                    value = name(bound)
                    if role not in labels or not value or clean_text.count(value) != 1:
                        continue
                    start = clean_text.find(value) + 1
                    key = (mark, tag, (start, start + len(value) - 1))
                    candidate_roles.add(key)
                    if option.get("graph") == result.get("graph"):
                        selected_roles.add(key)
    facets(counters, target_roles, selected_roles, "aligned_role")
    counters["aligned_role_candidate_hits"] += len(target_roles & candidate_roles)


def native_finance(counters, gold, result):
    events = list(graph_nodes(result.get("graph")))
    target_types = {item["event_type"] for item in gold["events"]}
    recognized_types = {key for key in target_types if FINANCIAL_EVENTS.get(key) in
                        {event.get("predicate") for event in events}}
    counters["event_type_gold"] += len(target_types)
    counters["event_type_correct"] += len(recognized_types)
    expected, predicted = set(), set()
    for ref in gold["events"]:
        for label, role in FINANCIAL_ROLES.items():
            if isinstance(ref.get(label), str) and ref[label]:
                expected.add((ref["event_type"], role, ref[label]))
        for candidate in events:
            if candidate.get("predicate") == FINANCIAL_EVENTS.get(ref["event_type"]):
                for role, arg in candidate.get("roles", {}).items():
                    val = name(arg)
                    if val:
                        predicted.add((ref["event_type"], role, val))
    facets(counters, expected, predicted, "mapped_event_argument")


def express_check(graph, text):
    """Independent form checks, weaker than human semantic preservation judgement."""
    if not text:
        return False
    operators = {"negation": ("不", "没", "未"), "cause": ("因为", "所以"),
                 "conditional": ("如果", "那么", "就"), "before": ("先", "然后", "之后", "以后"),
                 "and": ("并且", "而且", "同时", "又", "和", "；"), "or": ("或",),
                 "contrast": ("但", "却", "然而", "相反"), "concession": ("即使", "虽然"),
                 "overlap": ("同时", "时候", "一边"), "else": ("否则", "不然")}
    operator = normalize_operator(graph.get("operator"))
    if operator:
        return (any(x in text for x in operators.get(operator, ()))
                and all(express_check(child, text) for child in graph.get("args", [])))
    # Independent surface check only: all roles occur, subject before theme
    # unless the utterance carries an explicit passive marker.
    roles = graph.get("roles", {})
    if not roles or not all((name(value) or "\0") in text for value in roles.values()):
        return False
    subject, theme = name(roles.get("agent") or roles.get("experiencer")), name(roles.get("theme"))
    if subject and theme:
        return (text.index(subject) < text.index(theme) if "被" not in text else
                text.index(theme) < text.index(subject))
    return True


def controlled_metrics(counters, gold, response):
    graph = gold["graph"]
    found = full(graph, response.get("graph"))
    candidates = any(full(graph, option.get("graph")) for option in response.get("candidates", []))
    status = response["status"]
    exact = found and status == "RESOLVED"
    counters["reference_graph_units"] += 1
    counters["reference_selected_graph"] += found
    counters["reference_graph_exact"] += exact
    counters["reference_graph_partial_match"] += found and not exact
    counters["reference_top12_recall"] += candidates
    if gold.get("transfer"):
        counters["transfer_units"] += 1
        counters["transfer_exact"] += exact
    if gold.get("realize"):
        counters["predicted_expression_units"] += 1
        counters["predicted_expression_checked"] += exact and express_check(graph, response.get("expression"))
    if exact:
        return True, "complete"
    if candidates:
        return False, "selected_or_incomplete"
    events = [n for n in graph_nodes(graph) if "predicate" in n]
    actual = {frame for _, _, frame in response["trace"].get("anchors", [])}
    if response["trace"].get("budget_exhausted"):
        reason = "budget"
    elif any(event["predicate"] not in actual for event in events):
        reason = "predicate_candidate_unobserved"
    elif "operator" in graph and not any(
        normalize_operator(node.get("operator")) == normalize_operator(graph["operator"])
        for item in response.get("candidates", []) for node in graph_nodes(item.get("graph"))
    ):
        reason = "operator_candidate_unobserved"
    else:
        reason = "binding_or_composition"
    return False, reason


def score_sample(counters, reference, answers, input_texts, forms):
    gold = reference["reference"]
    mode = gold["mode"]
    n = len(answers)
    counters["units"] += 1
    counters["turns"] += n
    for answer in answers:
        counters[answer["status"]] += 1
        state = answer.get("state") or {}
        counters["verified_world_writes"] += bool(state.get("verified_world_write"))
        counters["external_actions"] += bool(state.get("external_action"))
        counters["exhausted_searches"] += bool(answer["trace"].get("budget_exhausted"))
    if mode == "reference_dialogue":
        counters["reference_session_units"] += 1
        got = len(answers) == 3 and full(gold["first"], answers[0]["graph"]) and full(gold["second"], answers[1]["graph"])
        end = len(answers) == 3 and answers[-1].get("answer") == gold["answer"]
        counters["reference_session_answer_correct"] += end
        counters["reference_session_exact"] += bool(got and end)
        return bool(got and end), "dialogue"
    result = answers[0]
    graph, trace = result.get("graph"), result["trace"]
    if mode in {"composed_graph", "full_event", "event_roles"}:
        return controlled_metrics(counters, gold, result)
    if mode == "ud":
        target = ud_spans(input_texts[0], gold["tokens"])
        if target:
            facets(counters, target, parse_symbols(trace), "candidate_boundary")
        return None, "native_layer_only"
    if mode == "wsd":
        word, lo, hi = gold["target"]
        counters["candidate_target_span_units"] += 1
        counters["candidate_target_span_recall"] += (lo, hi) in parse_symbols(trace)
        # Only native scheme candidate and definition hashes are comparable.
        norm_lo = len("".join(input_texts[0][:lo].split()))
        norm_hi = norm_lo + len("".join(input_texts[0][lo:hi].split()))
        accepted = {digest(definition) for definition in gold["positive"]}
        scoped = [view for view in result.get("lexical_views", ()) if view["span"] == [norm_lo, norm_hi]]
        candidates = [candidate for view in scoped for candidate in view["candidates"]]
        selections = [view["selection"] for view in scoped if view.get("selection")]
        counters["native_sense_candidates"] += bool(candidates)
        counters["native_sense_candidate_correct"] += any(item["sense"] in accepted for item in candidates)
        counters["native_sense_selected"] += bool(selections)
        counters["native_sense_selected_correct"] += any(item["sense"] in accepted for item in selections)
        return None, "native_layer_only"
    if mode == "as_srl":
        native_as_srl(counters, gold, result, input_texts[0], forms)
    elif mode == "docfee":
        native_finance(counters, gold, result)
    elif mode == "rst_boundary":
        counters["discourse_boundary_units"] += 1
        predicted = {p[1] for p in trace.get("spans", [])}
        counters["discourse_candidate_end_aligned"] += gold["boundary"] in predicted
    elif mode == "rst_edu":
        counters["native_rst_edu_units"] += 1
        counters["native_rst_attachment_predictions"] += bool((graph or {}).get("rst_parent"))
    elif mode == "native_dialogue":
        counters["native_annotated_eligible_turns"] += len(gold["score_turns"])
        counters["native_session_units"] += 1
        counters["native_scored_session_units"] += bool(gold["score_turns"])
        counters["native_act_predictions"] += sum(
            bool((answers[i].get("graph") or {}).get("native_dialogue_act")) for i in gold["score_turns"])
    return None, "native_layer_only"


def percentile(values, nth):
    if not values:
        return None
    return sorted(values)[max(0, ceil(len(values) * nth / 100) - 1)]


def score(root, directory, key, answers_path, score_path, *, partial=False, overlap_audit=None):
    sys.path.insert(0, str(root))
    from scv2.teacher import FRAMES_BY_KEY
    forms = {k: v.forms for k, v in FRAMES_BY_KEY.items()}
    split = json.loads((directory / "split_manifest.json").read_text(encoding="utf-8-sig"))["groups"][key]
    input_file, ref_file = (directory / f"{key}.{role}.jsonl" for role in ("input", "reference"))
    for role, path in (("input", input_file), ("reference", ref_file)):
        if file_sha(path) != split[role + "_sha256"]:
            raise ValueError("frozen benchmark file drift")
    inputs = {row["id"]: row["turns"] for row in read_lines(input_file)}
    refs = {row["id"]: row for row in read_lines(ref_file)}
    allowed = set(refs)
    turn_filters, matched_turns = {}, {}
    if overlap_audit:
        audit = json.loads(overlap_audit.read_text(encoding="utf-8-sig"))["splits"][key]
        allowed = set(audit["allowed_ids"])
        if allowed - refs.keys():
            raise ValueError("overlap evidence contains unrecognized case IDs")
        turn_filters = audit["allowed_session_turns"]
        matched_turns = audit["matched_turn_indices"]
    groups, stages, times, paired = defaultdict(Counter), defaultdict(Counter), defaultdict(list), {}
    seen = set()
    for item in read_lines(answers_path):
        key_id = item["id"]
        reference = refs[key_id]
        group = reference["group"] + ":" + reference["reference"]["mode"]
        result = item["turns"]
        if key_id in seen or len(inputs[key_id]) != len(result):
            raise ValueError("answer coverage mismatch")
        seen.add(key_id)
        if key_id not in allowed:
            continue
        if reference["reference"]["mode"] == "native_dialogue" and overlap_audit:
            groups[group]["strict_novel_sessions"] += key_id not in matched_turns
            groups[group]["mixed_exposed_sessions"] += key_id in matched_turns
            if key_id not in matched_turns:
                groups[group]["strict_novel_session_gold_turns"] += len(reference["reference"]["score_turns"])
                groups[group]["strict_novel_session_act_predictions"] += sum(
                    bool((result[i].get("graph") or {}).get("native_dialogue_act"))
                    for i in reference["reference"]["score_turns"])
        if reference["reference"]["mode"] == "native_dialogue" and key_id in turn_filters:
            original = reference["reference"]
            eligible = sorted(set(original["score_turns"]) & set(turn_filters[key_id]))
            reference = reference | {"reference": original | {"score_turns": eligible}}
        value, reason = score_sample(groups[group], reference, result, inputs[key_id], forms)
        if value is not None:
            paired[key_id] = int(value)
        stages[group][reason] += 1
        times[group].extend(answer["elapsed_ms"] for answer in result)
    if not partial and seen != refs.keys():
        raise ValueError(f"incomplete evaluation: {len(seen)}/{len(refs)}")
    metrics = {"dataset": key, "answers_sha256": file_sha(answers_path), "units_scored": len(seen & allowed), "original_units_with_answers": len(seen),
               "overlap_exclusions": len(seen - allowed),
               "overlap_audit_sha256": file_sha(overlap_audit) if overlap_audit else None,
               "partial": partial,
               "groups": {group: dict(items) | {"diagnostics": dict(stages[group]),
                   "median_ms": round(median(times[group]), 5), "p95_ms": percentile(times[group], 95)}
                          for group, items in sorted(groups.items())},
               "ref_projection_exact_by_id": paired}
    with score_path.open("x", encoding="utf-8") as handle:
        json.dump(metrics, handle, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in metrics.items() if k != "ref_projection_exact_by_id"},
                     ensure_ascii=False))
    return metrics


def compare(prior, after):
    pairs = prior.keys() & after.keys()
    win = sum(prior[k] < after[k] for k in pairs)
    loss = sum(prior[k] > after[k] for k in pairs)
    n = len(pairs)
    # Paired difference as mean of an {-1,0,1} outcome, descriptive normal interval.
    d = (win - loss) / n if n else None
    se = sqrt(max(0, (win + loss) / n - d*d) / n) if n else None
    return {"pairs": n, "wins": win, "losses": loss, "gain": d,
            "descriptive_interval_95": [d-1.96*se, d+1.96*se] if n else None}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--module", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--overlap-audit", type=Path)
    args = parser.parse_args()
    score(args.module, args.directory, args.key, args.answers, args.scores, partial=args.partial, overlap_audit=args.overlap_audit)


if __name__ == "__main__":
    main()
