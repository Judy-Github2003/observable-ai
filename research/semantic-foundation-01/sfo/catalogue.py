"""Codex, 2026-12-01: mine auditable syntactic candidates from frozen UD training annotations."""

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import json
from pathlib import Path

from .aes import EvidenceLedger, digest, file_digest


VERSION = "oa-grammar-catalogue/1.0.0"
CREATED_AT = "2026-12-01"
HISTORICAL_ID = "UD-GSDSIMP-R2.17"
CONTENT_HASH = "13213f2fe2d4340c7d45fbd7b77dafeb2748a874b6f71b0fc3743a995c460b95"
TRAIN_HASH = "956636fe612a1166e8b19e7413fee2e73d68231aca2f0455be2c616b947d629d"
INPUT_PATH = "normalized-replay/UD-ZH-GSDSIMP.jsonl"
TRAIN_PATH = "ud-gsdsimp-r2.17/zh_gsdsimp-ud-train.conllu"
CONVERTER = "cb84ff1b5bcf2a16b36fc1c6dfd556a31c8802ce"
SOURCE_AUTHORITY = "NLP-FOUNDATION-01 frozen converter"
MIN_WITNESSES = 3
SAMPLE_MAX = 3


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")


def historical_source():
    return {
        "source_id": HISTORICAL_ID, "version": "2.17",
        "title": "Universal Dependencies Mandarin Chinese GSDSimp",
        "source_type": "TREEBANK",
        "official_url": "https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/tree/7b61ed473f963e911788efdf1f478154bc1053e4",
        "organization": "Universal Dependencies", "authors": ["Peng Qi", "Koichi Yasuoka"],
        "language_profiles": ["cmn-Hans-written-wiki"], "genres": ["Wiki"],
        "annotation_units": ["token", "basic dependency"], "annotation_scheme": "UD-v2",
        "reported_counts": {"sentences": 4997, "syntactic_words": 123289},
        "local_counts": {"sentences": 4997, "train": 3997, "dev": 500, "test": 500},
        "annotator_process": {"method": "Converted and partially corrected upstream"},
        "known_limitations": ["Train derivations are scope-limited to written Wiki dependencies.",
                              "Roles, scope and dialogue are absent in this syntax layer."],
        "rights": {
            "code_license": None, "raw_data_license": None, "annotation_license": "CC BY-SA 4.0",
            "model_license": None, "access_agreement": "Official public upstream release",
            "redistribution_raw": "Composite source text remains local",
            "redistribution_derived": "Source-native witness catalogue remains local",
            "attribution": ["UD Chinese GSDSimp v2.17, Peng Qi and Koichi Yasuoka"],
        },
        "quality_profile": {
            "provenance": "Frozen upstream commit and native file hash",
            "authority": "UD GSDSimp maintainers",
            "guideline_clarity": "UD v2 scheme and Chinese relation documentation available",
            "annotator_independence": "Partially automatically converted annotations",
            "agreement": "UNKNOWN",
            "adjudication": "Manual corrections documented, item-level adjudication UNKNOWN",
            "coverage": "Simplified written Mandarin Wiki syntax",
            "reproducibility": "Pinned historical converter and exact normalized file checksum",
            "source_independence": "UD Chinese GSD ancestor, one source group",
            "representativeness": "Wiki genre only",
            "version_stability": "Release 2.17 is frozen locally",
            "license_certainty": "Annotation rights documented; source text rights separate",
        },
        "retrieval_status": "LOCAL_EXISTING",
        "files": [{"path": TRAIN_PATH, "bytes": 9321012, "sha256": TRAIN_HASH}],
    }


@dataclass(frozen=True, order=True)
class Pattern:
    shape: str
    root_pos: str
    arcs: tuple

    def label(self):
        return "+".join(sorted(arc[0] for arc in self.arcs))

    def structure(self):
        return {
            "shape": self.shape, "root_upos": self.root_pos,
            "arcs": [{"relation": relation, "dependent_upos": pos, "position": side}
                     for relation, pos, side in self.arcs],
        }


def projections(row):
    """Return exact native arcs and their sibling and grandchild projections."""
    words = {t["token_id"]: (idx, t["upos"]) for idx, t in enumerate(row["tokens"])
             if t["node_kind"] == "word" and t["upos"] not in (None, "_", "PUNCT", "X", "SYM")}
    children = defaultdict(list)
    for edge in row["dependencies"]:
        head, child = edge["head_id"], edge["dependent_id"]
        if edge["relation_scheme"] != "UD-v2" or head not in words or child not in words:
            continue
        head_pos, child_pos = words[head], words[child]
        label = edge["source_relation"]
        side = "before" if child_pos[0] < head_pos[0] else "after"
        feature = (label, child_pos[1], side)
        children[head].append((feature, child))
        yield Pattern("arc", head_pos[1], (feature,)), (head, child)
    for head, branches in children.items():
        ordered = sorted(branches, key=lambda pair: words[pair[1]][0])
        for i, (feature, child) in enumerate(ordered):
            for next_feature, next_child in ordered[i+1:]:
                yield Pattern("siblings", words[head][1], (feature, next_feature)), (head, child, next_child)
            for nested_feature, nested_child in children.get(child, ()):
                yield Pattern("chain", words[head][1], (feature, nested_feature)), (head, child, nested_child)


