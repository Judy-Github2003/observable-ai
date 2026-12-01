"""Offline lexical resource importers and source-graph checks. Codex, 2026-12-01."""

from collections import Counter, deque
from pathlib import PurePosixPath
import hashlib
import io
import pickle
import pickletools
import re
import tarfile
import xml.etree.ElementTree as xml
import zipfile

from nlpir import record


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _xml_node(element):
    return {"tag": element.tag, "attributes": dict(element.attrib),
            "text": element.text, "tail": element.tail,
            "children": [_xml_node(child) for child in element]}


def _named(element, name):
    return [child for child in element if _tag(child) == name]


def _fields(element, name):
    return [dict(child.attrib) for child in _named(element, name)]


def _texts(element, name):
    return [{"text": "".join(child.itertext()), "attributes": dict(child.attrib)}
            for child in _named(element, name)]


def _read_members(archive, name):
    matches = [member for member in archive if member.isfile() and member.name == name]
    if len(matches) != 1:
        raise ValueError(f"archive member {name!r} occurs {len(matches)} times")
    return archive.extractfile(matches[0])


def _lmf_entries(path, file):
    with tarfile.open(path) as archive, _read_members(archive, file["lmf_member"]) as stream:
        stack = []
        index = 0
        for event, element in xml.iterparse(stream, events=("start", "end")):
            if event == "start":
                if len(stack) == 1 and _tag(element) in ("Lexicon", "LexiconExtension"):
                    index = 0
                    yield element.attrib, -1, None
                stack.append(element)
                continue
            if len(stack) == 3:
                lexicon = stack[-2].attrib
                index += 1
                yield lexicon, index, element
                stack[-2].remove(element)
            elif len(stack) == 2 and _tag(element) not in ("Lexicon", "LexiconExtension"):
                yield {}, index, element
            stack.pop()


def wn_lmf(path, source, file):
    """Keep each top-level WN-LMF DOM subtree plus source-indexed sense projections."""
    for lexicon, ordinal, node in _lmf_entries(path, file):
        locator = {"archive_member": file["lmf_member"], "lexicon_id": lexicon.get("id"),
                   "record_ordinal": ordinal}
        if node is None:
            if lexicon.get("version") != source["version"]:
                raise ValueError("WN-LMF lexicon version differs from source pin")
            yield record(source, file, lexicon["id"], "lexicon_metadata",
                         dict(lexicon), locator=locator)
            continue
        tag = _tag(node)
        node_id = node.get("id") or f"{lexicon.get('id', 'root')}:{tag}:{ordinal}"
        native = _xml_node(node)
        if tag == "LexicalEntry":
            lemma = next(iter(_named(node, "Lemma")), None)
            form = lemma.get("writtenForm") if lemma is not None else None
            pos = lemma.get("partOfSpeech") if lemma is not None else None
            senses = _named(node, "Sense")
            yield record(
                source, file, node_id, "lexical_entry", native, locator=locator,
                knowledge={"lemma": form, "pos": pos, "forms": _fields(node, "Form"),
                           "senses": [sense.attrib["id"] for sense in senses]},
            )
            for sense in senses:
                sense_id = sense.attrib["id"]
                yield record(
                    source, file, sense_id, "lexical_sense", _xml_node(sense),
                    locator={**locator, "lexical_entry_id": node_id},
                    knowledge={"sense_id": sense_id, "lexical_entry_id": node_id,
                               "lemma": form, "pos": pos, "synset_id": sense.get("synset"),
                               "relations": _fields(sense, "SenseRelation")},
                )
        elif tag == "Synset":
            yield record(
                source, file, node_id, "synset", native, locator=locator,
                knowledge={"synset_id": node_id, "pos": node.get("partOfSpeech"),
                           "ili": node.get("ili"), "members": node.get("members", "").split(),
                           "definitions": _texts(node, "Definition"), "examples": _texts(node, "Example"),
                           "relations": _fields(node, "SynsetRelation")},
            )
        else:
            yield record(source, file, node_id, "lexicon_metadata", native,
                         locator=locator, knowledge={"source_element": tag, **dict(node.attrib)})


_WN_POS = {"noun": "n", "verb": "v", "adj": "a", "adv": "r"}
_SENSE_POS = {"1": "n", "2": "v", "3": "a", "4": "r", "5": "s"}


