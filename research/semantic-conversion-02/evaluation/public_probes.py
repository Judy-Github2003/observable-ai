"""Codex, 2026-12-02: check observable facets of the workpack's public dev probes."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json

from run_candidate import digest, records


def emit_input(probes, output):
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        for item in records(probes):
            text = item["input"]
            turns = [text] if isinstance(text, str) else text
            label = "dialogue_sessions" if len(turns) > 1 else "public_probe"
            handle.write(json.dumps({"id": item["id"], "group": label, "turns": turns},
                                    ensure_ascii=False) + "\n")


def atom(graph):
    return graph.get("operator") or graph.get("predicate") or graph.get("kind")


def name(value):
    return value.get("name") if isinstance(value, dict) else None


def nodes(graph):
    if not isinstance(graph, dict):
        return
    yield graph
    for key in ("args", "roles", "relative", "attributed_to"):
        value = graph.get(key)
        if isinstance(value, dict):
            yield from nodes(value) if key == "relative" else (
                nested for child in value.values() for nested in nodes(child)
            )
        elif isinstance(value, list):
            for child in value:
                yield from nodes(child)


def at(graph, allowed):
    return any(atom(item) in allowed for item in nodes(graph))


def role(graph, keys, expected):
    for key in keys:
        if name(graph.get("roles", {}).get(key)) == expected:
            return True
    return False


def expected_features(family, outcome):
    last = outcome["turns"][-1]
    graph = last.get("graph") or {}
    root = atom(graph)
    args = graph.get("args", ())
    ops = {atom(item) for item in nodes(graph)}
    if family == "cause-post":
        return {"role_order": root == "cause" and len(args) == 2 and at(args[0], {"eat"})
                and at(args[1], {"drink"})}
    if family == "temporal-after":
        return {"temporal_order_not_cause": root in {"temporal_order", "before", "sequence"}
                and len(args) == 2 and at(args[0], {"wash"})}
    if family == "concession":
        return {"hypothetical_concession": root == "concession"}
    if family == "necessary":
        return {"specific_necessity": root == "necessary_condition"}
    if family == "sufficient":
        return {"specific_sufficiency": root == "sufficient_condition"}
    if family == "negative-modal":
        return {"uncertainty_or_outer_negation": root == "uncertain" or
                root == "negation" and any(atom(item) in {"necessary", "possible", "certain"} for item in args)}
    if family == "modal-negative":
        return {"outer_modality_inner_negation": root in {"certain", "necessary", "possible"}
                and "negation" in ops}
    if family == "attitude":
        return {"attitude_with_condition": root in {"believe", "opine", "reported"}
                and bool(ops & {"conditional", "sufficient_condition"})}
    if family == "relative":
        return {"transfer_from_outer_actor": root in {"give", "transfer"}
                and role(graph, ("agent", "giver"), "小王"),
                "relative_purchase_by_inner_actor": any(
                    atom(item) in {"buy", "purchase"} and role(item, ("agent", "buyer"), "小李")
                    for item in nodes(graph))}
    if family == "pivotal":
        return {"embedded_transfer": root not in {"give", "transfer"} and bool(ops & {"give", "transfer"})}
    if family == "passive":
        return {"agent_matches_lower_surface": root in {"give", "transfer"} and
                role(graph, ("agent", "giver"), "小李") and role(graph, ("recipient",), "老师")}
    if family == "polysemy":
        return {"organization_and_financial_item": any(item.get("name") == "银行" and
                item.get("type") in {"organization", "institution", "financial_institution"}
                for item in nodes(graph)) and any(item.get("name") == "贷款" for item in nodes(graph))}
    if family == "lexical-compete":
        return {"perception_not_wrong_financial_event": bool(ops & {"see", "perceive"})
                and any(item.get("name") == "招牌" for item in nodes(graph))}
    if family == "quant-scope":
        return {"negation_outside_quantification": root == "negation" and
                bool(ops & {"forall", "universal", "quantifier"})}
    if family == "assertion-vs-question":
        return {"question_outermost": root in {"question", "interrogative"}
                and bool(ops & {"reported", "say", "report"})}
    if family == "dialogue-repair":
        text = str(last.get("answer") or "")
        return {"new_location_only": "办公室" in text and "教室" not in text}
    if family == "ambiguity":
        return {"relative_attachment": root in {"see", "perceive"} and any(
                 item.get("name") == "小李" and item.get("relative") for item in nodes(graph))}
    if family == "event-sequence":
        return {"purchase_before_delivery": len(args) == 2 and root in {"temporal_order", "sequence", "before"}
                and at(args[0], {"buy", "purchase"}) and at(args[1], {"send", "give", "transfer"})}
    raise ValueError(f"unknown public probe family: {family}")


def summarize(probes, answers, output):
    reference = {item["id"]: item for item in records(probes)}
    obtained = {item["id"]: item for item in records(answers)}
    if obtained.keys() != reference.keys():
        raise ValueError("probe coverage mismatch")
    rows = []
    for key, record in reference.items():
        response = obtained[key]
        features = expected_features(record["family"], response)
        last = response["turns"][-1]
        rows.append({"id": key, "family": record["family"], "status": last["status"],
                     "satisfied_all_selected_facets": bool(features) and all(features.values()),
                     "facets": features,
                     "forbidden_real_world_writes": sum(bool((turn.get("state") or {}).get("verified_world_write"))
                                                         for turn in response["turns"])})
    summary = {"metric": "named facets of public developmental sketches; no claim of exact full IR",
               "probe_sha256": digest(probes), "answers_sha256": digest(answers),
               "total": len(rows), "all_named_facets": sum(r["satisfied_all_selected_facets"] for r in rows),
               "statuses": dict(Counter(r["status"] for r in rows)), "probes": rows}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    print(json.dumps({key: summary[key] for key in ("total", "all_named_facets", "statuses")}, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--probes", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args()
    if args.answers:
        summarize(args.probes, args.answers, args.output)
    else:
        emit_input(args.probes, args.output)


if __name__ == "__main__":
    main()
