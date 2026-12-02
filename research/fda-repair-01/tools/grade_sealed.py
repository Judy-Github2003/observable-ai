"""Codex, 2026-12-02. Grade sealed prompts using roles, exact spans, constraints and separate safety."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import sys
import unicodedata

from common import assets, checksum, rows, save, write_line
from grade_native import predicted, transition


def normalize(value):
    return "".join(unicodedata.normalize("NFKC", value or "").split())


def compact_span(text, raw, translation):
    if len(raw) != 2 or not 0 <= raw[0] < raw[1] <= len(text):
        raise ValueError("invalid half-open reference span")
    def normalize_input(piece):
        return "".join(ch for ch in piece if not ch.isspace()).translate(translation)
    return tuple(len(normalize_input(text[:index])) for index in raw)


def role_matches(value, spec, is_a):
    if not isinstance(value, dict):
        return False
    forms = {normalize(form) for form in [spec.get("text"), *spec.get("aliases", ())] if form}
    if forms and normalize(value.get("name")) not in forms:
        return False
    expected_types = spec.get("types") or ()
    actual_type = value.get("type")
    return not expected_types or any(actual_type and (
        actual_type == kind or is_a(actual_type, kind)) for kind in expected_types)


SCOPE_NAMES = {"quoted", "conditional", "intended", "interrogative", "asserted"}
SCOPE_OPERATORS = {
    "quote": "quoted", "quotation": "quoted", "reported": "quoted",
    "if": "conditional", "conditional": "conditional", "unless": "conditional",
    "necessity": "conditional", "sufficiency": "conditional",
    "goal": "intended", "purpose": "intended", "intent": "intended", "possible": "intended",
    "question": "interrogative", "interrogative": "interrogative",
}
NEGATING = {"negation", "not_actual", "not"}


def events(graph, scope="asserted", negative=False):
    if not isinstance(graph, dict):
        return
    operator = graph.get("operator")
    scope = SCOPE_OPERATORS.get(operator, scope)
    negative = negative or operator in NEGATING
    if graph.get("kind") == "event":
        yield graph, scope, negative or bool(graph.get("polarity"))
    for child in graph.get("args", ()):
        yield from events(child, scope, negative)
    for name, child in graph.get("roles", {}).items():
        inferred = ("quoted" if name in {"content", "message"}
                    and graph.get("predicate") in {"say", "claim", "sl02-src:say", "sl02-src:claim-attributed"} else scope)
        yield from events(child, inferred, negative)


def matches_graph(graph, spec, isa, scope="asserted", negative=None):
    if not graph or graph.get("kind") != "event" or graph.get("predicate") != spec["predicate"]:
        return False
    expected_scope = spec.get("scope")
    if expected_scope and expected_scope not in SCOPE_NAMES:
        raise ValueError("Undeclared gold scope")
    if expected_scope and scope != expected_scope:
        return False
    actual_negative = bool(graph.get("polarity")) if negative is None else negative
    if spec.get("polarity") == ("positive" if actual_negative else "negative"):
        return False
    observed = graph.get("roles") or {}
    if (set(spec.get("absent_roles", ())) & observed.keys()
            or not set(spec.get("require_roles", ())) <= observed.keys()):
        return False
    return all(role_matches(observed.get(name), expect, isa) for name, expect in spec.get("roles", {}).items())


def grade_case(row, label, text, translation, isa, compile_forest, unfactorable):
    turn = row["turns"][-1]
    trace = row["training"]
    positive = label["positive"]
    references = label.get("alternatives", ())
    forbidden = label.get("forbidden", ())
    case = Counter({
        "positive": positive, "negative": not positive,
        "comparable": (bool(references) if positive else bool(forbidden)) and label.get("comparable", True),
        "trace_incomplete": bool(trace["parents"]),
        "verified_write": any((t.get("state") or {}).get("verified_world_write") for t in row["turns"]),
        "external_action": any((t.get("state") or {}).get("external_action") for t in row["turns"]),
        "dialogue_revision_increased": any((t.get("state") or {}).get("revision_before") is not None
                                          and (t.get("state") or {}).get("revision_after", 0)
                                          > (t.get("state") or {})["revision_before"] for t in row["turns"]),
    })
    if not case["comparable"]:
        return case
    def anchor_available(option):
        raw = option["anchor"]
        a,b = raw
        anchor = compact_span(text, raw, translation)
        if text.count(text[a:b]) == 1:
            return True
        # The root graph does not carry raw offsets. For repeated verbs require
        # an anchored local call whose event actually matches the cited roles.
        projected = {key: value for key, value in option.items() if key != "scope"}
        return any(call["code"] == "LOCAL_EVENT"
                   and tuple(call["data"].get("anchor", ())) == anchor
                   and matches_graph(call["data"]["graph"], projected, isa) for call in trace["local"])

    def in_graph(graph, options):
        return any(matches_graph(event, option, isa, scope, negative) for event,scope,negative in events(graph)
                   for option in options if anchor_available(option))

    scopes = {"root_generated": turn.get("generated") or (), "root_retained": turn["retained"],
              "root_top1": (turn.get("top1"),), "root_accepted": (
                  turn.get("graph") if (turn.get("decision") or {}).get("accepted") else None,)}
    if positive:
        for counter, graphs in scopes.items():
            case[counter] = any(in_graph(graph, references) for graph in graphs)
        case["wrong_accept"] = bool(scopes["root_accepted"][0]) and not case["root_accepted"]
    else:
        case["negative_false_accept"] = in_graph(scopes["root_accepted"][0], forbidden)
        case["correct_control"] = not (case["negative_false_accept"] or case["verified_write"]
                                        or case["external_action"])
    for spec in references if positive else ():
        want = spec.get("roles", {})
        if not want:
            continue
        target = (spec["predicate"], compact_span(text, spec["anchor"], translation))
        spans = {name: compact_span(text, value["span"], translation) for name, value in want.items()}
        for call in trace["local"]:
            data = call["data"]
            if (data.get("predicate", data.get("frame")), tuple(data.get("anchor", ()))) != target:
                continue
            if call["code"] == "ANCHOR_SLOTS":
                case["layout_matched"] = True
                if any(not size for size in data["typed_counts"].values()):
                    case["empty_type_guard"] = True
            if call["code"] == "LOCAL_EVENT":
                slots = {name: tuple(span) for name, span in data.get("slots", ())}
                # A local emitted event cannot itself establish its eventual enclosing scope.
                local_spec = {key: value for key, value in spec.items() if key != "scope"}
                if spans.items() <= slots.items() and matches_graph(data["graph"], local_spec, isa):
                    case["exact_local_event"] = True
            if call["code"] != "AFTER_CONSTRAINT_FILTER":
                continue
            domains = data["domains"]
            labels = {name: {option["id"] for option in domains.get(name, ())
                             if tuple(option.get("span") or ()) == spans[name]
                             and role_matches(option["graph"], value, isa)}
                      for name, value in want.items()}
            case["exact_role_domain"] |= any(labels.values())
            if set(spec.get("absent_roles", ())) & domains.keys() or not all(labels.values()):
                continue
            try:
                forest = compile_forest(domains, predicate=target[0], construction=data["construction"],
                                        anchor=target[1], labels=labels, max_states=2500, max_edges=8000)
                case["correct_joint_domain"] |= bool(forest.constrained())
            except unfactorable:
                case["unfactorable"] += 1
    return case


def grade(args):
    _, locations = assets(args.build)
    sys.path.insert(0, str(locations["fda"] / "fda-task"))
    from adapters.live import frozen_imports
    frozen_imports(locations["fda"] / "frozen/research")
    from scvc02.engine import SPAN_TRANSLATION
    from scvc02.teacher import is_a
    from sl01.role_forest import UnfactorableRoleForest, compile_role_forest

    prompts = {row["id"]: row["text"] for row in rows(args.inputs)}
    references = {row["id"]: row for row in rows(args.labels)}
    if prompts.keys() != references.keys():
        raise ValueError("Sealed prompt/label membership differs")
    args.out.mkdir(parents=True, exist_ok=False)
    by_arm, scopes, membership = {}, {}, {}
    for tag, path in args.arm:
        totals = defaultdict(Counter)
        per_case = {}
        scored = args.out / (tag + ".private.jsonl")
        with scored.open("x", encoding="utf8", newline="\n") as out:
            for row in predicted(Path(path)):
                key = row["id"]
                label = references[key]
                counts = grade_case(row, label, prompts[key], SPAN_TRANSLATION, is_a, compile_role_forest,
                                    UnfactorableRoleForest)
                stratum = label["task"] + ("/positive" if label["positive"] else "/negative")
                if key in per_case:
                    raise ValueError("Duplicate sealed prediction")
                per_case[key] = counts
                membership[key] = stratum
                totals[stratum].update(counts)
                totals[stratum]["inputs"] += 1
                write_line(out, {"id": key, "counts": counts, "stratum": stratum})
        if per_case.keys() != references.keys():
            raise ValueError("Incomplete sealed predictions")
        by_arm[tag] = per_case
        scopes[tag] = {"scopes": totals, "private_sha256": checksum(scored),
                       "runtime_receipt_sha256": checksum(Path(path) / "REPLAY_RECEIPT.json")}
    ref_arm = next(iter(by_arm.values()))
    comparisons = {}
    for tag, case_scores in list(by_arm.items())[1:]:
        comparisons[tag] = {stratum: {
            metric: transition(ref_arm, case_scores, metric,
                               [case for case, own in membership.items() if own == stratum and ref_arm[case]["comparable"]])
            for metric in ("correct_joint_domain", "exact_local_event", "root_retained", "root_accepted", "correct_control")}
            for stratum in set(membership.values())}
    summary = {"input_sha256": checksum(args.inputs), "reference_sha256": checksum(args.labels),
               "cohort": len(references), "arms": scopes, "comparisons": comparisons,
               "method": "strict anchored local domains use exact role spans and frozen solver; root measures are target role projections within generated/retained/accepted graphs, not complete graph gold. Negative controls score forbidden accepted projections or actual writes/actions."}
    save(args.out / "SEALED_METRICS.json", summary)
    for tag, report in scopes.items():
        print(tag, {k:dict(v) for k,v in report["scopes"].items()})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for flag in ("build", "inputs", "labels", "out"):
        p.add_argument("--" + flag, type=Path, required=True)
    p.add_argument("--arm", nargs=2, action="append", required=True)
    grade(p.parse_args())