def _synset_id(offset, pos):
    return f"{offset}-{('a' if pos == 's' else pos)}"


def _wndb_data(line):
    core, separator, gloss = line.partition("|")
    if not separator:
        raise ValueError("WNDB synset data requires a gloss delimiter")
    fields = iter(core.split())
    offset, lex_file, pos, word_count = [next(fields) for _ in range(4)]
    words = [
        {"lemma": next(fields), "lex_id_hex": next(fields)}
        for _ in range(int(word_count, 16))
    ]
    pointers = []
    for _ in range(int(next(fields))):
        symbol, target_offset, target_pos, source_target = [next(fields) for _ in range(4)]
        pointers.append({"symbol": symbol, "offset": target_offset, "target_pos": target_pos,
                         "target": _synset_id(target_offset, target_pos),
                         "source_target_hex": source_target,
                         "source_word_index": int(source_target[:2], 16),
                         "target_word_index": int(source_target[2:], 16)})
    verb_frames = []
    if pos == "v":
        for _ in range(int(next(fields))):
            prefix, frame, word_index = [next(fields) for _ in range(3)]
            if prefix != "+":
                raise ValueError("invalid WNDB verb frame prefix")
            verb_frames.append({"frame_number": frame, "word_index_hex": word_index})
    if next(fields, None) is not None:
        raise ValueError("unexpected data after WNDB synset")
    return {"synset_id": _synset_id(offset, pos), "offset": offset,
            "lexicographer_file_number": lex_file, "pos": pos, "words": words,
            "definitions": [{"text": gloss.strip(), "kind": "undivided_source_gloss"}],
            "relations": pointers, "verb_frames": verb_frames}


def _wndb_index(line):
    lemma, pos, synset_count, pointer_count, *rest = line.split()
    symbols = rest[:int(pointer_count)]
    sense_count, tagged_count, *offsets = rest[int(pointer_count):]
    if len(offsets) != int(synset_count):
        raise ValueError("WNDB offset count disagrees with its lemma index")
    return {"lemma": lemma, "pos": pos, "pointer_symbols": symbols,
            "sense_count": int(sense_count), "tagged_sense_count": int(tagged_count),
            "synsets": [_synset_id(offset, pos) for offset in offsets]}


def _wndb_sense(line):
    sense_key, offset, sense_number, tag_count = line.split()
    lemma, descriptor = sense_key.split("%", 1)
    return {"sense_id": sense_key, "lemma": lemma, "sense_descriptor": descriptor,
            "synset_id": _synset_id(offset, _SENSE_POS[descriptor[0]]),
            "pos": _SENSE_POS[descriptor[0]], "lexical_pos_code": descriptor[0],
            "sense_number": int(sense_number),
            "tag_count": int(tag_count)}


def _wndb_lines(archive, files, member):
    with archive.extractfile(files[member]) as stream:
        for line_no, raw in enumerate(stream, 1):
            yield line_no, raw.decode("ascii").rstrip("\r\n")


def princeton_wndb(path, source, file):
    """Preserve Princeton WNDB POS/offset keys, all pointer fields and sense keys."""
    with tarfile.open(path) as archive:
        files = {member.name: member for member in archive if member.isfile()}
        members = file["wndb_members"]
        if set(members) - files.keys():
            raise ValueError("unexpected Princeton archive layout")
        for member in members:
            name = PurePosixPath(member).name
            headers = []
            for line_no, line in _wndb_lines(archive, files, member):
                locator = {"archive_member": member, "line": line_no}
                if not line or line.startswith(" "):
                    headers.append({"line": line_no, "raw": line})
                    continue
                try:
                    if name.startswith("data."):
                        values, kind = _wndb_data(line), "synset"
                        key = values["synset_id"]
                    elif name == "index.sense":
                        values, kind = _wndb_sense(line), "lexical_sense"
                        key = values["sense_id"]
                    elif name.startswith("index."):
                        values, kind = _wndb_index(line), "lemma_index"
                        key = f'{values["lemma"]}%{values["pos"]}'
                    elif name.endswith(".exc"):
                        inflection, *forms = line.split()
                        values, kind = {"inflection": inflection, "forms": forms,
                                        "pos": _WN_POS.get(name.removesuffix(".exc"))}, "exception_form"
                        # Distinct rows can share the same inflected form in the release.
                        key = f"{name}:{line_no}:{inflection}"
                    else:
                        values, kind = {"fields": line.split()}, "lexicon_metadata"
                        key = f"{name}:{line_no}"
                except (ValueError, IndexError, StopIteration, KeyError) as error:
                    yield record(
                        source, file, f"{member}:{line_no}", "unparsed_wndb", {"raw": line},
                        status="ERROR", locator=locator,
                        diagnostics=[{"code": "WNDB_INVALID_ROW", "message": str(error)}],
                    )
                    continue
                yield record(source, file, key, kind, {"raw": line},
                             locator=locator, knowledge=values)
            if headers:
                yield record(source, file, name, "archive_member_header", {"rows": headers},
                             locator={"archive_member": member})