def stable_text_hash(text):
    return digest("".join(text.split()))


def collect(rows, *, path=TRAIN_PATH, checksum=TRAIN_HASH):
    counts = Counter()
    samples = defaultdict(list)
    splits = Counter()
    seen_text = set()
    for row in rows:
        doc = row["document"]
        splits[doc["split"]] += 1
        if doc["split"] != "train":
            continue
        fingerprint = stable_text_hash(doc["text"])
        if fingerprint in seen_text:
            continue
        seen_text.add(fingerprint)
        native = row["provenance"]["source_records"]
        if len(native) != 1 or native[0]["source_id"] != "UD-ZH-GSDSIMP" or (
            native[0]["source_file_sha256"] != checksum or native[0]["path"] != path
            or native[0]["version"] != "2.17"
        ):
            raise ValueError("normalized training item has unexpected native provenance")
        sentence = native[0]["record_id"]
        support = {"source_id": HISTORICAL_ID, "version": "2.17", "record_id": sentence,
                   "file_sha256": checksum}
        unique = {}
        for pattern, token_ids in projections(row):
            unique.setdefault(pattern, token_ids)
        for pattern, token_ids in unique.items():
            counts[pattern] += 1
            if len(samples[pattern]) < SAMPLE_MAX:
                witness = {"source_ref": support, "token_ids": list(token_ids),
                           "source_locator": native[0]["locator"], "split": "train"}
                samples[pattern].append(witness)
    return counts, samples, {"observed_splits": dict(splits), "unique_train_texts": len(seen_text)}


def select(counts, limit):
    """Allocate by structural family across frequency-ranked candidate queues."""
    groups = defaultdict(deque)
    eligible = (p for p, n in counts.items() if n >= MIN_WITNESSES)
    for pattern in sorted(eligible, key=lambda p: (-counts[p], p)):
        groups[(pattern.shape, pattern.label())].append(pattern)
    ordered = sorted(groups, key=lambda group: (-counts[groups[group][0]], group))
    output = []
    while ordered and len(output) < limit:
        for group in ordered:
            output.append(groups[group].popleft())
            if len(output) == limit:
                return output
        ordered = [group for group in ordered if groups[group]]
    return output


def nearby_patterns(pattern):
    """Give a structural counterexample using the same categories and changed direction."""
    relation, pos, side = pattern.arcs[0]
    opposite = "after" if side == "before" else "before"
    return Pattern(pattern.shape, pattern.root_pos, ((relation, pos, opposite), *pattern.arcs[1:]))


