"""Offline predicate and event resources. Codex, 2026-12-01."""

import re
from xml.etree import ElementTree

from nlpir import record, span


def _xml(path):
    parser = ElementTree.XMLParser(target=ElementTree.TreeBuilder(
        insert_comments=True, insert_pis=True
    ))
    return ElementTree.parse(path, parser=parser).getroot()


def _node(element, *, omit=()):
    tag = element.tag
    if tag is ElementTree.Comment:
        tag = "#comment"
    if tag is ElementTree.ProcessingInstruction:
        tag = "#processing_instruction"
    data = {"tag": tag}
    if element.attrib:
        data["attributes"] = dict(element.attrib)
    if element.text is not None:
        data["text"] = element.text
    if element.tail is not None:
        data["tail"] = element.tail
    children = [_node(child) for child in element if child.tag not in omit]
    if children:
        data["children"] = children
    return data


def _link(element):
    return {**element.attrib, "label": element.text}


def _argument(argument_id, predicate_id, scheme, label, location, **detail):
    return {"argument_id": argument_id, "predicate_id": predicate_id,
            "role": {"scheme": scheme, "source_role_id": label, "label": label},
            "span": location, "mention_id": None, "mapping_candidates": [],
            "status": "OBSERVED", **detail}


def _predicate_layers(source, record_id, roleset, scheme, location, surface, lemma, arguments,
                      **detail):
    candidates = [{"source_id": source["source_id"], "sense_id": roleset, "score": None}]
    mentions = [{"mention_id": "target", "span": location, "surface": surface,
                 "lemma": lemma, "mention_type": "predicate", "sense_candidates": candidates,
                 "selected_sense_id": roleset, "selection_status": "SELECTED",
                 "source_record_ids": [record_id], **detail}]
    predicates = [{"predicate_id": "predicate", "mention_id": "target",
                   "predicate_sense_candidates": candidates,
                   "selected_predicate_sense_id": roleset, "source_schemes": [scheme],
                   "argument_ids": [item["argument_id"] for item in arguments]}]
    return {"mentions": mentions, "predicates": predicates, "arguments": arguments}


def _example(source, file, path_key, lemma, roleset, example, index):
    record_id = f"{path_key}:{roleset}:example:{index}"
    text_node = example.find("text")
    text = None if text_node is None else text_node.text
    annotated = example.find("propbank")
    relation = None if annotated is None else annotated.find("rel")
    notes = []
    layers = {}
    if relation is None:
        notes.append("No PropBank relation target in source example")
    elif text is None:
        notes.append("Source example has no text")
    else:
        tokens = tuple(re.finditer(r"\S+", text))

        def align(first, last, target, label):
            if not 0 <= first <= last < len(tokens):
                notes.append(f"{label}: source token index out of range")
                return None
            start, end = tokens[first].start(), tokens[last].end()
            if target is None or text[start:end] != target:
                notes.append(f"{label}: source labels and token slice differ")
                return None
            return span(start, end)

        relations = relation.get("relloc", "").split()
        location = None
        if relations and all(part.isdecimal() for part in relations):
            indices = [int(part) for part in relations]
            if indices == list(range(indices[0], indices[-1] + 1)):
                location = align(indices[0], indices[-1], relation.text, "rel")
            else:
                notes.append("rel: non-contiguous source predicate tokens")
        else:
            notes.append("rel: invalid or missing source predicate token pointer")
        arguments = []
        scheme = "PropBank:frames:3.4"
        for i, argument in enumerate(annotated.findall("arg"), 1):
            start, end, label = argument.get("start"), argument.get("end"), argument.attrib["type"]
            arg_span = None
            if start is not None and end is not None and start.isdecimal() and end.isdecimal():
                arg_span = align(int(start), int(end), argument.text, f"arg {i}")
            else:
                notes.append(f"arg {i}: invalid or missing source argument token pointer")
            arguments.append(_argument(f"arg-{i}", "predicate", scheme, label, arg_span,
                                       source_start=start, source_end=end))
        layers = _predicate_layers(source, record_id, roleset, scheme, location, relation.text,
                                   lemma, arguments, source_token_indices=relations)
    return record(source, file, record_id, "predicate_example", _node(example), text=text,
                  locator={"roleset_id": roleset, "example_ordinal": index},
                  knowledge={"roleset_id": roleset,
                             "source_offset_convention": "zero-based whitespace token indices, inclusive end"},
                  diagnostics=notes, **layers)