_DATA_OPS = {
    "PROTO", "FRAME", "MARK", "STOP", "MEMOIZE", "BINGET", "LONG_BINGET",
    "SHORT_BINUNICODE", "BINUNICODE", "BININT1", "BININT2", "BINFLOAT",
    "EMPTY_DICT", "SETITEM", "SETITEMS",
}
_KDML_TOKEN = re.compile(r'"[^"]*"|[{}:,;=]|[^{}:,;=\s][^{}:,;=]*')


class _DataOnlyLoader(pickle.Unpickler):
    def find_class(self, module, name):
        raise pickle.UnpicklingError("no class lookup in HowNet dictionary data")

    def persistent_load(self, pid):
        raise pickle.UnpicklingError("no persistent object IDs in HowNet dictionary data")


def _data_member(archive, member, expected_digest):
    info = archive.getinfo(member)
    if info.file_size > 100_000_000:
        raise ValueError(f"HowNet dictionary member exceeds size limit: {member}")
    data = archive.read(info)
    if hashlib.sha256(data).hexdigest() != expected_digest:
        raise ValueError(f"HowNet member hash mismatch: {member}")
    stream = io.BytesIO(data)
    for operation, _, _ in pickletools.genops(stream):
        if operation.name not in _DATA_OPS:
            raise ValueError(f"disallowed HowNet data opcode: {operation.name}")
    if stream.read(1):
        raise ValueError(f"trailing data after pickle STOP: {member}")
    stream.seek(0)
    value = _DataOnlyLoader(stream).load()
    if not isinstance(value, dict):
        raise ValueError(f"HowNet member must contain a dict: {member}")
    return value


def _next(tokens):
    return tokens[0] if tokens else None


def _kdml_node(tokens, role=None, depth=0):
    if depth >= 96:
        raise ValueError("KDML nesting exceeds limit")
    lead = tokens.popleft()
    if lead.startswith('"') and lead.endswith('"'):
        return {"role": role, "name": lead[1:-1], "notation": "quoted",
                "children": []}
    if lead != "{":
        if lead in ("$", "?", "~"):
            return {"role": role, "name": lead, "notation": "placeholder", "children": []}
        raise ValueError("unexpected KDML node")
    name = tokens.popleft()
    if name in ("{", "}", ":", ",", ";", "="):
        raise ValueError("empty or malformed KDML node")
    children = []
    if _next(tokens) == ":":
        tokens.popleft()
        edge_role = None
        while tokens and _next(tokens) != "}":
            if _next(tokens) == ",":
                tokens.popleft()
                edge_role = None
            elif len(tokens) > 1 and tokens[1] == "=":
                edge_role = tokens.popleft()
                tokens.popleft()
            else:
                children.append(_kdml_node(tokens, edge_role, depth + 1))
    if tokens.popleft() != "}":
        raise ValueError("unterminated KDML group")
    return {"role": role, "name": name, "notation": "braced", "children": children}


def parse_kdml(definition):
    """Read KDML branches without collapsing source relationships or placeholders."""
    expression = definition.partition("RMK=")[0].strip()
    tokens = deque(match.group().strip() for match in _KDML_TOKEN.finditer(expression))
    alternatives = [[]]
    while tokens:
        if _next(tokens) == ";":
            tokens.popleft()
            alternatives.append([])
        else:
            alternatives[-1].append(_kdml_node(tokens))
    return alternatives


