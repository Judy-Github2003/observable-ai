"""OA-Treebank projection over the frozen NLP-IR adapters. Codex, 2026-12-01."""

from collections import defaultdict
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
from urllib.parse import quote
import unicodedata


VERSION = "oa-treebank-1.0.0"
SOURCE_DOCUMENT_GROUPS = {"NATIVE", "NATIVE_CHAPTER_URI", "DOCUMENTED_ORIGIN_RANGE", "SOURCE_ID_ESSAY_GROUP"}
VIEWS = (
    "tokens", "constituency", "dependencies", "constructions", "predicates",
    "arguments", "frames", "semantic_graph", "operators", "mentions",
    "coreference", "discourse_relations", "dialogue_acts", "pragmatics",
)


def text_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def file_record(path, name=None):
    with path.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return {"path": name or path.name, "bytes": path.stat().st_size,
            "sha256": digest.hexdigest()}


def load_syntax():
    # Resolve the real frozen adapter explicitly so ambient PYTHONPATH cannot shadow it.
    import sys

    foundation = Path(__file__).resolve().parents[2] / "nlp-foundation-01"
    base = importlib.util.spec_from_file_location("nlpir", foundation / "nlpir.py")
    module = importlib.util.module_from_spec(base)
    base.loader.exec_module(module)
    syntax_base = importlib.util.spec_from_file_location("_sfo_frozen_syntax", foundation / "adapters" / "syntax.py")
    adapter = importlib.util.module_from_spec(syntax_base)
    sentinel = object()
    previous = sys.modules.get("nlpir", sentinel)
    sys.modules["nlpir"] = module
    try:
        syntax_base.loader.exec_module(adapter)
    finally:
        if previous is sentinel:
            sys.modules.pop("nlpir")
        else:
            sys.modules["nlpir"] = previous
    return adapter


def qualified(*parts):
    return "/".join(quote(str(part), safe="") for part in parts)


def sentence_base(source, file, source_record_id, document_native, document_kind,
                  text, split, profile, locator, source_convention, scheme):
    sid = qualified(source["source_id"], source["version"], file["path"], source_record_id)
    document_id = qualified(source["source_id"], source["version"], document_kind, document_native)
    ref = {"source_id": source["source_id"], "source_release": source["version"],
           "native_document_id": document_native if document_kind == "NATIVE" else None,
           "document_basis": document_kind, "source_record_id": source_record_id,
           "source_file_sha256": file["sha256"], "source_file_path": file["path"],
           "annotation_scheme": scheme, "locator": locator, "conversion_version": VERSION,
           "evidence_id": f"{sid}/source", "rights": source["rights"]}
    return {"document_id": document_id, "sentence_id": sid, "language_profile": profile,
            "raw_text": text, "raw_text_sha256": text_hash(text),
            "offset_contract": {"canonical_unit": "unicode_codepoint",
                                "canonical_base": 0, "canonical_end_exclusive": True,
                                "source_convention": source_convention},
            "source_refs": [ref], "views": dict.fromkeys(VIEWS),
            "status": "NORMALIZED", "split": split}


def tag_views(row):
    row["views"]["view_status"] = {
        key: "NOT_ANNOTATED" if row["views"][key] is None else "SOURCE_NATIVE"
        for key in VIEWS
    }
    return row


def annotation_origin(row, native_id, native_label, direction=None):
    ref = row["source_refs"][0]
    return {key: ref[key] for key in ("source_id", "annotation_scheme", "source_release",
                                      "source_record_id", "source_file_sha256", "conversion_version",
                                      "evidence_id")} | {"native_id": native_id, "native_label": native_label,
                                                         "native_direction": direction}


def document_scope(source, file, comments, native_document):
    if native_document:
        return native_document, "NATIVE"
    source_id = source["source_id"]
    native_id = comments.get("sent_id", "")
    if source_id == "UD-CHINESE-BEGINNER" and comments.get("url"):
        return comments["url"], "NATIVE_CHAPTER_URI"
    if source_id in {"UD-CHINESE-HK", "UD-YUE-HK"} and native_id.isascii() and native_id.isdigit():
        # Both official READMEs specify four source-film/proceedings ranges by native sentence ID.
        for lower, upper in ((1, 410), (411, 547), (548, 650), (651, 1004)):
            if lower <= int(native_id) <= upper:
                return f"hk-origin:{lower}-{upper}", "DOCUMENTED_ORIGIN_RANGE"
    if source_id == "UD-CHINESE-CFL":
        essay = re.fullmatch(r"(CFL_[A-Z]+_[0-9]+)-[0-9]+[a-z]*(?:_ori|_crr)?", native_id)
        if essay:
            return essay.group(1), "SOURCE_ID_ESSAY_GROUP"
    return file["path"], "FILE_ONLY"