def propbank_frames(path, source, file):
    root = _xml(path)
    if root.tag != "frameset":
        raise ValueError(f"unexpected PropBank root {root.tag!r}")
    for predicate_index, predicate in enumerate(root.findall("predicate"), 1):
        lemma = predicate.attrib["lemma"]
        path_key = f"{path.name}:predicate:{predicate_index}"
        context = {"frameset": _node(root, omit=("predicate",)),
                   "predicate": _node(predicate, omit=("roleset",))}
        for roleset_index, item in enumerate(predicate.findall("roleset"), 1):
            roleset = item.attrib["id"]
            roles = []
            for role in item.findall("./roles/role"):
                number, function = role.attrib["n"], role.get("f")
                label = "ARG" + number + ("-" + function if number == "M" and function else "")
                roles.append({"number": number, "label": label,
                              "source_role_id": f"{roleset}:{label}",
                              "description": role.get("descr"), "function": function,
                              "links": [_link(link) for link in role.findall("./rolelinks/rolelink")]})
            # The source fork_out.02 contains a link without a numbered role owner.
            unbound_links = [_link(link) for link in item.findall("./roles/rolelinks/rolelink")]
            yield record(source, file, f"{path_key}:{roleset_index}:{roleset}", "predicate_roleset",
                         {"context": context, "roleset": _node(item, omit=("example",))},
                         locator={"roleset_id": roleset, "predicate_ordinal": predicate_index,
                                  "roleset_ordinal": roleset_index},
                         knowledge={"roleset_id": roleset, "lemma": lemma,
                                    "definition": item.get("name"), "roles": roles,
                                    "unbound_role_links": unbound_links,
                                    "aliases": [_link(alias) for alias in item.findall("./aliases/alias")],
                                    "lexlinks": [_link(link) for link in item.findall("./lexlinks/lexlink")],
                                    "examples": len(item.findall("example"))})
            for i, example in enumerate(item.findall("example"), 1):
                yield _example(source, file, f"{path_key}:{roleset_index}", lemma, roleset, example, i)


def verbnet_xml(path, source, file):
    def vocabulary(item, parent=None):
        class_id = item.attrib["ID"]
        children = item.findall("./SUBCLASSES/VNSUBCLASS")
        native = _node(item, omit=("SUBCLASSES",))
        group = item.find("SUBCLASSES")
        if group is not None:
            native["subclass_container"] = _node(group, omit=("VNSUBCLASS",))
        # A few 3.4 files declare an additional thematic role directly on the class.
        roles = []
        for container in item:
            if container.tag not in ("THEMROLE", "THEMROLES"):
                continue
            declared = [container] if container.tag == "THEMROLE" else container.findall("THEMROLE")
            for role in declared:
                label = role.attrib["type"]
                roles.append({"source_role_id": f"{class_id}:{label}", "label": label,
                              "placement": container.tag,
                              "selectional_restrictions": [_node(r) for r in role.findall("SELRESTRS")]})
        frames = []
        for i, frame in enumerate(item.findall("./FRAMES/FRAME"), 1):
            description = frame.find("DESCRIPTION")
            frames.append({"frame_id": f"{class_id}:frame:{i}",
                           "description": {} if description is None else dict(description.attrib),
                           "syntax": [_node(syntax) for syntax in frame.findall("SYNTAX")],
                           "event_predicates": [_node(pred) for pred in frame.findall("./SEMANTICS/PRED")],
                           "event_predicate_count": len(frame.findall("./SEMANTICS//PRED"))})
        yield record(source, file, class_id, "verb_class", native,
                     locator={"class_id": class_id},
                     knowledge={"class_id": class_id, "parent_class_id": parent,
                                "subclasses": [child.attrib["ID"] for child in children],
                                "members": [dict(member.attrib) for member in item.findall("./MEMBERS/MEMBER")],
                                "roles": roles, "syntactic_frames": frames})
        for child in children:
            yield from vocabulary(child, class_id)
    root = _xml(path)
    if root.tag != "VNCLASS":
        raise ValueError(f"unexpected VerbNet root {root.tag!r}")
    yield from vocabulary(root)


