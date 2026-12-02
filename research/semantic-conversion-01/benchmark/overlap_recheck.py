"""Independent SC02 contamination audit of frozen SCV2 question artifacts.

Codex, 2026-12-02. Only aggregates may be published. Gold is never opened.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3
from unicodedata import category, normalize


PARENT_SHA256 = "42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991"
COMPLETE_TEXT_FIELDS = ("source_text", "text", "sentence", "context", "transcript", "utterance",
                        "content", "document_text")
EXACT_HASH_FIELDS = ("text_sha256", "document_text_sha256", "utterance_sha256", "context_sha256",
                     "exact_text_sha256", "source_text_sha256", "transcript_sha256")
FOLDED_HASH_FIELDS = ("nfkc_folded_text_sha256",)
RELEVANT_KINDS = (
    "WSD_CONTEXT_OBSERVATION", "PREDICATE_OCCURRENCE", "ARGUMENT_BINDING",
    "DISCOURSE_EDU", "DISCOURSE_RELATION", "DIALOGUE_ACT", "DIALOGUE_STATE_UPDATE",
    "DIALOGUE_REFERENCE_UPDATE", "DIALOGUE_REPAIR", "TOPIC_TRANSITION", "EVENT_INSTANCE",
    "EVENT_ARGUMENT", "EVENT_RELATION", "SENTENCE_SEMANTIC_VIEW", "GRAMMAR_APPLICATION",
    "SELECTION_CONSTRAINT", "VALENCY_FRAME", "CONSTRUCTION_INSTANCE",
)


def fingerprint(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def digest(text):
    return sha256(text.encode()).hexdigest()


def folded(text):
    """Fold punctuation and spacing, with the normalization used by source audits."""
    return "".join(char for char in normalize("NFKC", text)
                   if not char.isspace() and not category(char).startswith("P"))


def read_input_groups(directory):
    manifest = json.loads((directory / "split_manifest.json").read_bytes())
    output = {}
    for group, summary in manifest["groups"].items():
        part = directory / f"{group}.input.jsonl"
        if fingerprint(part) != summary["input_sha256"]:
            raise ValueError(f"frozen inputs differ for {group}")
        with part.open("rb") as stream:
            rows = [json.loads(line) for line in stream]
        ids = {row["id"] for row in rows}
        if len(rows) != len(ids) or len(rows) != summary["units"]:
            raise ValueError(f"frozen IDs/count differ for {group}")
        output[group] = rows
    return manifest, output


class CrossReference:
    def __init__(self, inputs):
        self.exact_keys = defaultdict(set)
        self.folded_keys = defaultdict(set)
        self.text_keys = set()
        self.matches = defaultdict(set)
        for group in inputs.values():
            for row in group:
                self.text_keys.update(row["turns"])
        for text in sorted(self.text_keys):
            for value in {text, normalize("NFC", text), text.strip()}:
                self.exact_keys[digest(value)].add(text)
            if value := folded(text):
                for spelling in {value, value.casefold()}:
                    self.folded_keys[digest(spelling)].add(text)
                    self.folded_keys[spelling].add(text)

    def register(self, targets, source, method, owner):
        for text in targets:
            self.matches[text].add((source, method, owner))

    def register_text(self, value, source, owner):
        if value in self.text_keys:
            self.register({value}, source, "exact_text", owner)
        normalized = folded(value)
        if normalized:
            self.register(self.folded_keys.get(normalized, ()), source, "folded_text", owner)

    def register_hash(self, value, source, method, owner):
        index = self.exact_keys if method == "raw_text_sha256" else self.folded_keys
        self.register(index.get(value, ()), source, method, owner)


def scan_parent(path, target):
    stats = Counter()
    sources = Counter()
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        placeholders = ",".join("?" for _ in RELEVANT_KINDS)
        # Explicitly use canonical SC02 semantic_payload, whose field names are
        # pinned in the verified SC02 source adapters.
        query = ("SELECT source,kind,query,json_extract(body,'$.semantic_payload') "
                 f"FROM knowledge WHERE kind IN ({placeholders})")
        for source, kind, lookup, body in connection.execute(query, RELEVANT_KINDS):
            stats["parent_rows_scanned"] += 1
            sources[source] += 1
            if body is None:
                stats["rows_missing_semantic_payload"] += 1
                continue
            value = json.loads(body)
            for field in COMPLETE_TEXT_FIELDS:
                if isinstance(value.get(field), str) and value[field]:
                    target.register_text(value[field], source, f"{kind}.{field}")
                    stats["complete_text_fields_scanned"] += 1
            if kind == "SENTENCE_SEMANTIC_VIEW" and lookup and source != "CROSSWOZ":
                target.register_text(lookup, source, f"{kind}.query")
                stats["sentence_query_fields_scanned"] += 1
            for fields, method in ((EXACT_HASH_FIELDS, "raw_text_sha256"),
                                   (FOLDED_HASH_FIELDS, "folded_text_sha256")):
                for field in fields:
                    if isinstance(value.get(field), str) and len(value[field]) == 64:
                        target.register_hash(value[field], source, method, f"{kind}.{field}")
                        stats[method + "_fields_scanned"] += 1
    finally:
        connection.close()
    return dict(stats), dict(sources)


def classify_inputs(groups, target):
    public, private = {}, {}
    for name, rows in groups.items():
        metrics, by_group, by_source, by_method, by_owner = Counter(), Counter(), Counter(), Counter(), Counter()
        kept, excluded, turns, touched = [], [], {}, {}
        for row in rows:
            options = [target.matches.get(turn, set()) for turn in row["turns"]]
            matched = [i for i, findings in enumerate(options) if findings]
            allowed = [i for i, findings in enumerate(options) if not findings]
            any_source = set().union(*options)
            identity = row["id"]
            metrics["units_checked"] += 1
            metrics["turns_checked"] += len(options)
            metrics["matched_turns"] += len(matched)
            if not allowed:
                excluded.append(identity)
                metrics["excluded_units"] += 1
            else:
                kept.append(identity)
                if len(options) > 1 and matched:
                    metrics["mixed_sessions_retained"] += 1
            if len(options) > 1:
                turns[identity] = allowed
            if matched:
                touched[identity] = matched
                metrics["units_with_prior_overlap"] += 1
                by_group[row["group"]] += 1
                by_source.update(set(source for source, _, _ in any_source))
                by_method.update(set(method for _, method, _ in any_source))
                by_owner.update(set(owner for _, _, owner in any_source))
                has_exact = any(method in {"exact_text", "raw_text_sha256"} for _, method, _ in any_source)
                metrics["units_with_exact_prior_overlap"] += has_exact
                metrics["units_with_only_folded_prior_overlap"] += not has_exact
        private[name] = {"allowed_ids": kept, "excluded_ids": excluded,
                         "allowed_session_turns": turns, "matched_turn_indices": touched}
        public[name] = {"counts": dict(metrics), "overlap_units_by_exam_group": dict(by_group),
                        "overlap_units_by_prior_source": dict(by_source),
                        "overlap_units_by_evidence_method": dict(by_method),
                        "overlap_units_by_payload_evidence_field": dict(by_owner)}
    return public, private


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def audit(database, exam, public_path, private_path):
    parent_hash = fingerprint(database)
    if parent_hash != PARENT_SHA256:
        raise ValueError("SC02 release differs from the frozen parent")
    _, groups = read_input_groups(exam)
    target = CrossReference(groups)
    scanned, sources = scan_parent(database, target)
    public, private = classify_inputs(groups, target)
    receipt = {
        "version": "SCV2-SC02-OVERLAP-RECHECK-1",
        "scope": "complete input, not independent semantic equivalence or substring matching",
        "prior_sha256": parent_hash,
        "frozen_manifest_sha256": fingerprint(exam / "split_manifest.json"),
        "gold_read": False,
        "parent_scan": scanned,
        "parent_rows_by_source": sources,
        "distinct_input_texts_examined": len(target.text_keys),
        "policies": {"single_turn": "exclude if exact or punctuation/space/NFKC folded match",
                     "multi_turn": "skip matching turns; retain only if novel annotated turns remain",
                     "financial_documents": "exact entire document or complete folded text, never a fragment"},
        "splits": public,
    }
    write(private_path, {"version": receipt["version"], "splits": private})
    write(public_path, receipt)
    return receipt


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--exam", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-ids", type=Path, required=True)
    args = parser.parse_args()
    receipt = audit(args.source_db.resolve(), args.exam, args.output, args.private_ids)
    print(json.dumps({name: row["counts"] for name, row in receipt["splits"].items()},
                     ensure_ascii=False, sort_keys=True))