def beginner_construction(row, comments, lines, tokens, adapter):
    if not comments.get("structure"):
        return None
    targets = {fields[0] for line in lines if not line.startswith("#")
               if (fields := line.split("\t")) and adapter.attributes(fields[9]).get("Grammar_Target") == "Yes"}
    label = comments["structure"]
    native_id = comments["sent_id"] + ":structure" if comments.get("sent_id") else row["sentence_id"]
    origin = annotation_origin(row, native_id, label)
    origin["annotation_scheme"] = "Chinese-Beginner-Grammar-Wiki"
    return [{"label": label, "description": comments.get("structure_verbose"), "level": comments.get("level"),
             "chapter_source_url": comments.get("url"), "origin": origin,
             "targets": [{"token_id": token["token_id"], "span": token["span"]}
                         for token in tokens if token["token_id"] in targets]}]


def ud_records(path, source, file, split, adapter):
    """Yield normalized or quarantined source observations; preserve document boundaries."""
    seen = set()
    native_document = None
    for first, lines in adapter.blocks(path):
        comments = dict(line.removeprefix("# ").split(" = ", 1) for line in reversed(lines)
                        if line.startswith("# ") and " = " in line)
        if any(line == "# newdoc" for line in lines):
            native_document = None
        native_document = comments.get("newdoc id", native_document)
        origin_id = comments.get("sent_id")
        locator = {"first_line": first, "last_line": first + len(lines) - 1}
        text = comments.get("text")
        diagnostics = []
        if not origin_id or origin_id in seen:
            diagnostics.append({"code": "MISSING_SENT_ID" if not origin_id else "DUPLICATE_SENT_ID"})
            record_id = f"line:{first}"
        else:
            record_id = origin_id
            seen.add(origin_id)
        native = {"comments": comments, "lines": lines, "native_sentence_id": origin_id,
                  "offset_convention": "CoNLL-U word IDs and range/decimal syntax; no character offsets"}
        try:
            if text is None:
                raise ValueError("MISSING_SOURCE_TEXT")
            tokens, dependencies = adapter.annotations(lines, text, record_id, diagnostics)
        except ValueError as failure:
            yield None, {"source_id": source["source_id"], "source_release": source["version"],
                         "source_file_sha256": file["sha256"], "split": split, "locator": locator,
                         "native": native, "error": str(failure)}
            continue
        document_id, document_kind = document_scope(source, file, comments, native_document)
        row = sentence_base(source, file, record_id, document_id, document_kind, text, split,
                            source["language_profiles"][0], locator, native["offset_convention"], "UD-v2")
        for token in tokens:
            token["origin"] = annotation_origin(row, token["token_id"], token["upos"])
        for dep in dependencies:
            dep["origin"] = annotation_origin(row, dep["dependent_id"], dep["source_relation"], "HEAD_TO_DEPENDENT")
            dep["origin"]["annotation_scheme"] = dep["relation_scheme"]
        row["views"].update(tokens=tokens, dependencies=dependencies, source_native=native,
                            alignment_diagnostics=diagnostics,
                            document_metadata={"language_profile": source["language_profiles"][0], "genres": source["genres"],
                                               "group_basis": document_kind, "group_key": document_id,
                                               "source_native_section": comments.get("newpar id"),
                                               "source_parallel_id": comments.get("parallel_id")})
        if source["source_id"] == "UD-CHINESE-BEGINNER":
            row["views"]["constructions"] = beginner_construction(row, comments, lines, tokens, adapter)
        if diagnostics:
            row["notes"] = sorted({error["code"] for error in diagnostics})
        yield tag_views(row), None


def frame_observation(record, source):
    """Project an existing CFN documentation observation using its certified native offsets."""
    if record["record_kind"] != "frame_sentence":
        return None
    document = record["document"]
    refs = record["provenance"]["source_records"]
    if len(refs) != 1 or refs[0]["source_id"] != source["source_id"]:
        raise ValueError("CFN documentation observation has unexpected provenance")
    ref = refs[0]
    text = document["text"]
    if text_hash(text) != document["text_sha256"]:
        raise ValueError("CFN normalized replay text digest mismatch")
    file = {"path": ref["path"], "sha256": ref["source_file_sha256"]}
    row = sentence_base(source, file, ref["record_id"], document["document_id"], "DOCUMENTATION_EXAMPLE",
                        text, "NOT_ASSIGNED", "zh-Hans", ref["locator"],
                        "zero-based inclusive Unicode code points", "CFN-1.0-FE")
    row["views"].update(tokens=record["tokens"], frames=record["frames"], mentions=record["mentions"],
                        source_native=record["source_native"], alignment_diagnostics=record["diagnostics"])
    for token in row["views"]["tokens"]:
        token["origin"] = annotation_origin(row, token["token_id"], token["xpos"])
    for frame in row["views"]["frames"]:
        frame["origin"] = annotation_origin(row, frame["source_frame_id"], frame["frame_name"])
        for element in frame["elements"]:
            element["origin"] = annotation_origin(row, element["source_role_id"], element["role_name"],
                                                   "FRAME_TO_ELEMENT")
    for mention in row["views"]["mentions"]:
        mention["origin"] = annotation_origin(row, mention["mention_id"], mention.get("source_pos"))
    row["notes"] = ["PUBLISHED_DOCUMENTATION_EXAMPLE_EXCLUDED_FROM_EVALUATION"]
    return tag_views(row)


