"""External-provenance research ELUs over TRAIN only. Codex, 2026-12-01."""

import argparse
from pathlib import Path

from cohort import COW, HOW, canonical, read_json, sha, write_json


LESSONS = (
    ("forms", "Separate observed surface form and source-scoped lexical entry.", (),
     ("A spelling and its two source entries keep distinct identities.",
      "Two identical surface strings force the entries to share one identity.")),
    ("senses", "Keep source-specific senses separate and validate synset membership.", ("forms",),
     ("Each sense retains its recorded synset and entry.",
      "Two senses with equal spelling are merged even though their synsets differ.")),
    ("relations", "Record the direction and source-specific type of lexical edges.", ("senses",),
     ("The ordered endpoints are licensed by the source-native edge.",
      "Read a forward relation as its reverse when the reverse has no evidence.")),
    ("sememes", "Retain sememe catalogue identities, tree alternatives and native edge roles.", ("forms",),
     ("A role-labelled child stays attached to its explicit parent in the original tree.",
      "A name that occurs twice automatically identifies exactly one path.")),
    ("alignment", "Distinguish an exact ILI relation from an ambiguous spelling overlap.",
     ("senses", "sememes"),
     ("An exact pinned ILI attestation has distinct endpoints and two source lineages.",
      "A COW sense and a HowNet sense with equal spelling gain accepted identity.")),
    ("correction", "Use typed sememe relations and test dependent revocation and restoration.",
     ("sememes",),
     ("Revoking a source-backed endpoint invalidates its dependent edge until restore.",
      "Restore an unrelated version, reactivate the edge, and discard the original receipt.")),
)


def lesson_slot(item):
    kind = item["kind"]
    source = item["source_identity"]["source_id"]
    if kind in {"SURFACE_FORM", "LEXICAL_ENTRY"}:
        return "forms"
    if kind == "CROSSWALK_CANDIDATE":
        return "alignment"
    if kind == "RELATION":
        return "relations" if source == COW else "correction"
    if source == HOW:
        return "sememes"
    if kind in {"SYNSET", "SENSE"}:
        return "senses"
    raise ValueError(f"unassigned knowledge type: {kind}")


def unit_id(slug):
    return "nlpk-lesson-" + slug


def build_lessons(cohort):
    train = [row["item"] for row in cohort["items"] if row["split"] == "TRAIN"]
    groups = {slug: [] for slug, *_ in LESSONS}
    ownership = {}
    for item in train:
        lesson = lesson_slot(item)
        groups[lesson].append(item)
        ownership[item["knowledge_id"]] = lesson

    result = []
    for slug, objective, prereqs, (positive, negative) in LESSONS:
        items = sorted(groups[slug], key=lambda item: item["knowledge_id"])
        if not items:
            raise ValueError(f"missing TRAIN evidence for research lesson: {slug}")
        cited, licenses = {}, {}
        for item in items:
            for line in item["source_lineage"]:
                key = (line["source_id"], line["version"], line["record_id"])
                cited.setdefault(key, line)
                licenses.setdefault(line["source_id"], {
                    "source_id": line["source_id"], "license_ref": line["license_ref"],
                    "redistribution_status": line["redistribution_status"],
                    "attribution": line["attribution"], "license_url": line["license_url"],
                })
            absent = set(item["dependencies"]) - ownership.keys()
            if absent:
                raise ValueError(f"TRAIN teaching dependency outside TRAIN: {len(absent)}")
        observed = {ownership[dependency] for item in items for dependency in item["dependencies"]}
        prerequisites = sorted((observed | set(prereqs)) - {slug})
        selected = items[0]
        obj_id = selected["knowledge_id"]
        result.append({
            "research_elu_id": unit_id(slug), "version": "1.0.0", "learning_objective": objective,
            "content_origin": "teacher_curated_from_external_source",
            "knowledge_item_ids": [item["knowledge_id"] for item in items],
            "examples": [
                {"origin": "synthetic_original", "principle": positive},
                {"origin": "derived_from_external_source", "knowledge_item_id": obj_id,
                 "source_lineage": selected["source_lineage"], "evidence_ids": selected["evidence_ids"]},
            ],
            "counterexamples": [
                {"origin": "synthetic_original", "principle": negative, "expected": "REJECTED"},
                {"origin": "synthetic_original", "principle":
                 "Missing exact evidence leaves the interpretation unresolved.", "expected": "UNKNOWN"},
            ],
            "checks": [
                {"check_id": f"{slug}:provenance", "operation": "PROVENANCE",
                 "knowledge_item_id": obj_id, "expect": "source identity, record and license preserved"},
                {"check_id": f"{slug}:kind", "operation": "SOURCE_KIND",
                 "knowledge_item_id": obj_id, "expect": selected["kind"]},
                {"check_id": f"{slug}:revoke-restore", "operation": "REVOKE_RESTORE",
                 "knowledge_item_id": obj_id,
                 "expect": "dependent knowledge disabled and original state digest restored"},
            ],
            "dependencies": [unit_id(x) for x in prerequisites],
            "source_lineage": [cited[key] for key in sorted(cited)],
            "license_lineage": [licenses[key] for key in sorted(licenses)],
            "validation_contract": {
                "version": "nlpk-lineage-and-class-check-v1",
                "concepts": sorted({item["kind"] for item in items}),
                "requires": ["unique versioned identity", "evidence and license lineage",
                             "active typed dependencies", "observational crosswalks stay unresolved"],
                "mastery_evidence": ["accepted identifiers", "unknown/ambiguous identifiers",
                                     "snapshot hash", "validation events", "revoke and restore comparison"],
            },
            "activation_policy": "VALIDATE_THEN_ACTIVATE",
        })
    prior = set()
    for unit in result:
        if not set(unit["dependencies"]) <= prior:
            raise ValueError("invalid research ELU dependency order")
        prior.add(unit["research_elu_id"])
    if len(train) != sum(len(unit["knowledge_item_ids"]) for unit in result):
        raise ValueError("teaching catalogue completeness failure")
    return result


def teaching_summary(lessons):
    return {
        "data_disposition": "LOCAL_ONLY",
        "private_path": "private/lessons.json",
        "lesson_payload_sha256": sha(canonical(lessons) + b"\n"),
        "lessons": [{
            "research_elu_id": unit["research_elu_id"], "version": unit["version"],
            "learning_objective": unit["learning_objective"], "content_origin": unit["content_origin"],
            "dependencies": unit["dependencies"],
            "knowledge_item_count": len(unit["knowledge_item_ids"]),
            "versioned_source_count": len(unit["license_lineage"]),
            "checks": [x["operation"] for x in unit["checks"]],
            "unit_sha256": sha(canonical(unit)),
        } for unit in lessons],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--public-catalogue", type=Path)
    opts = parser.parse_args()
    if opts.output.exists():
        raise FileExistsError(opts.output)
    lessons = build_lessons(read_json(opts.cohort))
    write_json(opts.output, lessons)
    if opts.public_catalogue:
        write_json(opts.public_catalogue, teaching_summary(lessons))
    for item in teaching_summary(lessons)["lessons"]:
        print(f"{item['research_elu_id']}: {item['knowledge_item_count']} items", flush=True)


if __name__ == "__main__":
    main()
