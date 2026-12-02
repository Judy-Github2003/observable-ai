"""Codex, 2026-12-02. Compare two locked teacher annotations without reading predictions."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
import re
import unicodedata

from score_frozen import digest, rows

SCOPE_ALIASES = {
    "if": "conditional", "condition": "conditional", "necessity": "necessary_condition",
    "necessary": "necessary_condition", "only_if": "necessary_condition",
    "sufficiency": "sufficient_condition", "sufficient": "sufficient_condition",
    "causal": "cause", "causation": "cause", "temporal_sequence": "sequence",
    "overlap": "simultaneous", "contrast": "contrast", "concession": "contrast",
    "adversative": "contrast", "negative": "not_actual", "negation": "not_actual",
    "not_actual": "not_actual", "negative_report": "not_actual", "disjunction": "or",
    "alternatives": "or", "possibility_alternatives": "or", "coordinate": "and",
    "parallel": "and", "juxtaposition": "and", "conjunction": "and",
    "purpose": "purpose", "goal": "purpose",
}
COARSE_ONLY = {
    "temporal_anchor": "simultaneous", "causal_explanation": "cause",
    "never_asserted": "not_actual", "modal_alternatives": "or",
    "discourse_parallel": "and", "relative_later": "event",
}
REVIEW_SEMANTIC_CHILDREN = {
    "conditional": ("antecedent", "consequent"), "necessary_condition": ("necessary", "dependent"),
    "sufficient_condition": ("sufficient", "result"), "causal_explanation": ("cause", "effect"),
    "temporal_sequence": ("first", "later"), "temporal_anchor": ("anchor", "main"),
    "concession": ("conceded", "main"), "purpose": ("means", "goal"),
    "discourse_parallel": ("first", "second"), "negation": ("inner",),
    "never_asserted": ("inner",), "relative_later": ("event",), "assertion": ("content",),
}


def clean(value):
    return "".join(c for c in unicodedata.normalize("NFKC", str(value)).casefold()
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def scope(value):
    if not isinstance(value, str) or not value:
        return None
    normalized = re.sub(r"[- ]+", "_", value.casefold())
    return SCOPE_ALIASES.get(normalized, normalized)


def heldout_root(annotation):
    if isinstance(annotation, dict):
        if "operator" in annotation:
            return scope(annotation["operator"])
        if "predicate" in annotation:
            return "event"
    return None


def answer_alignment(ref, answer):
    if not isinstance(answer, dict):
        return "not_independently_annotated"
    expected = ref.get("mode")
    observed = answer.get("classified")
    if expected == "last_location":
        if observed != "known":
            return "location_answerability_disagreement"
        actual = clean(answer.get("value", ""))
        target = clean(ref.get("target", ""))
        return "known_location_matches" if actual in {target, target + "里", target + "内"} else (
            "known_location_value_disagreement")
    if expected == "unknown":
        if observed == "unknown":
            return "unknown_matches"
        if observed == "confirmed_negative":
            return "negative_conclusion_more_informative_than_unknown"
        return "unsupported_vs_known_disagreement"
    if expected == "unknown_or_alternatives":
        if observed == "unknown":
            return "permitted_abstention_aligned"
        if observed == "alternatives":
            wanted = {clean(x) for x in ref["targets"]}
            observed_values = {clean(x) for x in answer.get("values", ())}
            return "alternative_set_matches" if wanted == observed_values else "alternative_set_disagreement"
        return "alternatives_vs_known_disagreement"
    return "unsupported_author_schema"


def author_participants(graph):
    if "operator" in graph:
        return [person for child in graph.get("args", ()) for person in author_participants(child)]
    roles = graph.get("roles", {})
    actor = roles.get("agent", roles.get("experiencer"))
    persons = [(clean(actor), clean(roles.get("theme", "")))] if isinstance(actor, str) else []
    for child in roles.values():
        if isinstance(child, dict):
            persons.extend(author_participants(child))
    return persons


def other_participants(graph):
    if not isinstance(graph, dict):
        return []
    root = graph.get("root")
    actor = graph.get("actor")
    persons = [(clean(actor), clean(graph.get("object", "")))] if isinstance(actor, str) else []
    children = list(graph.get("alternatives", ())) if root in {"disjunction", "modal_alternatives"} else []
    children.extend(graph.get(slot) for slot in REVIEW_SEMANTIC_CHILDREN.get(root, ()))
    if root not in REVIEW_SEMANTIC_CHILDREN and not children and not persons:
        children = [value for value in graph.values() if isinstance(value, dict)]
    for child in children:
        persons.extend(other_participants(child))
    return persons


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("custody", "output", "opinions"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--opinions-sha256", required=True)
    args = cli.parse_args()
    if digest(args.opinions) != args.opinions_sha256.lower():
        raise ValueError("second-review bytes differ from reviewer lock")
    custody = json.loads((args.custody / "PUBLIC_CUSTODY.json").read_bytes())
    author_file = args.custody / "references.jsonl"
    if digest(author_file) != custody["hashes"]["references.jsonl"]:
        raise ValueError("first-review reference differs from custody")
    author = {r["id"]: r for r in rows(author_file)}
    mapping = {r["review_id"]: r["id"] for r in rows(args.custody / "blind-review/mapping.custodian_only.jsonl")}
    independent = rows(args.opinions)
    if len({r["review_id"] for r in independent}) != len(independent):
        raise ValueError("duplicate second review")
    scope_agreement = Counter()
    ordered_roles = Counter()
    observations = Counter()
    decision = Counter()
    coverage = Counter()
    for other in independent:
        authored = author[mapping[other["review_id"]]]
        coverage[authored["group"].split("/")[0]] += 1
        decision[other.get("verdict") or "missing"] += 1
        ref = authored["reference"]
        if "graph" in ref and isinstance(other.get("graph"), dict):
            left = heldout_root(ref["graph"])
            right = scope(other["graph"].get("root"))
            if left and right:
                scope_agreement["exact_under_declared_root_aliases" if left == right else
                                "different_or_not_crosswalked"] += 1
                scope_agreement["same_after_granularity_projection" if left == COARSE_ONLY.get(right, right)
                                else "different_after_granularity_projection"] += 1
            wanted = author_participants(ref["graph"])
            found = other_participants(other["graph"])
            if wanted and found:
                ordered_roles["ordered_surface_actor_theme_pairs_match" if wanted == found
                              else "different_or_additional_actor_theme_pairs"] += 1
        for expected in ref.get("turns", ()):
            if "answer" in expected:
                observations[answer_alignment(expected["answer"], other.get("answer"))] += 1
    result = {"reviewed": len(independent), "roster_size": len(mapping), "teacher_not_human": True,
              "author_references_sha256": digest(author_file),
              "reviewer_opinions_sha256": digest(args.opinions),
              "adjudication": "Two locked teachers. Scope crosswalk, ordered surface actor/theme pairs, and answer "
                              "comparison. Later temporal adjuncts, parallel discourse, and modal alternatives "
                              "can align only after granularity projection. This does not prove graph equivalence. "
                              "No evaluator reference was edited.",
              "review_verdict": dict(decision), "review_counts_by_reference_criterion": dict(coverage),
              "root_scope_comparison": dict(scope_agreement), "ordered_surface_role_comparison": dict(ordered_roles),
              "dialogue_answer_comparison": dict(observations)}
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