def cpb_frames(path, source, file):
    """CPB 1.0 frameset dialect validated against the public LDC XML preview."""
    root = _xml(path)
    if root.tag != "verb" or root.find("id") is None:
        raise ValueError("expected CPB 1.0 verb XML frame")
    lemma = root.findtext("id").strip()
    for index, item in enumerate(root.findall("frameset"), 1):
        frame_id = item.attrib["id"]
        roles = [{"number": role.attrib["argnum"], "label": "ARG" + role.attrib["argnum"],
                  "source_role_id": f"{lemma}:{frame_id}:ARG{role.attrib['argnum']}",
                  "description": role.get("argrole")} for role in item.findall("role")]
        yield record(source, file, f"{lemma}:{frame_id}:{index}", "predicate_roleset",
                     {"verb": _node(root, omit=("frameset",)), "frameset": _node(item)},
                     locator={"frameset_id": frame_id, "lemma": lemma, "ordinal": index},
                     knowledge={"roleset_id": frame_id, "lemma": lemma, "roles": roles,
                                "preview_only": bool(source.get("metadata", {}).get("preview_only"))})


_TREE_POINTER = re.compile(r"\d+:\d+(?:[,;*&]\d+:\d+)*")


def _standoff(path, source, file, *, chinese):
    scheme = f"CPB:{source['version']}" if chinese else "PropBank:corpus:3.1"
    header_width = 6 if chinese else 7
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for line_number, line in enumerate(stream, 1):
            columns = line.split()
            if not columns:
                continue
            record_id = f"{file['path']}:{line_number}"
            locator = {"line": line_number}
            native = {"line": line.rstrip("\r\n"), "fields": columns}
            notes = []
            layers = {}
            if len(columns) < header_width:
                notes.append("Unsupported short annotation header")
            else:
                tree_file, sentence, terminal, annotator = columns[:4]
                lemma, roleset = ((None, columns[4]) if chinese else tuple(columns[4:6]))
                if chinese and "." in roleset:
                    lemma = roleset.rsplit(".", 1)[0]
                native["annotation"] = {"tree_file": tree_file, "sentence": sentence,
                                        "terminal": terminal, "annotator": annotator,
                                        "lemma": lemma, "roleset": roleset,
                                        "inflection": columns[header_width - 1],
                                        "constituents": []}
                arguments = []
                for index, value in enumerate(columns[header_width:], 1):
                    pointer, separator, label = value.partition("-")
                    valid = bool(separator and label and _TREE_POINTER.fullmatch(pointer))
                    role = {"raw": value, "pointer": pointer, "label": label, "supported": valid}
                    native["annotation"]["constituents"].append(role)
                    if not valid:
                        notes.append(f"Unsupported constituent pointer at field {header_width + index}")
                    elif label.lower() not in ("rel", "v"):
                        arguments.append(_argument(f"arg-{index}", "predicate", scheme, label, None,
                                                   source_tree_pointer=pointer))
                if not (sentence.isdecimal() and terminal.isdecimal()):
                    notes.append("Non-integer source sentence or predicate terminal locator")
                if not notes:
                    locator.update(tree_file=tree_file, sentence=int(sentence), terminal=int(terminal))
                    layers = _predicate_layers(source, record_id, roleset, scheme, None, None,
                                               lemma, arguments, source_terminal=int(terminal))
            yield record(source, file, record_id, "tree_pointer_annotation", native, locator=locator,
                         status="ERROR" if notes else "UNKNOWN", diagnostics=notes,
                         knowledge={"offset_status": "UNALIGNED", "source_offset_convention":
                                    "source treebank file + sentence + terminal + height; zero-based",
                                    "expected_roleset_version": source["version"] if chinese else "3.1"},
                         **layers)


def propbank_pointers(path, source, file):
    yield from _standoff(path, source, file, chinese=False)


