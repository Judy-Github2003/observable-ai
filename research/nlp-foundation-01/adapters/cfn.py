"""Read CFN 1.0 sentence annotations and frame definitions. Codex, 2026-12-01."""

import json
import re

from nlpir import convert_span, identity, record


def rows(path):
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, list):
        raise ValueError("CFN 1.0 file must be a JSON array")
    return value


def offsets(text, item, diagnostics, field):
    try:
        return convert_span(text, item["start"], item["end"],
                            unit="unicode_codepoint", inclusive_end=True)
    except (ValueError, KeyError, TypeError):
        diagnostics.append({"code": "UNALIGNED_CFN_OFFSET", "field": field})
        return None


def surface(text, limits):
    return text[limits["start"]:limits["end"]]


def named_id(source, frame_name):
    # CFN names its frames in annotations. Qualify that reference with the
    # source and release so a translation does not become an identity assertion.
    return identity(source["source_id"], source["version"], "frame", frame_name)


def original_id(item, field, index, file, seen, diagnostics):
    value = item.get(field) if isinstance(item, dict) else None
    if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value) not in seen:
        seen.add(str(value))
        return str(value)
    diagnostics.append({"code": "MISSING_OR_DUPLICATE_CFN_ID", "field": field})
    return f"{file['path']}:array:{index}"


def sentences(items, source, file, context):
    seen = set()
    for index, item in enumerate(items):
        locator = {**context, "array_index": index}
        diagnostics = []
        native_id = original_id(item, "sentence_id", index, file, seen, diagnostics)
        text = item.get("text") if isinstance(item, dict) else None
        native = {
            "record": item,
            "offset_convention": {"unit": "unicode_codepoint", "base": 0, "inclusive_end": True},
        }
        if not isinstance(text, str):
            diagnostics.append({"code": "MISSING_CFN_TEXT"})
            yield record(source, file, native_id, "frame_sentence", native, status="ERROR",
                         locator=locator, diagnostics=diagnostics)
            continue
        frame_name = item.get("frame")
        mentions, frames, tokens = [], [], []
        target = item.get("target")
        target_span = offsets(text, target, diagnostics, "target") if target is not None else None
        if target_span:
            mentions.append({
                "mention_id": "target", "span": target_span, "surface": surface(text, target_span),
                "lemma": None, "mention_type": "predicate", "source_record_ids": [native_id],
                "sense_candidates": [], "selected_sense_id": None, "selection_status": "UNKNOWN",
                "source_pos": target.get("pos"),
            })
        else:
            diagnostics.append({"code": "NO_ALIGNED_CFN_TARGET"})
        source_words = item.get("word", [])
        if not isinstance(source_words, list):
            diagnostics.append({"code": "MALFORMED_CFN_TOKENS"})
            source_words = []
        for word_index, word in enumerate(source_words):
            field = f"word[{word_index}]"
            limits = offsets(text, word, diagnostics, field)
            if limits is not None:
                tokens.append({
                    "token_id": field, "form": surface(text, limits), "lemma": None,
                    "upos": None, "xpos": word.get("pos"), "feats": {}, "span": limits,
                    "source_record_ids": [native_id],
                })
        elements = []
        source_elements = item.get("cfn_spans", [])
        if not isinstance(source_elements, list):
            diagnostics.append({"code": "MALFORMED_CFN_ELEMENTS"})
            source_elements = []
        for element_index, argument in enumerate(source_elements):
            field = f"cfn_spans[{element_index}]"
            limits = offsets(text, argument, diagnostics, field)
            if not isinstance(argument, dict):
                continue
            role = argument.get("fe_abbr")
            label = argument.get("fe_name")
            if not isinstance(role, str) or not role:
                diagnostics.append({"code": "NO_CFN_ELEMENT_LABEL", "field": field})
                continue
            mention_id = None
            if limits is not None:
                mention_id = field
                mentions.append({
                    "mention_id": mention_id, "span": limits, "surface": surface(text, limits),
                    "mention_type": "other", "source_record_ids": [native_id], "sense_candidates": [],
                    "selected_sense_id": None, "selection_status": "UNKNOWN",
                })
            elements.append({
                "source_role_id": role, "role_name": label if isinstance(label, str) else None,
                "span": limits, "mention_id": mention_id, "role_scheme": "CFN-1.0-FE",
                "alignment": "EXACT" if limits is not None else "UNALIGNED",
            })
        if isinstance(frame_name, str) and frame_name and target_span is not None:
            frame_id = named_id(source, frame_name)
            for element in elements:
                element["qualified_role_id"] = identity(frame_id, element["source_role_id"])
            frames.append({
                "frame_instance_id": "frame", "frame_source_id": source["source_id"],
                "frame_name": frame_name, "source_frame_id": frame_id, "target_mention_id": "target",
                "elements": elements,
            })
        else:
            diagnostics.append({"code": "NO_LINKABLE_CFN_FRAME"})
        yield record(
            source, file, native_id, "frame_sentence", native, text=text,
            locator=locator, diagnostics=diagnostics, frames=frames,
            tokens=tokens, mentions=mentions,
        )


