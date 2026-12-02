"""Codex, 2026-12-02: evaluator-only candidate retention and reranking intervention."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from freeze import file_sha, read_lines
from score import full, graph_nodes, normalize_operator


def top_key(graph):
    return None if not graph else (normalize_operator(graph.get("operator")) or graph.get("predicate"))


def predicate_multiset(graph):
    return Counter(node["predicate"] for node in graph_nodes(graph) if "predicate" in node)


def candidate_oracle(expected, response):
    candidates = [row["graph"] for row in response.get("candidates", ()) if row.get("graph")]
    want_key = top_key(expected)
    want_predicates = predicate_multiset(expected)
    anchors = {frame for _, _, frame in response.get("trace", {}).get("anchors", ())}
    top = response.get("graph")
    result = {"selected_exact": full(expected, top) if response.get("status") == "RESOLVED" else False}
    result["predicate_anchors_present"] = bool(want_predicates) and set(want_predicates) <= anchors
    result["retained_graph_exists"] = any(full(expected, candidate) for candidate in candidates)
    # Selection strategies consume different levels of reference. They still
    # cannot create a candidate absent from the student's frozen beam.
    structure = [c for c in candidates if top_key(c) == want_key]
    event_signatures = [c for c in structure if predicate_multiset(c) == want_predicates]
    result["oracle_outer_shape_exact"] = bool(structure) and full(expected, structure[0])
    result["oracle_frame_multiset_exact"] = bool(event_signatures) and full(expected, event_signatures[0])
    if result["selected_exact"]:
        dependency = "selected_exact"
    elif result["retained_graph_exists"]:
        dependency = "retained_but_not_selected"
    elif not result["predicate_anchors_present"]:
        dependency = "missing_anchor_or_trace"
    elif not structure:
        dependency = "outer_structure_absent"
    elif not event_signatures:
        dependency = "predicate_configuration_absent"
    else:
        dependency = "role_or_operator_structure_absent"
    return dependency, result


def run(reference, answers):
    gold = {sample["id"]: sample for sample in read_lines(reference)}
    groups = {}
    seen = set()
    for attempt in read_lines(answers):
        key = attempt["id"]
        if key in seen or key not in gold:
            raise ValueError("answer duplicate or incompatible frozen reference")
        seen.add(key)
        sample = gold[key]
        label = sample.get("group", "other")
        ref = sample["reference"]
        if ref["mode"] == "reference_dialogue":
            refs = [{"graph": ref["first"]}, {"graph": ref["second"]}]
        else:
            refs = [ref]
        for ref, answer in zip(refs, attempt["turns"]):
            expected = ref.get("graph") or ref.get("expected_graph")
            if expected is None and ref.get("kind") in {"graph", "semantic_graph"}:
                expected = ref.get("value")
            if not expected:
                continue
            group = groups.setdefault(label, Counter())
            group["denominator"] += 1
            stage, observations = candidate_oracle(expected, answer)
            group["stage:" + stage] += 1
            for observations_key, passed in observations.items():
                group[observations_key] += bool(passed)
    return {"units_in_answers": len(seen), "reference_sha256": file_sha(reference),
            "answers_sha256": file_sha(answers), "groups": groups,
            "scope": "retained top-12 reranking, evaluator only; no label-fed parser rerun"}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--answers", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.reference, args.answers)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