def cpb_pointers(path, source, file):
    """CPB 1.0 advertised pointer format; licensed corpus validation pending."""
    yield from _standoff(path, source, file, chinese=True)


def propbank_skeleton(path, source, file):
    """Read the unlexicalized eight static columns and the layered argument columns."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        block = []
        for i, line in enumerate(stream, 1):
            if line.strip():
                block.append((i, line.rstrip("\r\n")))
            elif block:
                yield _skeleton(source, file, block)
                block = []
        if block:
            yield _skeleton(source, file, block)


def _skeleton(source, file, block):
    rows = [(number, raw.split()) for number, raw in block if not raw.lstrip().startswith("#")]
    first = block[0][0]
    record_id = f"{file['path']}:{first}"
    native = {"lines": [raw for _, raw in block], "rows": [columns for _, columns in rows]}
    locator = {"line": first}
    notes = []
    layers = {"mentions": [], "predicates": [], "arguments": []}
    if not rows:
        kind = "annotation_metadata"
    elif any(len(row) < 8 for _, row in rows):
        kind = "annotation_skeleton"
        notes.append("Incomplete skeleton header columns")
    else:
        kind = "annotation_skeleton"
        tokens = [values for _, values in rows]
        locator.update(tree_file=tokens[0][0], sentence=tokens[0][1])
        targets = [i for i, row in enumerate(tokens) if row[7] != "-"]
        offset_consistent = (
            all(row[0:2] == tokens[0][0:2] and row[2].isdecimal() for row in tokens)
            and len({row[2] for row in tokens}) == len(tokens)
        )
        if not offset_consistent:
            notes.append("Inconsistent or duplicate source skeleton token indices")
        elif any(len(row) - 8 != len(targets) for row in tokens):
            notes.append("Differing predicate and argument-column counts")
        else:
            for col, target in enumerate(targets):
                column = [row[8 + col] for row in tokens]
                _skeleton_column(source, record_id, tokens, target, column, col, layers, notes)
    return record(source, file, record_id, kind, native, locator=locator,
                  status="ERROR" if notes else "UNKNOWN", diagnostics=notes,
                  knowledge={"offset_status": "UNALIGNED",
                             "source_offset_convention": "zero-based skeleton token index",
                             "expected_roleset_version": "3.1"}, **layers)


_BRACKET = re.compile(r"\(([^()*|]+)|\*|\)")


def _skeleton_column(source, record_id, rows, target, column, col, layers, notes):
    stack = []
    completed = []
    scheme = "PropBank:corpus:3.1"
    predicate_id = f"predicate-{col}"
    arguments = []
    for row, field in zip(rows, column, strict=True):
        markers = tuple(_BRACKET.finditer(field))
        if "".join(marker.group() for marker in markers) != field:
            notes.append(f"Unrecognized bracket markup in column {col}")
            return
        for marker in markers:
            if marker.group(1) is not None:
                stack.append((marker.group(1), int(row[2])))
            elif marker.group() == ")":
                if not stack:
                    notes.append(f"Unexpected bracket close in column {col}")
                    return
                label, start = stack.pop()
                completed.append((label, start, int(row[2])))
    if stack:
        notes.append(f"Unclosed bracket in column {col}")
        return
    for index, (label, start, end) in enumerate(completed, 1):
        if label not in ("V", "rel"):
            arguments.append(_argument(f"{predicate_id}-arg-{index}", predicate_id, scheme,
                                       label, None, source_start=start, source_end=end))
    roleset = rows[target][7]
    isolated = _predicate_layers(source, record_id, roleset, scheme, None, None, None,
                                 arguments, source_token=int(rows[target][2]),
                                 source_frame_file=rows[target][6],
                                 source_predicate_spans=[(start, end) for label, start, end in completed
                                                         if label in ("V", "rel")])
    mention = isolated["mentions"][0]
    mention["mention_id"] = f"target-{col}"
    predicate = isolated["predicates"][0]
    predicate.update(predicate_id=predicate_id, mention_id=mention["mention_id"])
    layers["mentions"].append(mention)
    layers["predicates"].append(predicate)
    layers["arguments"].extend(arguments)