def frame_schemas(items, source, file, context):
    seen = set()
    for index, item in enumerate(items):
        diagnostics = []
        name = original_id(item, "frame_name", index, file, seen, diagnostics)
        frame_id = named_id(source, name)
        elements = []
        provided = item.get("fes") if isinstance(item, dict) else None
        if not isinstance(provided, list):
            diagnostics.append({"code": "MALFORMED_CFN_FES"})
            provided = []
        seen_roles = set()
        for index_in_frame, element in enumerate(provided):
            abbreviation = element.get("fe_abbr") if isinstance(element, dict) else None
            if not isinstance(abbreviation, str) or not abbreviation or abbreviation in seen_roles:
                diagnostics.append({"code": "MISSING_OR_DUPLICATE_CFN_FE", "index": index_in_frame})
                continue
            seen_roles.add(abbreviation)
            elements.append({
                "source_role_id": abbreviation, "qualified_role_id": identity(frame_id, abbreviation),
                "name": element.get("fe_name"), "english_name": element.get("fe_ename"),
                "definition": element.get("fe_def"), "role_scheme": "CFN-1.0-FE",
            })
        knowledge = {}
        if not diagnostics or isinstance(item, dict) and item.get("frame_name") == name:
            knowledge = {"frame": {
                "source_frame_id": frame_id, "name": name, "english_name": item.get("frame_ename"),
                "definition": item.get("frame_def"),
            }, "elements": elements}
        yield record(
            source, file, name, "frame_schema", item,
            locator={**context, "array_index": index},
            diagnostics=diagnostics, knowledge=knowledge,
            status="UNKNOWN" if knowledge else "ERROR",
        )


def load_sentences(path, source, file):
    yield from sentences(rows(path), source, file, {})


def load_frames(path, source, file):
    yield from frame_schemas(rows(path), source, file, {})


def load_documentation(path, source, file):
    """Only the two public JSON examples, with positions in the pinned README."""
    text = path.read_text(encoding="utf-8")
    seen = set()
    for block in re.finditer(r"```json\r?\n(.*?)```", text, flags=re.DOTALL):
        try:
            value = json.loads(block.group(1))
        except json.JSONDecodeError:
            continue
        if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
            continue
        context = {"example": True, "first_json_line": text.count("\n", 0, block.start(1)) + 1}
        if {"sentence_id", "target", "cfn_spans"} <= value[0].keys() and "sentence" not in seen:
            seen.add("sentence")
            yield from sentences(value, source, file, context)
        if {"frame_name", "frame_def", "fes"} <= value[0].keys() and "schema" not in seen:
            seen.add("schema")
            yield from frame_schemas(value, source, file, context)
    if seen != {"sentence", "schema"}:
        raise ValueError("pinned CFN documentation examples missing")