def hownet_core(path, source, file):
    """Import official API dictionary, taxonomic links and data-derived KDML trees."""
    with zipfile.ZipFile(path) as archive:
        inventory = source.get('archive_members') or source['metadata']['archive_members']
        member_pins = {row["path"]: row["sha256"] for row in inventory}
        sememes = _data_member(archive, "sememe_all", member_pins["sememe_all"])
        for label, count in sememes.items():
            en, _, zh = label.partition("|")
            yield record(
                source, file, label, "sememe", {"name": label, "count": count},
                locator={"archive_member": "sememe_all", "member_key": label},
                knowledge={"sememe_id": label, "forms": {"en": en, "zh": zh},
                           "source_count": count},
            )
        member = "sememe_triples_taxonomy.txt"
        with archive.open(member) as stream:
            for ordinal, raw in enumerate(stream, 1):
                line = raw.decode("utf-8").rstrip("\r\n")
                subj, role, target = line.split()
                endpoints = [subj, target]
                unknown = [value for value in endpoints if value not in sememes]
                yield record(
                    source, file, f"{ordinal}:{subj}:{role}:{target}", "sememe_relation",
                    {"raw": line}, locator={"archive_member": member, "line": ordinal},
                    knowledge={"source": subj, "source_relation": role, "target": target},
                    diagnostics=[{"code": "HOWNET_SEMEME_REFERENCE_UNRESOLVED",
                                  "ids": unknown}] if unknown else [],
                )
        member = "HowNet_dict_complete"
        dictionary = _data_member(archive, member, member_pins[member])
        for sense_id, row in dictionary.items():
            if row["No"] != sense_id:
                raise ValueError(f"HowNet sense ID differs from dictionary key: {sense_id}")
            diagnostics = []
            try:
                tree = parse_kdml(row["Def"])
            except (ValueError, IndexError):
                tree = None
                diagnostics.append({"code": "HOWNET_UNSUPPORTED_KDML"})
            yield record(
                source, file, sense_id, "sememe_sense", row,
                locator={"archive_member": member, "member_key": sense_id},
                knowledge={"sense_id": sense_id, "forms": {"zh": row["ch_word"], "en": row["en_word"]},
                           "pos": {"zh": row["ch_grammar"], "en": row["en_grammar"]},
                           "definition": row["Def"], "definition_tree": tree,
                           "definition_tree_kind": "kdml_source_syntax"},
                status="ERROR" if tree is None else "UNKNOWN", diagnostics=diagnostics,
            )


def _lmf_graph(path, file):
    synsets, senses, members, relations, dependencies = {}, {}, [], [], []
    counts = Counter()
    for lexicon, _, node in _lmf_entries(path, file):
        if node is None:
            continue
        tag = _tag(node)
        counts[tag] += 1
        if tag == "Synset":
            synset = node.attrib["id"]
            if synset in synsets:
                counts["duplicate_synset_id"] += 1
            synsets[synset] = node.get("ili")
            members.extend((sense, synset) for sense in node.get("members", "").split())
            relations.extend(("Synset", relation.attrib["target"])
                             for relation in _named(node, "SynsetRelation"))
            counts["native_definitions"] += len(_named(node, "Definition"))
            counts["native_examples"] += len(_named(node, "Example"))
            counts["synsets_with_members"] += bool(node.get("members"))
            counts["native_zh_definitions"] += sum(
                definition.get("language", lexicon["language"]) in ("cmn-Hans", "zh")
                for definition in _named(node, "Definition"))
        elif tag == "LexicalEntry":
            lemma = _named(node, "Lemma")
            counts["entries_with_pronunciation"] += bool(lemma and _named(lemma[0], "Pronunciation"))
            for sense in _named(node, "Sense"):
                counts["Sense"] += 1
                sense_id = sense.attrib["id"]
                if sense_id in senses:
                    counts["duplicate_sense_id"] += 1
                senses[sense_id] = sense.attrib["synset"]
                relations.extend(("Sense", relation.attrib["target"])
                                 for relation in _named(sense, "SenseRelation"))
        elif tag == "Requires":
            dependencies.append({"id": node.attrib["ref"], "version": node.attrib["version"]})
    counts.update({"synset_member_links": len(members), "relation_links": len(relations)})
    failures = Counter()
    failures["sense_synset"] = sum(target not in synsets for target in senses.values())
    failures["member_sense"] = sum(senses.get(sense) != owner for sense, owner in members)
    for tag, target in relations:
        registry = synsets if tag == "Synset" else senses
        if target not in registry:
            failures[f"{tag}_relation"] += 1
    return synsets, {"counts": dict(counts), "unresolved": dict(failures),
                     "requires": dependencies}


