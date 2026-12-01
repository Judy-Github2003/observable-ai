"""External-source knowledge acceptance contracts. Codex, 2026-12-01."""

import hashlib
import json
from pathlib import PurePosixPath


KINDS = {"SURFACE_FORM", "LEXICAL_ENTRY", "SENSE", "SYNSET", "SEMEME", "RELATION", "CROSSWALK_CANDIDATE"}
ORIGINS = {"external_source_record", "derived_from_external_source",
           "teacher_curated_from_external_source", "synthetic_original", "project_native_original"}
STATUSES = {"CANDIDATE", "VALIDATED", "ACCEPTED", "UNKNOWN", "AMBIGUOUS", "REJECTED", "REVOKED"}
ITEM_FIELDS = {"knowledge_id", "kind", "source_identity", "content_origin", "status", "surface_forms",
               "native_label", "native_relation", "target_ids", "attributes", "source_lineage",
               "evidence_ids", "dependencies", "reason"}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode("utf-8")).hexdigest()


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def valid_hash(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= set("0123456789abcdef")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def text_list(values):
    return isinstance(values, list) and all(has_text(value) for value in values)


def source_key(row):
    identity = row["source_identity"]
    return (identity["source_id"], identity["version"], identity["native_record_id"], row["kind"])


def projected_key(row):
    # One source record can support several typed spellings, edges, or pair hypotheses.
    base = source_key(row)
    if row["kind"] == "SURFACE_FORM":
        return (*base, tuple(row["surface_forms"]))
    if row["kind"] in {"RELATION", "CROSSWALK_CANDIDATE"}:
        return (*base, row["native_relation"], tuple(row["target_ids"]), digest(row.get("attributes", {})))
    return base


def validate_lineage(row):
    identity = row.get("source_identity")
    require(isinstance(identity, dict), "source_identity_missing")
    parts = ("source_id", "version", "native_record_id")
    require(all(has_text(identity.get(key)) for key in parts), "source_identity_incomplete")
    lineage = row.get("source_lineage")
    require(isinstance(lineage, list) and lineage, "source_lineage_missing")
    local_key = tuple(identity[key] for key in parts)
    originals = []
    for entry in lineage:
        fields = ("source_id", "version", "record_id", "license_ref")
        require(isinstance(entry, dict) and all(has_text(entry.get(key)) for key in fields),
                "invalid_license_lineage")
        originals.append(tuple(entry[key] for key in fields[:-1]))
        if row["content_origin"] not in {"synthetic_original", "project_native_original"}:
            require(has_text(entry.get("attribution")) and has_text(entry.get("transformation")),
                    "source_attribution_or_transformation_missing")
            require(entry["license_ref"] != "original_author_created", "incorrect_original_label")
    require(local_key in originals, "source_identity_missing_from_lineage")
    if row["content_origin"] not in {"synthetic_original", "project_native_original"}:
        filename = identity.get("file_path")
        require(has_text(filename) and not PurePosixPath(filename.replace("\\", "/")).is_absolute()
                and ".." not in PurePosixPath(filename.replace("\\", "/")).parts
                and valid_hash(identity.get("file_sha256")), "invalid_source_file_pin")


def validate_tree(tree):
    require(isinstance(tree, list) and tree and
            all(isinstance(group, list) and group for group in tree), "invalid_sememe_tree_roots")
    pending = [node for group in tree for node in group]
    while pending:
        node = pending.pop()
        require(isinstance(node, dict) and has_text(node.get("name"))
                and (node.get("role") is None or has_text(node["role"]))
                and isinstance(node.get("children"), list), "invalid_sememe_node")
        pending.extend(node["children"])


def validate_item(row):
    require(isinstance(row, dict) and not set(row) - ITEM_FIELDS, "unexpected_item_fields")
    require(has_text(row.get("knowledge_id")) and row.get("kind") in KINDS, "invalid_typed_identity")
    require(row.get("content_origin") in ORIGINS and row.get("status") in STATUSES, "invalid_item_lifecycle")
    require(isinstance(row.get("attributes", {}), dict) and
            all(text_list(row.get(key, [])) for key in ("surface_forms", "target_ids", "dependencies", "evidence_ids")),
            "invalid_item_payload")
    require(bool(row.get("evidence_ids")), "evidence_ids_missing")
    validate_lineage(row)
    if row["kind"] in {"SURFACE_FORM", "LEXICAL_ENTRY"}:
        require(bool(row.get("surface_forms")), "form_required")
    for key in ("native_label", "native_relation"):
        require(row.get(key) is None or isinstance(row[key], str), "invalid_native_label")
    attributes = row.get("attributes", {})
    if row["kind"] == "SENSE" and "sememe_tree" in attributes:
        validate_tree(attributes["sememe_tree"])
    if row["kind"] in {"RELATION", "CROSSWALK_CANDIDATE"}:
        require(len(row.get("target_ids", ())) == 2 and has_text(row.get("native_relation")),
                "typed_directed_endpoints_required")


def knowledge_dependencies(row):
    deps = set(row.get("dependencies", []))
    if row["kind"] in {"RELATION", "CROSSWALK_CANDIDATE"}:
        deps.update(row["target_ids"])
    if row["kind"] == "SENSE" and row["source_identity"]["source_id"] == "COW-1.1":
        deps.update(row.get("target_ids", ()))
    return sorted(deps)


def validate_binding(row, available):
    """Validate evidence-bearing endpoints while retaining source-native identities."""
    attrs = row.get("attributes", {})
    targets = row.get("target_ids", [])
    if row["kind"] == "SENSE" and row["source_identity"]["source_id"] == "COW-1.1":
        require(len(targets) == 1, "cow_sense_requires_one_synset")
        synset = available.get(targets[0])
        require(synset and synset["kind"] == "SYNSET" and source_key(synset)[:2] == source_key(row)[:2],
                "cow_sense_synset_identity_mismatch")
    if row["kind"] not in {"RELATION", "CROSSWALK_CANDIDATE"}:
        return
    endpoints = [available.get(target) for target in targets]
    require(all(endpoints), "endpoint_missing")
    if row["kind"] == "RELATION":
        require(all(source_key(end)[:2] == source_key(row)[:2] for end in endpoints),
                "native_relation_crosses_source_version")
        return
    method = attrs.get("match_method")
    if method != "EXACT_UNIQUE_ILI":
        require(method == "SHARED_SPELLING" or row["status"] in {"AMBIGUOUS", "UNKNOWN"},
                "crosswalk_needs_explicit_source_evidence")
        return
    require(set(end["source_identity"]["source_id"] for end in endpoints) == {"COW-1.1", "OMW-EN-2.0"}
            and all(end["kind"] == "SYNSET" for end in endpoints), "ili_requires_cow_and_omw_synsets")
    if row["content_origin"] not in {"synthetic_original", "project_native_original"}:
        require(attrs.get("global_cardinalities") == {"COW-1.1": 1, "OMW-EN-2.0": 1},
                "missing_exact_ili_global_cardinality_attestation")
    ili = attrs.get("ili")
    require(has_text(ili) and ili != "in" and all(end.get("attributes", {}).get("ili") == ili for end in endpoints),
            "ili_evidence_mismatch")
    owned = {(entry["source_id"], entry["version"], entry["record_id"])
             for entry in row["source_lineage"]}
    require(all(source_key(end)[:3] in owned for end in endpoints), "crosswalk_lineage_missing_endpoint")


def validate_lessons(lessons, ids):
    require(isinstance(lessons, list) and 4 <= len(lessons) <= 8, "four_to_eight_research_elus_required")
    installed = set()
    covered = set()
    for lesson in lessons:
        identity = lesson.get("research_elu_id")
        require(has_text(identity) and identity not in installed and has_text(lesson.get("version")) and
                has_text(lesson.get("learning_objective")), "invalid_research_elu")
        require(lesson.get("content_origin") in ORIGINS and
                lesson.get("activation_policy") == "VALIDATE_THEN_ACTIVATE",
                "unsupported_research_elu_policy")
        for field in ("examples", "counterexamples", "checks", "source_lineage", "license_lineage"):
            require(isinstance(lesson.get(field), list) and bool(lesson[field]) and
                    all(isinstance(entry, dict) for entry in lesson[field]), "incomplete_research_elu_" + field)
        require(text_list(lesson.get("knowledge_item_ids")) and
                text_list(lesson.get("dependencies", [])), "invalid_research_elu_dependencies")
        members = set(lesson["knowledge_item_ids"])
        require(members and len(members) == len(lesson["knowledge_item_ids"])
                and members <= ids and set(lesson.get("dependencies", ())) <= installed,
                "research_elu_unknown_item_or_dependency")
        covered.update(members)
        installed.add(identity)
    require(covered == ids, "lesson_inventory_mismatch")
