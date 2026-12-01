"""Offline NLP-IR envelopes and cross-field checks. Codex, 2026-12-01."""

import hashlib
import json
from urllib.parse import quote


VERSION = "0.2.0"
LAYERS = (
    "tokens", "dependencies", "mentions", "predicates", "arguments",
    "frames", "operators", "goal_candidates", "evidence",
)


def json_bytes(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def identity(*parts):
    return "/".join(quote(str(part), safe="") for part in parts)


def span(start, end):
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise ValueError(f"invalid nonempty code-point span: {(start, end)}")
    return {"start": start, "end": end, "offset_unit": "unicode_codepoint",
            "end_exclusive": True}


def convert_span(text, start, end, *, unit, base=0, inclusive_end=False):
    """Resolve source indices only at complete Unicode character boundaries."""
    if type(start) is not int or type(end) is not int or base not in (0, 1):
        raise ValueError("invalid source span indices")
    start, end = start - base, end - base + int(inclusive_end)
    if not 0 <= start < end:
        raise ValueError("inverted or empty source span")
    if unit == "unicode_codepoint":
        if end > len(text):
            raise ValueError("source span exceeds text")
        return span(start, end)
    encodings = {"utf8_byte": ("utf-8", 1), "utf16_code_unit": ("utf-16-le", 2)}
    encoding, divisor = encodings[unit]
    boundaries = {0: 0}
    n = 0
    for i, character in enumerate(text, 1):
        n += len(character.encode(encoding)) // divisor
        boundaries[n] = i
    if start not in boundaries or end not in boundaries:
        raise ValueError("source span splits a Unicode character or exceeds text")
    return span(boundaries[start], boundaries[end])


def record(source, file, record_id, kind, native, *, text=None, language=None,
           locator=None, status="UNKNOWN", knowledge=None, diagnostics=None, **layers):
    """Keep source reference, exact text when available, and annotation layers."""
    source_id = source["source_id"]
    version = source["version"]
    if set(layers) - set(LAYERS):
        raise TypeError(f"unknown NLP-IR layers: {set(layers) - set(LAYERS)}")
    record_id = str(record_id)
    document_id = identity(source_id, version, kind, record_id)
    provenance = {
        "pipeline_id": "oa-nlp-foundation-01", "pipeline_version": VERSION,
        "source_records": [{
            "source_id": source_id, "record_id": record_id, "version": version,
            "path": file["path"], "source_file_sha256": file["sha256"],
            "locator": locator or {},
        }],
        "tools": [],
        "transformations": [{"step": file.get("adapter") or kind, "version": VERSION}],
        "license_lineage": [{
            "source_id": source_id, "version": version, "license": source["data_license"],
            "license_url": source.get("license_url"),
        }],
    }
    result = {
        "ir_version": VERSION, "record_kind": kind,
        "document": {
            "document_id": document_id, "language": language or source.get("primary_language") or source["language"],
            "text": text, "text_sha256": (
                hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None
            ),
            "offset_unit": "unicode_codepoint", "end_exclusive": True,
        },
        "status": status, "provenance": provenance,
        "source_native": native, "knowledge": knowledge or {}, "diagnostics": diagnostics or [],
    }
    result.update({key: layers.get(key, []) for key in LAYERS})
    if not result["evidence"]:
        result["evidence"] = [{
            "evidence_id": document_id + "/source",
            "kind": "SOURCE_ANNOTATION", "source_id": source_id,
            "record_id": record_id,
        }]
    if file.get("split"):
        result["document"]["split"] = file["split"]
    return result


def validate_semantics(item):
    """Enforce references, spans and evidence across independently typed layers."""
    document = item["document"]
    text = document["text"]
    actual_hash = hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None
    if document["text_sha256"] != actual_hash:
        raise ValueError("document text checksum mismatch")

    indices = {}
    identifiers = {
        "tokens": "token_id", "mentions": "mention_id", "predicates": "predicate_id",
        "arguments": "argument_id", "frames": "frame_instance_id",
        "operators": "operator_id", "goal_candidates": "candidate_id", "evidence": "evidence_id",
    }
    for layer, field in identifiers.items():
        rows = item[layer]
        ids = {row[field] for row in rows}
        if len(ids) != len(rows) or "" in ids:
            raise ValueError(f"duplicate or empty identity in {layer}")
        indices[layer] = ids

    def ref(layer, value, nullable=False):
        if not (value in indices[layer] or nullable and value is None):
            raise ValueError(f"dangling {layer} reference: {value!r}")

    def check_span(value, expected=None):
        if value is None:
            return
        start, end = value["start"], value["end"]
        if (text is None or not 0 <= start < end <= len(text)
                or value["offset_unit"] != "unicode_codepoint" or value["end_exclusive"] is not True):
            raise ValueError(f"unverifiable span {value!r}")
        if expected is not None and text[start:end] != expected:
            raise ValueError(f"span does not resolve surface {expected!r}")

    for token in item["tokens"]:
        check_span(token["span"], token["form"])
    for arc in item["dependencies"]:
        ref("tokens", arc["dependent_id"])
        ref("tokens", arc.get("head_id"), nullable=True)
    for mention in item["mentions"]:
        check_span(mention["span"], mention["surface"])
        selected = mention.get("selected_sense_id")
        if selected is not None and selected not in {s["sense_id"] for s in mention["sense_candidates"]}:
            raise ValueError("selected sense absent from candidate list")
    arguments_by_predicate = {p: set() for p in indices["predicates"]}
    for argument in item["arguments"]:
        ref("predicates", argument["predicate_id"])
        ref("mentions", argument.get("mention_id"), nullable=True)
        check_span(argument["span"])
        arguments_by_predicate[argument["predicate_id"]].add(argument["argument_id"])
    for predicate in item["predicates"]:
        ref("mentions", predicate["mention_id"])
        selected = predicate.get("selected_predicate_sense_id")
        if selected is not None and selected not in {s["sense_id"] for s in predicate["predicate_sense_candidates"]}:
            raise ValueError("selected predicate sense absent from candidate list")
        listed = predicate["argument_ids"]
        if len(set(listed)) != len(listed) or set(listed) != arguments_by_predicate[predicate["predicate_id"]]:
            raise ValueError("predicate has inconsistent argument links")
    for frame in item["frames"]:
        ref("mentions", frame["target_mention_id"])
        for element in frame["elements"]:
            ref("mentions", element.get("mention_id"), nullable=True)
            check_span(element["span"])
    for operator in item["operators"]:
        check_span(operator["span"])
        check_span(operator.get("scope_span"))
        targets = operator.get("target_ids", [])
        scope_nodes = set().union(*(indices[key] for key in (
            "tokens", "mentions", "predicates", "arguments", "frames", "operators"
        )))
        if set(targets) - scope_nodes:
            raise ValueError("operator scope references missing nodes")
        if operator["scope_status"] == "RESOLVED" and not (operator.get("scope_span") or targets):
            raise ValueError("resolved scope requires a span or target")
    for candidate in item["goal_candidates"]:
        if candidate["executable"] is not False or not candidate["evidence_ids"]:
            raise ValueError("Goal candidate must be unexecutable and evidence-bearing")
        for evidence_id in candidate["evidence_ids"]:
            ref("evidence", evidence_id)

    provenance = item["provenance"]
    source_pairs = {(source["source_id"], source["record_id"])
                    for source in provenance["source_records"]}
    licensed = {source["source_id"] for source in provenance["license_lineage"] if source["license"]}
    if not source_pairs or {source for source, _ in source_pairs} - licensed:
        raise ValueError("incomplete source license lineage")
    for evidence in item["evidence"]:
        check_span(evidence.get("span"))
        if (evidence["source_id"], evidence["record_id"]) not in source_pairs:
            raise ValueError("evidence has no matching source record")
