"""Read CoNLL-U syntax while retaining every native row. Codex, 2026-12-01."""

import re

from nlpir import record, span


COLUMNS = ("ID", "FORM", "LEMMA", "UPOS", "XPOS", "FEATS", "HEAD", "DEPREL", "DEPS", "MISC")
WORD_ID = re.compile(r"[1-9][0-9]*")
RANGE_ID = re.compile(r"([1-9][0-9]*)-([1-9][0-9]*)")
EMPTY_ID = re.compile(r"(?:0|[1-9][0-9]*)\.[1-9][0-9]*")


def blocks(path):
    """Blank lines delimit sentences even after malformed rows."""
    with path.open(encoding="utf-8", newline="") as stream:
        lines = []
        first = 1
        for number, line in enumerate(stream, 1):
            line = line.removesuffix("\n").removesuffix("\r")
            if line:
                if not lines:
                    first = number
                lines.append(line)
            elif lines:
                yield first, lines
                lines = []
        if lines:
            yield first, lines


def nullable(value):
    return None if value == "_" else value


def attributes(value):
    if value == "_":
        return {}
    result = {}
    for entry in value.split("|"):
        key, _, field_value = entry.partition("=")
        result[key] = field_value
    return result


def align(text, rows, diagnostics):
    if text is None:
        diagnostics.append({"code": "MISSING_SOURCE_TEXT"})
        return {}
    ranges = {}
    for row in rows:
        match = RANGE_ID.fullmatch(row["ID"])
        if match:
            first, last = map(int, match.groups())
            if (first >= last or last - first + 1 > len(rows)
                    or any(member in ranges for member in range(first, last + 1))):
                raise ValueError(f"invalid or overlapping multiword token {row['ID']}")
            ranges.update({member: row["ID"] for member in range(first, last + 1)})
    surfaces = [row for row in rows if RANGE_ID.fullmatch(row["ID"])
                or WORD_ID.fullmatch(row["ID"]) and int(row["ID"]) not in ranges]
    cursor = 0
    result = {}
    earlier = None
    for row in surfaces:
        before_space = cursor
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if earlier is not None and cursor > before_space:
            if attributes(earlier["MISC"]).get("SpaceAfter") == "No":
                diagnostics.append({"code": "SOURCE_SPACING_CONFLICT", "token_id": earlier["ID"]})
        # Sequential matching cannot jump to a later occurrence of a repeated form.
        if not text.startswith(row["FORM"], cursor):
            diagnostics.append({"code": "UNALIGNED_SURFACE_TAIL", "token_id": row["ID"],
                                "from_codepoint": cursor})
            break
        end = cursor + len(row["FORM"])
        result[row["ID"]] = span(cursor, end)
        cursor, earlier = end, row
    else:
        if text[cursor:].strip():
            diagnostics.append({"code": "UNALIGNED_TEXT_TAIL", "from_codepoint": cursor})

    # A MWT has an exact surface even when its syntactic words cannot be split
    # into exact substrings of that surface (for example an inflected contraction).
    word_rows = {int(row["ID"]): row for row in rows if WORD_ID.fullmatch(row["ID"])}
    for range_id in dict.fromkeys(ranges.values()):
        start_word, end_word = map(int, range_id.split("-"))
        if any(i not in word_rows for i in range(start_word, end_word + 1)):
            raise ValueError(f"multiword token {range_id} references an absent word")
        if range_id not in result:
            continue
        member_rows = [word_rows[i] for i in range(start_word, end_word + 1)]
        limits = result[range_id]
        cursor, end = limits["start"], limits["end"]
        if "".join(row["FORM"] for row in member_rows) != text[cursor:end]:
            diagnostics.append({"code": "UNALIGNED_MULTIWORD_COMPONENTS", "token_id": range_id})
            continue
        for row in member_rows:
            end = cursor + len(row["FORM"])
            result[row["ID"]] = span(cursor, end)
            cursor = end
    return result