def audit_cow_dependency(cow_path, cow_file, omw_path, omw_file):
    """Reconcile both native graphs and the declared OMW layer using native ILI."""
    cow, cow_audit = _lmf_graph(cow_path, cow_file)
    omw, omw_audit = _lmf_graph(omw_path, omw_file)
    omw_ili = Counter(ili for ili in omw.values() if ili and ili != "in")
    matches = Counter()
    for native in cow.values():
        choices = omw_ili[native]
        matches["unresolved" if choices == 0 else "ambiguous" if choices > 1 else "unique"] += 1
    return {
        "cow": cow_audit, "omw_en": omw_audit, "shared_ili": dict(matches),
        "matching_rule": "Exact source ILI values only, no inferred synonym identity",
    }


def audit_princeton(path, source, file):
    """Count source records and verify lexical graph endpoints within one release."""
    counts = Counter()
    registries = {"synset": set(), "lexical_sense": set(), "lemma_index": set()}
    targets = []
    error_samples = []
    for item in princeton_wndb(path, source, file):
        kind = item["record_kind"]
        knowledge = item["knowledge"]
        counts[kind] += 1
        if kind in registries:
            identifier = item["provenance"]["source_records"][0]["record_id"]
            if identifier in registries[kind]:
                counts[f"duplicate_{kind}"] += 1
            registries[kind].add(identifier)
        if kind == "synset":
            targets.extend((kind, link["target"]) for link in knowledge["relations"])
        elif kind == "lexical_sense":
            targets.append((kind, knowledge["synset_id"]))
        elif kind == "lemma_index":
            targets.extend((kind, site) for site in knowledge["synsets"])
        elif kind == "unparsed_wndb" and len(error_samples) < 10:
            error_samples.append(item["provenance"]["source_records"][0]["locator"])
    failures = Counter()
    for kind, target in targets:
        if target not in registries["synset"]:
            failures[kind] += 1
    return {"counts": dict(counts), "references": len(targets),
            "unresolved": dict(failures), "unparsed_samples": error_samples}


def _audit_main():
    import argparse
    import json
    from pathlib import Path

    from nlpir import json_bytes, validate_semantics

    cli = argparse.ArgumentParser(description="Reconcile the five official lexical source graphs")
    cli.add_argument("--raw", type=Path, required=True)
    args = cli.parse_args()
    manifest = Path(__file__).resolve().parents[1] / "manifests/lexical.json"
    entries = json.loads(manifest.read_bytes())

    def sources():
        for entry in entries:
            file = entry["files"][0]
            path = args.raw / file["path"]
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != file["sha256"]:
                    raise ValueError(f"archive differs from pin: {file['path']}")
            yield entry["source_id"], (path, entry, file)

    inputs = dict(sources())
    cow, _, cow_file = inputs["COW-1.1"]
    omw, _, omw_file = inputs["OMW-EN-2.0"]
    receipt = {"wn_lmf": audit_cow_dependency(cow, cow_file, omw, omw_file)}
    for name in ("PWN-3.0", "PWN-3.1"):
        receipt[name] = audit_princeton(*inputs[name])
    counts, diagnostics = Counter(), Counter()
    forms = {"zh": set(), "en": set()}
    unparsed = []
    for row in hownet_core(*inputs["HOWNET-OPEN"]):
        validate_semantics(row)
        json_bytes(row)
        counts[row["record_kind"]] += 1
        diagnostics.update(item["code"] for item in row["diagnostics"])
        if row["record_kind"] == "sememe_sense":
            for language in forms:
                form = row["knowledge"]["forms"][language]
                if form:
                    forms[language].add(form)
            if row["status"] == "ERROR":
                unparsed.append(row["knowledge"]["sense_id"])
    receipt["HOWNET-OPEN"] = {
        "counts": dict(counts), "distinct_nonempty_forms": {
            lang: len(values) for lang, values in forms.items()
        },
        "diagnostics": dict(diagnostics), "unsupported_sample_ids": unparsed[:12]
    }
    print(json.dumps(receipt, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    _audit_main()