def build_catalogue(counts, samples, limit):
    source = historical_source()
    ledger = EvidenceLedger([source], {SOURCE_AUTHORITY: {
        "group": "frozen-converter",
        "record_kinds": ["DETERMINISTIC_DERIVATION", "SOURCE_ANNOTATION"],
        "native_sources": [[HISTORICAL_ID, "2.17"]],
    }})
    entries = []
    witnessed = set()
    for pattern in select(counts, limit):
        shape = pattern.structure()
        alt = nearby_patterns(pattern).structure()
        subject = digest(shape)
        grammar_id = f"OA:SF01:UD217:{subject}"
        evidence_id = f"{grammar_id}:derivation"
        examples = samples[pattern]
        origin_ids = []
        for witness in examples:
            native_ref = witness["source_ref"]
            origin = f"OA:SF01:UD217:NATIVE:{native_ref['record_id']}"
            origin_ids.append(origin)
            if origin in witnessed:
                continue
            observed = {
                "evidence_id": origin, "evidence_kind": "SOURCE_ANNOTATION",
                "status": "SOURCE_GOLD", "claim_id": origin,
                "source_refs": [native_ref],
                "independence": {"reviewer_type": "pinned source import",
                                 "correlation_risks": ["Native dependency annotations and one corpus"]},
                "scope": {"language_profile": "cmn-Hans-written-wiki", "domain": "Wikipedia syntax",
                          "annotation_scheme": "UD-v2"},
                "created_by": SOURCE_AUTHORITY, "created_at": CREATED_AT,
            }
            ledger.register(observed, actor=SOURCE_AUTHORITY,
                            reason="Reference to published native dependency annotations",
                            affected_items=[origin], code_version=VERSION)
            witnessed.add(origin)
        evidence = {
            "evidence_id": evidence_id, "evidence_kind": "DETERMINISTIC_DERIVATION",
            "status": "HYPOTHESIS", "claim_id": grammar_id,
            "source_refs": [w["source_ref"] for w in examples],
            "independence": {"reviewer_type": "mechanical source projection",
                             "correlation_risks": ["Shared source, genre and annotation pipeline"]},
            "scope": {"language_profile": "cmn-Hans-written-wiki", "domain": "Wikipedia syntax",
                      "annotation_scheme": "UD-v2"},
            "created_by": SOURCE_AUTHORITY, "created_at": CREATED_AT,
        }
        ledger.register(evidence, actor=SOURCE_AUTHORITY, reason="Recurring native basic arcs",
                        affected_items=[grammar_id], code_version=VERSION)
        entries.append({
            "grammar_id": grammar_id, "version": VERSION,
            "language_profile": "cmn-Hans-written-wiki", "level": "SYNTAX",
            "name": f"UD {pattern.shape} {pattern.root_pos} {pattern.label()}",
            "theory_views": [{"framework": "UD-v2", "projection": "BASIC_DEPENDENCY"}],
            "form": shape | {"register": "Wiki written", "support_sentences": counts[pattern]},
            "meaning": {"observation": "The typed directed native subgraph recurs in training.",
                        "semantic_interpretation": "UNASSESSED"},
            "constraints": {"origin_split": "train", "requires_all_listed_arcs": True,
                            "head_index_positions": "relative to local head",
                            "additional_dependents_allowed": True,
                            "gaps_between_nodes_allowed": True},
            "semantic_slots": [], "composition_operation": None, "scope_behavior": None,
            "examples": examples,
            "counterexamples": [{"kind": "SYNTHETIC_STRUCTURAL_MISMATCH", "structure": alt,
                                 "grammaticality": "UNASSESSED"}],
            "minimal_pairs": [{"kind": "STRUCTURAL_CONTRAST", "observed": shape,
                               "changed": alt, "changed_feature": "relative side of first arc"}],
            "variants": [],
            "competing_analyses": [{"status": "UNASSESSED", "question": "Which construction and semantics does the syntax serve?"}],
            "limitations": [
                "Presence in the source does not establish a grammaticality judgment or an obligatory slot.",
                "UPOS positions and dependency labels do not license semantic roles, frames or effects.",
            ],
            "evidence_ids": [evidence_id, *origin_ids], "source_ids": [HISTORICAL_ID],
            "status": "CANDIDATE",
            "student_mapping": {"activation": "NEVER_AUTO_ACTIVATE", "semantic_operation": None},
            "review_history": [{"operation": "MECHANICAL_EXTRACTION", "independence": "UNASSESSED"}],
        })
    return entries, ledger.snapshot()


def read_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def compile_historical(input_path, private_dir, manifest_path, limit=200):
    actual = file_digest(input_path)
    if actual != CONTENT_HASH:
        raise ValueError("historical input checksum mismatch")
    counts, samples, receipt = collect(read_rows(input_path))
    entries, ledger = build_catalogue(counts, samples, limit)
    write_json(private_dir / "ud217_grammar_candidates.json", entries)
    write_json(private_dir / "ud217_evidence_registry.json", ledger)
    manifest = {
        "version": VERSION,
        "source": {"id": HISTORICAL_ID, "upstream_version": "2.17",
                   "upstream_train_sha256": TRAIN_HASH, "frozen_converter_commit": CONVERTER},
        "generation_input": {"logical_path": INPUT_PATH, "sha256": actual},
        "generator_sha256": file_digest(Path(__file__)),
        "training": receipt,
        "counts": {"distinct_observed_patterns": len(counts),
                   "eligible_minimum_distinct_sentences": MIN_WITNESSES,
                   "eligible_patterns": sum(n >= MIN_WITNESSES for n in counts.values()),
                   "selected_source_syntax_candidates": len(entries),
                   "selected_shapes": dict(Counter(e["form"]["shape"] for e in entries)),
                   "distinct_source_native_observations": sum(
                       entry["evidence_kind"] == "SOURCE_ANNOTATION" for entry in ledger["records"]),
                   "selected_distinct_native_arc_labels": len({
                       arc["relation"] for e in entries for arc in e["form"]["arcs"]}),
                   "selected_families": len({(e["form"]["shape"], "+".join(sorted(
                       arc["relation"] for arc in e["form"]["arcs"]))) for e in entries}),
                   "selected_minimum_distinct_sentences": min(
                       (e["form"]["support_sentences"] for e in entries), default=0),
                   "source_candidate_activations": 0,
                   "source_candidate_scope_or_role_claims": 0},
        "private_outputs": {
            name: file_digest(private_dir / name) for name in
            ("ud217_grammar_candidates.json", "ud217_evidence_registry.json")
        },
        "public_scope": "Counts and code. No native sentence text or witness rows.",
    }
    write_json(manifest_path, manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-ir", type=Path, required=True)
    parser.add_argument("--private-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    result = compile_historical(args.frozen_ir, args.private_dir, args.manifest, args.limit)
    print(json.dumps(result["counts"], sort_keys=True))


if __name__ == "__main__":
    main()
