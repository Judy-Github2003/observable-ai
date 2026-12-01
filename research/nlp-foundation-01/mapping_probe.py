"""Candidate mapping probe over actual normalized data, plus an authority negative control. Codex, 2026-12-01."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from nlpir import identity, json_bytes, validate_semantics
from oa_mapping import goal_candidate, lexical_facets, role_matches, syntax_observations, teaching_draft


HERE = Path(__file__).resolve().parent


def rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def scoped_links(roleset, verb_class):
    """Require explicit versioned role evidence in the PropBank frame file."""
    pb = roleset["knowledge"]
    vn = verb_class["knowledge"]
    frame = vn["class_id"]
    target_roles = {role["label"].casefold(): role for role in vn["roles"]}
    for role in pb["roles"]:
        for link in role["links"]:
            if link["resource"].casefold() not in {"verbnet", "vn"} or link["class"] != frame or link["version"] != "verbnet3.4":
                continue
            target_label = link["label"].casefold()
            if target_label not in target_roles:
                continue
            target = target_roles[target_label]
            yield {
                "mapping_id": identity("PropBank3.4", pb["roleset_id"], role["label"],
                                       "VerbNet3.4", frame, target["label"]),
                "source_role": {"scheme": "PropBank", "role_id": role["source_role_id"],
                                "label": role["label"]},
                "target_role": {"scheme": "VerbNet", "role_id": target["source_role_id"],
                                "label": target["label"]},
                "relation": "contextual_candidate",
                "scope": {"roleset": pb["roleset_id"], "verb_class": frame},
                "evidence": [{"source": item["provenance"]["source_records"][0]["source_id"],
                              "reference": item["document"]["document_id"]}
                             for item in (roleset, verb_class)],
                "confidence": None, "status": "PROPOSED",
                "source_native_link": link,
            }


def run(normalized, report, details):
    lexical, frames = [], []
    syntax = roleset = verb_class = proposition = None
    lending_syntax_found = False
    counts = Counter()
    for path in sorted(normalized.glob("*.jsonl")):
        for item in rows(path):
            kind, knowledge = item["record_kind"], item["knowledge"]
            if kind in {"lexical_sense", "sememe_sense"} and (knowledge.get("lemma") or knowledge.get("forms", {}).get("zh")) in {"借", "借出", "借入", "借给"}:
                lexical.extend(lexical_facets(item))
            elif kind == "syntax_sentence" and item["dependencies"]:
                lending_token = any(token["form"] in {"借", "借给", "借入", "借出"}
                                    for token in item["tokens"])
                if syntax is None or lending_token and not lending_syntax_found:
                    syntax = item
                    lending_syntax_found = lending_token
            elif kind == "frame_schema":
                frames.extend(lexical_facets(item))
            elif kind == "predicate_roleset" and knowledge.get("roleset_id") == "lend.01":
                roleset = item
            elif kind == "verb_class" and knowledge.get("class_id") in {"give-13.1", "13.1"}:
                verb_class = item
            elif kind == "tree_pointer_annotation" and item["source_native"].get("annotation", {}).get("roleset") == "lend.01" and proposition is None:
                proposition = item
            counts[kind] += 1

    if any(value is None for value in (syntax, roleset, verb_class)):
        raise ValueError("probe requires pinned UD sentence and both lend.01 / give-13.1 contracts")
    if not lexical:
        raise ValueError("probe requires a matching Chinese lexical sense")
    links = list(scoped_links(roleset, verb_class))
    if not links:
        raise ValueError("no evidence-backed scoped links recognized")
    # Schema checks the crosswalk strictly; extra native link evidence stays in the
    # private detail file, outside the portable crosswalk contract.
    checked = [{k: v for k, v in link.items() if k != "source_native_link"} for link in links]
    for link in checked:
        target = link["source_role"]
        observed = {"scheme": target["scheme"], "source_role_id": target["role_id"]}
        assert role_matches(observed, link["scope"], checked)["status"] in {"CANDIDATE", "AMBIGUOUS"}
        assert role_matches(observed, {"roleset": "other.01"}, checked)["status"] == "UNKNOWN"

    class_review = lexical + frames + lexical_facets(roleset) + lexical_facets(verb_class)
    native_reuse = {
        "elu_id": "elu.lend", "class_id": "class.lend", "def_id": "def.lend",
        "source": "EL01 baseline; evaluate reuse only after explicit language and schema review",
        "source_file": "experiments/executable-learning-01/elu/content/events.py",
        "commit": "25fbac1a716ab80699c84d19ca768d1bcb952c4a",
    }
    draft = teaching_draft(class_review, reviewed_native_ref=native_reuse)
    source = proposition if proposition is not None else roleset
    unbound_goal = goal_candidate(source, "ELLender", None, {},
                                  scope={"intent": "QUERY", "commitment": "UNKNOWN"})
    source["goal_candidates"].append(unbound_goal)
    validate_semantics(source)
    synthetic = json.loads((HERE / "examples/synthetic_lending_ir.json").read_bytes())
    declarative = goal_candidate(synthetic, "ELLender", "SYN-LEND-001",
                                 {"lender": "m1"}, scope={"intent": "ASSERT"})
    synthetic["goal_candidates"].append(declarative)
    validate_semantics(synthetic)
    private = {
        "class_candidates": class_review,
        "syntax_observations": list(syntax_observations(syntax)),
        "crosswalk_candidates": links, "def_and_elu_review": draft,
        "goal_candidates": [unbound_goal, declarative],
    }
    data = json_bytes(private) + b"\n"
    details.write_bytes(data)
    summary = {
        "records_scanned_by_kind": dict(counts),
        "lexical_candidates": len(lexical),
        "class_candidates_by_family": dict(Counter(candidate["family"] for candidate in class_review)),
        "grammar_observations": len(private["syntax_observations"]),
        "lending_related_ud_sentence_selected": lending_syntax_found,
        "contextual_role_candidates": len(links),
        "context_mismatch_rejects": len(checked),
        "def_mapping": draft["def_mapping"]["status"],
        "elu_draft": draft["status"],
        "goal_statuses": [unbound_goal["status"], declarative["status"]],
        "native_goals_created": 0,
        "native_abilities_activated": 0,
        "local_details_sha256": hashlib.sha256(data).hexdigest(),
    }
    report.write_bytes(json_bytes(summary) + b"\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normalized", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--private-details", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.normalized, args.report, args.private_details), ensure_ascii=False))


if __name__ == "__main__":
    main()
