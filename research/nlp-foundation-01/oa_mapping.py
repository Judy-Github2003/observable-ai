"""Inactive review proposals backed by NLP-IR. Codex, 2026-12-01."""

import hashlib

from nlpir import identity, json_bytes


def evidence_link(item):
    return {
        "ir_id": item["document"]["document_id"],
        "source_records": item["provenance"]["source_records"],
        "license_lineage": item["provenance"]["license_lineage"],
        "evidence_ids": [entry["evidence_id"] for entry in item["evidence"]],
    }


def class_candidate(item, family, native_id, description):
    # A source-scoped facet is stable without claiming identity with a student Class.
    return {
        "candidate_id": identity("oa-research", family, item["document"]["document_id"], native_id),
        "target": "CLASS", "family": family, "native_id": native_id, "description": description,
        "status": "PROPOSED", "executable": False, **evidence_link(item),
    }


def lexical_facets(item):
    if item["status"] in {"ERROR", "REJECTED"}:
        return []
    kind, knowledge = item["record_kind"], item["knowledge"]
    native_id = item["provenance"]["source_records"][0]["record_id"]
    families = {"lexical_sense": "lexical_sense", "synset": "synset", "sememe_sense": "sememe_sense",
                "sememe": "sememe", "frame_schema": "event_frame", "verb_class": "verb_class",
                "predicate_roleset": "predicate_sense", "propbank_roleset": "predicate_sense"}
    family = families.get(kind)
    if family is None:
        return []
    result = [class_candidate(item, family, native_id, knowledge)]
    if kind == "frame_schema":
        result.extend(class_candidate(item, "frame_role", slot["qualified_role_id"], slot)
                      for slot in knowledge.get("elements", []) if slot.get("qualified_role_id"))
    return result


def syntax_observations(item):
    # Treebank evidence describes syntax; arguments require a separate annotation.
    for arc in item["dependencies"]:
        yield {"target": "GRAMMAR_OBSERVATION", "executable": False,
               "status": "OBSERVED", "dependency": arc, **evidence_link(item)}


def role_matches(role, scope, crosswalks):
    """Retain every equally scoped candidate; general role spelling is insufficient."""
    found = []
    for entry in crosswalks:
        source = entry["source_role"]
        constraints = {key: value for key, value in entry["scope"].items() if value is not None}
        if (source["scheme"], source["role_id"]) != (role["scheme"], role["source_role_id"]):
            continue
        if (entry["status"] not in {"PROPOSED", "REVIEWED", "ACCEPTED"}
                or entry["relation"] == "unmapped" or not constraints or not entry["evidence"]):
            continue
        if all(scope.get(key) == value for key, value in constraints.items()):
            found.append(entry)
    status = {0: "UNKNOWN", 1: "CANDIDATE"}.get(len(found), "AMBIGUOUS")
    return {"status": status, "candidates": found}


def teaching_draft(candidates, *, reviewed_native_ref=None):
    """An ELU review envelope whose source rights and executable contract remain explicit."""
    candidates = list(candidates)
    if not candidates or any(candidate["target"] != "CLASS" for candidate in candidates):
        raise ValueError("teaching draft requires source-backed Class candidates")
    evidence = [{key: candidate[key] for key in (
        "ir_id", "source_records", "license_lineage", "evidence_ids"
    )} for candidate in candidates]
    class_ids = [candidate["candidate_id"] for candidate in candidates]
    draft_key = hashlib.sha256(json_bytes(sorted(class_ids))).hexdigest()[:24]
    return {
        "draft_id": "nlpf01:elu-draft:" + draft_key,
        "target": "ELU", "status": "NEEDS_REVIEW", "executable": False,
        "class_candidates": class_ids, "evidence": evidence,
        "def_mapping": {
            "target": "DEF", "status": "REUSE_REVIEW" if reviewed_native_ref else "UNMAPPED",
            "existing_reference": reviewed_native_ref, "executable": False,
            "required_checks": ["native signature", "typed inputs", "preconditions", "permissions",
                                "implementation hash", "independent validation"],
        },
        "requirements": ["review upstream rights", "native Class validation", "positive and negative examples",
                         "compatible ELU provenance and dependency contracts", "activation review"],
    }


def goal_candidate(item, native_concept, entity, roles, *, scope, semantic_alternatives=1):
    """Expose only a research preview; authority must be checked by a separate native layer."""
    suspended = any(operator["type"] in {"NEGATION", "CONDITION", "QUOTATION", "MODALITY"}
                    for operator in item["operators"])
    if item["status"] in {"ERROR", "REJECTED"} or scope.get("intent") != "QUERY" or suspended:
        status, reason = "REJECTED", "source_error_or_nonquery_scope"
    elif item["status"] == "AMBIGUOUS" or semantic_alternatives > 1:
        status, reason = "AMBIGUOUS", "competing_semantic_interpretations"
    elif (semantic_alternatives != 1 or not entity or not roles or
          any(not isinstance(entity_id, str) or not entity_id for entity_id in roles.values()) or
          scope.get("commitment") != "RESOLVED"):
        status, reason = "UNKNOWN", "typed_bindings_or_scope_unresolved"
    else:
        status, reason = "CANDIDATE", "requires_native_snapshot_authority_type_and_scope_review"
    alternative_id = hashlib.sha256(json_bytes([native_concept, entity, roles, scope])).hexdigest()
    return {
        "candidate_id": identity(item["document"]["document_id"], "goal-preview", alternative_id),
        "concept": native_concept, "entity": entity, "roles": roles, "scope": scope,
        "authority_requirements": ["active native capability", "typed roles", "verified entity",
                                   "provider disambiguation", "native authority and scope"],
        "evidence_ids": [entry["evidence_id"] for entry in item["evidence"]],
        "status": status, "reason": reason, "executable": False,
    }