def split_collisions(sentences):
    """Find same text, punctuation/compatibility variants and source-native document leakage."""
    document_groups = defaultdict(list)
    parallel_groups = defaultdict(list)
    text_groups = defaultdict(list)
    exact_groups = defaultdict(list)
    for row in sentences:
        if row["split"] not in {"TRAIN", "DEV", "TEST", "HELDOUT"}:
            continue
        digest = row["raw_text_sha256"]
        folded = unicodedata.normalize("NFKC", row["raw_text"]).casefold()
        signature = "".join(ch for ch in folded if ch.isalnum())
        if signature:
            text_groups[text_hash(signature)].append(row)
        exact_groups[digest].append(row)
        if row["source_refs"][0]["document_basis"] in SOURCE_DOCUMENT_GROUPS:
            document_groups[row["document_id"]].append(row)
        parallel = row["views"].get("document_metadata", {}).get("source_parallel_id")
        if parallel:
            parallel_groups[parallel].append(row)
    summary = {}
    excluded = set()
    for reason, groups in (("EXACT_TEXT", exact_groups), ("FOLDED_TEXT", text_groups),
                           ("SOURCE_DOCUMENT_GROUP", document_groups), ("NATIVE_PARALLEL_KEY", parallel_groups)):
        cross = {key: matches for key, matches in groups.items() if len({row["split"] for row in matches}) > 1}
        summary[reason] = {"duplicate_groups": sum(len(matches) > 1 for matches in groups.values()),
                           "cross_split_groups": len(cross),
                           "affected_sentences": sum(len(matches) for matches in cross.values())}
        for group in cross.values():
            excluded.update(row["sentence_id"] for row in group)
            for row in group:
                row.setdefault("notes", []).append(f"CROSS_SPLIT_{reason}_EXCLUDE_IF_REPARTITIONING")
    return summary | {"excluded_from_mixed_split_evaluation": len(excluded)}


def validate_sentence(row):
    """Check private source references, grounding and structural identity beyond JSON schema."""
    text, views = row["raw_text"], row["views"]
    if text_hash(text) != row["raw_text_sha256"]:
        raise ValueError("raw source text hash mismatch")
    for key in VIEWS:
        expected = "NOT_ANNOTATED" if views[key] is None else "SOURCE_NATIVE"
        if views["view_status"].get(key) != expected:
            raise ValueError(f"annotated status inconsistent for {key}")
    tokens = views["tokens"] or []
    ids = {token["token_id"] for token in tokens}
    words = {token["token_id"] for token in tokens if token.get("node_kind", "word") == "word"}
    graph = {token["token_id"] for token in tokens if token.get("node_kind", "word") != "multiword_token"}
    if len(ids) != len(tokens):
        raise ValueError("duplicate token identity")
    for token in tokens:
        validate_span(text, token.get("span"), token["form"])
    for dep in views["dependencies"] or []:
        allowed = words if dep["relation_scheme"] == "UD-v2" else graph
        if dep["dependent_id"] not in allowed or (dep["head_id"] is not None and dep["head_id"] not in allowed):
            raise ValueError("dependency endpoint has no compatible token")
    by_id = {token["token_id"]: token for token in tokens}
    for construction in views["constructions"] or []:
        for target in construction["targets"]:
            if target["token_id"] not in by_id or target["span"] != by_id[target["token_id"]]["span"]:
                raise ValueError("construction target binding mismatch")
    for mention in views["mentions"] or []:
        validate_span(text, mention.get("span"), mention["surface"])
    for frame in views["frames"] or []:
        mentions = {mention["mention_id"]: mention for mention in views["mentions"] or []}
        if frame["target_mention_id"] not in mentions:
            raise ValueError("frame target mention unbound")
        for element in frame["elements"]:
            if element["mention_id"] not in mentions or element["span"] != mentions[element["mention_id"]]["span"]:
                raise ValueError("frame element mention unbound")


def validate_span(text, span, form):
    if span is None:
        return
    first, last = span["start"], span["end"]
    if span["offset_unit"] != "unicode_codepoint" or span["end_exclusive"] is not True:
        raise ValueError("span violates canonical offset convention")
    if type(first) is not int or type(last) is not int or not 0 <= first < last <= len(text):
        raise ValueError("span out of bounds")
    if text[first:last] != form:
        raise ValueError("span surface differs from raw source text")


def json_line(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