def annotations(lines, text, record_id, diagnostics):
    rows = []
    ids = set()
    for line in lines:
        if line.startswith("#"):
            continue
        columns = line.split("\t")
        if len(columns) != len(COLUMNS) or any(not value for value in columns):
            raise ValueError("CoNLL-U row must have ten nonempty tab-separated columns")
        token_id = columns[0]
        if (token_id in ids or not (WORD_ID.fullmatch(token_id)
                                    or RANGE_ID.fullmatch(token_id)
                                    or EMPTY_ID.fullmatch(token_id))):
            raise ValueError(f"invalid or repeated token ID {token_id!r}")
        ids.add(token_id)
        rows.append(dict(zip(COLUMNS, columns)))
    if not rows:
        raise ValueError("sentence has no token rows")
    limits = align(text, rows, diagnostics)
    tokens = [{
        "token_id": row["ID"], "form": row["FORM"], "lemma": nullable(row["LEMMA"]),
        "upos": nullable(row["UPOS"]), "xpos": nullable(row["XPOS"]),
        "feats": attributes(row["FEATS"]), "span": limits.get(row["ID"]),
        "node_kind": ("word" if WORD_ID.fullmatch(row["ID"]) else
                      "multiword_token" if RANGE_ID.fullmatch(row["ID"]) else "empty_node"),
        "alignment": ("EXACT" if row["ID"] in limits else
                      "EMPTY_NODE" if EMPTY_ID.fullmatch(row["ID"]) else "UNALIGNED"),
        "source_record_ids": [record_id],
    } for row in rows]

    dependencies = []
    word_ids = {token["token_id"] for token in tokens if token["node_kind"] == "word"}
    graph_ids = {token["token_id"] for token in tokens if token["node_kind"] != "multiword_token"}
    for row in rows:
        token_id = row["ID"]
        groups = []
        if row["HEAD"] != "_" or row["DEPREL"] != "_":
            if token_id not in word_ids or row["HEAD"] == "_" or row["DEPREL"] == "_":
                raise ValueError(f"incomplete basic dependency on node {token_id}")
            groups.append(("UD-v2", row["HEAD"], row["DEPREL"], word_ids))
        if row["DEPS"] != "_":
            for edge in row["DEPS"].split("|"):
                head, delimiter, relation = edge.partition(":")
                if token_id not in graph_ids or not delimiter or not relation:
                    raise ValueError(f"malformed enhanced dependency on node {token_id}")
                groups.append(("UD-v2-enhanced", head, relation, graph_ids))
        for scheme, head, relation, valid_heads in groups:
            if head != "0" and head not in valid_heads:
                raise ValueError(f"node {token_id} has missing or incompatible head {head!r}")
            dependencies.append({
                "head_id": None if head == "0" else head, "dependent_id": token_id,
                "relation": relation, "relation_scheme": scheme, "source_relation": relation,
                "source_record_id": record_id, "source_head_id": head,
            })
    return tokens, dependencies


def load(path, source, file):
    seen = set()
    for first, lines in blocks(path):
        comments = [line for line in lines if line.startswith("#")]
        original_id = next((line.removeprefix("# sent_id = ") for line in comments
                            if line.startswith("# sent_id = ")), None)
        text = next((line.removeprefix("# text = ") for line in comments
                     if line.startswith("# text = ")), None)
        diagnostics = []
        record_id = original_id
        if not original_id or original_id in seen:
            diagnostics.append({"code": "DUPLICATE_SENT_ID" if original_id else "MISSING_SENT_ID"})
            record_id = f"{file['path']}:line:{first}"
        seen.add(original_id)
        status = "UNKNOWN"
        try:
            tokens, dependencies = annotations(lines, text, record_id, diagnostics)
        except ValueError as exc:
            diagnostics.append({"code": "MALFORMED_CONLLU", "reason": str(exc)})
            tokens, dependencies, status = [], [], "ERROR"
        yield record(
            source, file, record_id, "syntax_sentence",
            {"sent_id": original_id, "columns": COLUMNS, "lines": lines,
             "offset_convention": "integer/range/decimal token IDs; no native character offsets"},
            text=text, locator={"first_line": first, "last_line": first + len(lines) - 1},
            status=status, tokens=tokens, dependencies=dependencies, diagnostics=diagnostics,
            knowledge={"annotation_scheme": "Universal Dependencies v2"},
        )
