"""Version-locked Classical Chinese grammar and predication views. Codex, 2026-12-02.

UD grammatical functions, Kyoto lexical glosses and grammatical operators stay
source-scoped. This adapter grants no authority to assert facts or infer Agents
from grammatical subjects.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
import json


SOURCE = "UD-CLASSICAL-CHINESE-KYOTO"
VERSION = "r2.19"
LANGUAGE = "lzh-Classical-Chinese"
SCHEME = "UD-Kyoto/2.19"
COMMIT = "ce0a5837f4bc31e5b0fffb8da6a2fd079d18ded9"
LICENCE = "CC BY-SA 4.0"
TRANSFORM = "oa-sc02-kyoto/1"
GSD = "UD-CHINESE-GSD"
GSD_COMMIT = "666317e1b3030c18ecc19871367f6a98eb77b137"
GSD_SCHEME = "UD-Chinese-GSD/2.19"
EXPECTED_SPLIT_HASHES = {
    SOURCE: {
        "train": "1f9b1933c7dea46c720bd4f94ec61188e2c5c2551660e439ed3fd3cc74b52749",
        "dev": "8a8593b8356cee62e9451a7b2048764c2971db726c64f3f336b07f602917282d",
        "test": "e492ba5f5054ee560c33197e1681a5c18c3f21adff7dca82be3ed4af09cbf1e5",
    },
    GSD: {"train": "e49c17c615b3492073825a5c2abcd68b5087d58686db0f314553ba103d3c65e9"},
}
NATIVE_BINDINGS = frozenset({"nsubj", "csubj", "obj", "iobj", "obl", "ccomp", "xcomp", "cop", "expl"})
LEXICAL_ARGUMENTS = frozenset({"nsubj", "csubj", "obj", "iobj", "obl", "ccomp", "xcomp"})
OPERATOR_VALUES = {
    ("Polarity", "Neg"): "NEGATIVE_POLARITY_CUE",
    ("Mood", "Pot"): "POTENTIAL_MOOD_CUE",
    ("Mood", "Des"): "DESIDERATIVE_MOOD_CUE",
    ("Mood", "Nec"): "NECESSITATIVE_MOOD_CUE",
    ("Voice", "Pass"): "PASSIVE_VOICE_CUE",
    ("Degree", "Equ"): "EQUATIVE_DEGREE_CUE",
}
GSD_OPERATOR_VALUES = {
    ("Polarity", "Neg"): "NEGATIVE_POLARITY_CUE",
    ("Aspect", "Perf"): "PERFECTIVE_ASPECT_CUE",
    ("Aspect", "Prog"): "PROGRESSIVE_ASPECT_CUE",
    ("Mood", "Int"): "INTERROGATIVE_MOOD_CUE",
    ("Voice", "Pass"): "PASSIVE_VOICE_CUE",
    ("Voice", "Cau"): "CAUSATIVE_VOICE_CUE",
}
# Grammatical dependency labels are interpreted only in the source namespace.
APPLICATION_TYPES = {
    "acl": "CLAUSAL_NOMINAL_MODIFICATION",
    "advcl": "CLAUSAL_ADVERBIAL_DEPENDENCE",
    "ccomp": "CLOSED_CLAUSAL_COMPLEMENT",
    "xcomp": "OPEN_CLAUSAL_COMPLEMENT",
    "csubj": "CLAUSAL_SUBJECT",
    "csubj:outer": "OUTER_CLAUSAL_SUBJECT",
    "csubj:pass": "PASSIVE_CLAUSAL_SUBJECT",
    "nsubj:outer": "OUTER_NOMINAL_SUBJECT",
    "nsubj:pass": "PASSIVE_NOMINAL_SUBJECT",
    "flat:vv": "LEXICALLY_MULTIVERBAL_FLAT_STRUCTURE",
    "compound:redup": "REDUPLICATIVE_COMPOUND",
    "compound": "COMPOUND_COMPONENT",
    "clf": "CLASSIFIER_DEPENDENCE",
    "nummod": "NUMERAL_MODIFICATION",
    "cop": "COPULAR_PREDICATION",
    "dislocated": "DISLOCATED_TOPIC",
    "vocative": "VOCATIVE_ADDRESS",
    "parataxis": "PARATAXIS_RELATION_UNDERSPECIFIED",
    "obl:tmod": "TIME_OBLIQUE",
    "obl:lmod": "LOCATION_OBLIQUE",
    "discourse:sp": "SENTENCE_PARTICLE_ATTACHMENT",
    "det": "DETERMINER_ATTACHMENT",
    "case": "NATIVE_NOMINAL_CASE_MARKER",
    "mark": "NATIVE_SUBORDINATION_MARKER",
    "conj": "COORDINATE_MEMBER_UNDERSPECIFIED",
}
STRUCTURAL_ROLES = frozenset(APPLICATION_TYPES) | {
    "obj", "iobj", "nsubj", "obl", "nmod", "amod", "aux", "case", "mark", "cc", "conj"
}
PREDICATE_POS = frozenset({"VERB", "ADJ"})


def stable(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")).hexdigest()


def offset(start, stop):
    return {"start": start, "end": stop, "offset_unit": "unicode_codepoint", "end_exclusive": True}


def attributes(field):
    if field == "_":
        return {}
    values = {}
    for field in field.split("|"):
        name, separator, value = field.partition("=")
        if separator:
            values[name] = value
    return values


@dataclass(frozen=True, slots=True)
class Token:
    id: int
    form: str
    lemma: str
    upos: str
    xpos: str
    feats: dict
    head: int
    relation: str
    gloss: str | None
    start: int
    end: int

    def site(self):
        return {"id": self.id, "span": [self.start, self.end], "upos": self.upos}

    def lexical_semantics(self):
        lexical_taxonomy = self.xpos.split(",")
        return {
            **self.site(), "lemma": self.lemma, "gloss": self.gloss,
            "native_xpos": self.xpos, "native_taxonomy": lexical_taxonomy,
            "grammatical_features": self.feats,
        }


@dataclass(frozen=True, slots=True)
class Sentence:
    id: str
    chapter: str
    text: str
    text_hash: str
    tokens: dict
    children: dict


def block_to_sentence(lines, meta, chapter):
    text = meta.get("text")
    identity = meta.get("sent_id")
    if not text or not identity or not chapter or not lines:
        raise ValueError("sentence, exact text and native chapter are required")

    cursor = 0
    tokens = {}
    children = defaultdict(list)
    for line in lines:
        cell = line.split("\t")
        if len(cell) != 10 or not cell[0].isascii() or not cell[0].isdecimal():
            raise ValueError("unexpected Kyoto token structure")
        identifier, surface, lemma, upos, xpos, feats, head, role, _enhanced, misc = cell
        identifier, head = int(identifier), int(head)
        if identifier in tokens or not surface:
            raise ValueError("duplicate native token identity or empty token")
        start = text.find(surface, cursor)
        if start < 0 or text[cursor:start].strip():
            raise ValueError("codepoint alignment mismatch")
        cursor = start + len(surface)
        node = Token(identifier, surface, lemma, upos, xpos, attributes(feats), head, role,
                     attributes(misc).get("Gloss"), start, cursor)
        tokens[identifier] = node
        children[head].append(node)

    if text[cursor:].strip() or len(children[0]) != 1 or children[0][0].relation != "root":
        raise ValueError("unaligned tail or invalid root")
    for node in tokens.values():
        seen = set()
        for _ in tokens:
            if not node.head:
                break
            if node.head not in tokens or node.head in seen:
                raise ValueError("non-rooted native dependency")
            seen.add(node.head)
            node = tokens[node.head]
        else:
            raise ValueError("cyclic dependency")
    return Sentence(identity, chapter, text, sha256(text.encode("utf-8")).hexdigest(), tokens, dict(children))


def read_sentences(path, diagnostics, *, fallback_chapter=None):
    chapter = fallback_chapter
    metadata = {}
    block = []
    seen = set()

    def finish():
        identity = metadata.get("sent_id")
        try:
            sentence = block_to_sentence(block, metadata, chapter)
        except (ValueError, TypeError):
            diagnostics["invalid_native_identity_dependency_or_alignment"] += 1
            return None
        if identity in seen:
            raise ValueError(f"duplicate sentence identity in pinned file: {identity}")
        seen.add(identity)
        diagnostics["parsed"] += 1
        return sentence

    with path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.rstrip("\r\n")
            if not line:
                if block:
                    result = finish()
                    if result is not None:
                        yield result
                metadata.clear()
                block.clear()
                continue
            if line.startswith("# "):
                field, separator, value = line[2:].partition(" = ")
                if separator:
                    if field == "newdoc id":
                        chapter = value
                    elif field in {"text", "sent_id"}:
                        metadata[field] = value
            else:
                block.append(line)
    if block:
        result = finish()
        if result is not None:
            yield result


def checked_source(root, split="train", *, source=SOURCE, commit=COMMIT, licence=LICENCE):
    if split not in {"train", "dev", "test"}:
        raise ValueError("expected the official release split")
    private = root / "build" / "semantic-resource-02" / "private"
    receipt = json.loads((private / f"{source}.receipt.json").read_bytes())
    if receipt["commit"] != commit or receipt["data_license"] != licence or not receipt["crc_verified"]:
        raise ValueError("source receipt changed release or licence")
    matches = [row for row in receipt["extracted_files"] if row["path"].endswith(f"-ud-{split}.conllu")]
    if len(matches) != 1:
        raise ValueError("missing unique native split member")
    row = matches[0]
    path = (root / row["path"]).resolve()
    if not path.is_relative_to(private.resolve()) or path.stat().st_size != row["bytes"]:
        raise ValueError("source file escaped its pinned root or changed size")
    with path.open("rb") as stream:
        exact = file_digest(stream, "sha256").hexdigest()
    if exact != row["sha256"] or exact != EXPECTED_SPLIT_HASHES[source][split]:
        raise ValueError("source sha mismatch")
    return path, exact


def cue_roles(token, head):
    return [{"family": label, "feature": name, "native_value": value,
             "cue": token.site(), "syntactic_governor": head.site() if head else None,
             "scope": "NATIVE_ATTACHMENT_ONLY"}
            for name, value in token.feats.items()
            if (label := OPERATOR_VALUES.get((name, value)))]


def predicate_frames(sentence):
    frames = []
    for token in sentence.tokens.values():
        children = sentence.children.get(token.id, ())
        copular = [node for node in children if node.relation == "cop"]
        if token.upos not in PREDICATE_POS and not copular:
            continue
        if token.gloss is None or not token.lemma or len(token.xpos.split(",")) < 3:
            continue
        bindings = [{"slot": node.relation, "dependent": node.site(), "frame_position": "before"
                     if node.id < token.id else "after"}
                    for node in children if node.relation.partition(":")[0] in NATIVE_BINDINGS]
        operators = [cue for node in children for cue in cue_roles(node, token)]
        frames.append({"head": token.lexical_semantics(), "kind": "COPULAR" if copular else "LEXICAL_PREDICATE",
                       "binding_namespace": SCHEME + ":grammatical-functions",
                       "bindings": bindings, "attached_operator_cues": operators})
    return frames


def grammar_applications(sentence):
    for dependent in sentence.tokens.values():
        if not dependent.head:
            continue
        head = sentence.tokens[dependent.head]
        family = APPLICATION_TYPES.get(dependent.relation)
        if family is not None:
            yield {
                "concept": family, "native_relation": dependent.relation, "dependent": dependent.site(),
                "head": head.site(), "direction": "GOVERNOR_TO_DEPENDENT",
                "placement": "before" if dependent.id < head.id else "after",
                "scope": "NATIVE_TYPED_DEPENDENCY", "scheme": SCHEME,
            }
        for labeled in cue_roles(dependent, head):
            yield {
                "concept": labeled["family"], "dependent": dependent.site(), "head": head.site(),
                "native_relation": dependent.relation, "direction": "GOVERNOR_TO_DEPENDENT",
                "placement": "before" if dependent.id < head.id else "after",
                "scope": "NATIVE_GRAMMATICAL_FEATURE", "native_feature": labeled["feature"],
                "native_value": labeled["native_value"], "scheme": SCHEME,
            }


def grammar_patterns(sentence, applications):
    """Train-only contracts for reproducible application to structural inputs."""
    for application in applications:
        head, marked = application["head"], application["dependent"]
        for topology, parent in (("SIBLINGS", head["id"]), ("CHAIN", marked["id"])):
            for other in sentence.children.get(parent, ()):
                if other.id == marked["id"] or other.relation not in STRUCTURAL_ROLES:
                    continue
                spec = (
                    topology, application["concept"], head["upos"], application["native_relation"],
                    marked["upos"], application["placement"], other.relation, other.upos,
                    "before" if other.id < parent else "after",
                    application.get("native_feature"), application.get("native_value"),
                )
                yield spec, head, marked, other.site()
        enclosing = sentence.tokens[head["id"]]
        if enclosing.head and enclosing.relation in {"acl", "advcl", "ccomp", "xcomp", "conj", "parataxis", "csubj"}:
            outer = sentence.tokens[enclosing.head]
            spec = (
                "EMBEDDED", application["concept"], head["upos"], application["native_relation"],
                marked["upos"], application["placement"], enclosing.relation, outer.upos,
                "before" if outer.id < enclosing.id else "after",
                application.get("native_feature"), application.get("native_value"),
            )
            yield spec, head, marked, outer.site()


def grammar_record(value, witness):
    (topology, concept, head_pos, relation, child_pos, side, other_relation, other_pos, other_side,
     feature, feature_value) = value
    constraints = {"head_upos": head_pos, "marked": {"upos": child_pos, "relation": relation,
                    "position": side, "feature": feature, "feature_value": feature_value},
                    "other": {"upos": other_pos, "relation": other_relation, "position": other_side}}
    slots = {"head": "UD_WORD", "marked": "ANNOTATED_UD_DEPENDENT",
             "other": "ANNOTATED_UD_PARENT" if topology == "EMBEDDED" else "ANNOTATED_UD_DEPENDENT"}
    return {"scheme": SCHEME, "kind": "SOURCE_ATTESTED_CONSTRUCTION_SIGNATURE",
            "semantic_contribution": concept, "constraints": constraints, "direction": "GOVERNOR_TO_DEPENDENT",
            "topology": topology,
            "typed_slots": slots,
            "source_witnesses": witness, "operation": "match_observed_construction",
            "limitation": "Applies to an existing native annotation, not an unrestricted parser rule."}


def match_observed_construction(record, graph):
    """Apply an induced contract to a second typed native grammar graph."""
    if record["scheme"] != graph.get("scheme") or record["direction"] != graph.get("direction"):
        return {"matched": False, "reason": "native_scheme_or_direction_mismatch"}
    constraints = record["constraints"]
    if graph.get("head_upos") != constraints["head_upos"]:
        return {"matched": False, "reason": "governor_category_mismatch"}
    topology = record.get("topology")
    if topology not in {"CHAIN", "SIBLINGS", "EMBEDDED"}:
        return {"matched": False, "reason": "unsupported_application_topology"}

    def matches(nodes, expected):
        required = {label: value for label, value in expected.items()
                    if label not in {"feature", "feature_value"} and value is not None}
        name = expected.get("feature")
        value = expected.get("feature_value")
        return [node for node in nodes if all(node.get(key) == wanted for key, wanted in required.items())
                and (name is None or node.get("features", {}).get(name) == value)]

    dependents = graph.get("dependents", [])
    marked = matches(dependents, constraints["marked"])
    if not marked:
        return {"matched": False, "reason": "unsatisfied_native_slot:marked"}
    alternatives = []
    for node in marked:
        pool = {"CHAIN": node.get("dependents", ()), "SIBLINGS": dependents,
                "EMBEDDED": graph.get("parents", ())}[topology]
        alternatives.extend((node["id"], child["id"]) for child in matches(pool, constraints["other"])
                            if child["id"] != node["id"])
    if not alternatives:
        return {"matched": False, "reason": "missing_distinct_native_other"}
    return {"matched": True, "bindings": alternatives, "ambiguity": len(alternatives) > 1,
            "contribution": record["semantic_contribution"]}


def structural_graph(sentence, head_id):
    """Build an input from native topology without using mined witness labels."""
    head = sentence.tokens[head_id]

    def attached(node, parent, rel):
        return {"id": node.id, "upos": node.upos, "relation": rel,
                "position": "before" if node.id < parent.id else "after",
                "features": node.feats}

    parents = []
    if head.head:
        parents.append(attached(sentence.tokens[head.head], head, head.relation))
    dependent_rows = []
    for node in sentence.children.get(head_id, ()):
        row = attached(node, head, node.relation)
        row["dependents"] = [attached(child, node, child.relation)
                             for child in sentence.children.get(node.id, ())]
        dependent_rows.append(row)
    return {"scheme": SCHEME, "direction": "GOVERNOR_TO_DEPENDENT", "head_upos": head.upos,
            "parents": parents, "dependents": dependent_rows}


def interpret_ud_record(kind, payload):
    """A released object returns a typed observation, with no source access."""
    if kind == "SENTENCE_SEMANTIC_VIEW" and payload.get("scheme") == GSD_SCHEME:
        if not payload["operator_cues"]:
            raise ValueError("no explicitly source-marked operator observables")
        for cue in payload["operator_cues"]:
            expected = GSD_OPERATOR_VALUES.get((cue["feature"], cue["native_value"]))
            if not expected or cue["family"] != expected or cue["scope"] != "NATIVE_ATTACHMENT_ONLY":
                raise ValueError("native GSD operator projection is unsupported")
        return {"kind": "SOURCE_MORPHOSYNTAX_CUE_VIEW", "scope": "NATIVE_ATTACHMENT_ONLY",
                "operator_cues": payload["operator_cues"]}
    if payload.get("scheme") != SCHEME:
        raise ValueError("unsupported native annotation input")
    if kind == "GRAMMAR_APPLICATION":
        head, dependent = payload["head"], payload["dependent"]
        if head["id"] == dependent["id"] or payload["direction"] != "GOVERNOR_TO_DEPENDENT":
            raise ValueError("invalid directed native construction")
        if "native_feature" in payload:
            expected = OPERATOR_VALUES.get((payload["native_feature"], payload["native_value"]))
        else:
            expected = APPLICATION_TYPES.get(payload["native_relation"])
        if payload["concept"] != expected:
            raise ValueError("unsupported construction reading")
        return {"kind": "SOURCE_CONSTRUCTION_OBSERVATION", "contribution": expected,
                "governor": head, "dependent": dependent, "scope": payload["scope"]}
    if kind == "GRAMMAR_ABSTRACTION":
        return {"kind": "SOURCE_CONSTRUCTION_CONTRACT", "constraints": payload["constraints"],
                "topology": payload["topology"], "contribution": payload["semantic_contribution"],
                "operation": payload["operation"]}
    if kind == "SENTENCE_SEMANTIC_VIEW":
        frames = payload["predications"]
        if not frames and not payload["operator_cues"]:
            raise ValueError("native sentence view lacks semantic content")
        return {"kind": "SOURCE_PREDICATION_VIEW", "authority": "NATIVE_ANNOTATION_ONLY",
                "frames": frames, "operator_cues": payload["operator_cues"]}
    if kind in {"SELECTION_CONSTRAINT", "VALENCY_FRAME"}:
        if not payload["attestations"] or payload["slot_namespace"] != SCHEME + ":grammatical-functions":
            raise ValueError("native predicate attestation lacks source scope")
        return {"kind": "SOURCE_SLOT_COMPATIBILITY", "predicate": payload["predicate"],
                "certificate": payload["signature"], "attestations": payload["attestations"],
                "authority": "ATTESTED_ONLY"}
    raise ValueError("operation unsupported for released record kind")


def evaluate_kyoto_slots(contract, predicate, offered):
    """Apply positive-only attestation to a scoped, already typed input."""
    if (contract["predicate"] != predicate or offered.get("scheme") != SCHEME or
        contract["slot_namespace"] != offered.get("namespace")):
        return {"status": "UNKNOWN", "reason": "different_native_identity_or_namespace"}
    if contract["signature"] != offered.get("signature"):
        return {"status": "UNKNOWN", "reason": "offered_signature_not_attested_here"}
    return {"status": "MATCH", "authority": "NATIVE_POSITIVE_ATTESTATION",
            "attestations": contract["attestations"], "required_or_exhaustive": False}


def ud_predicate_observations(project_root, *, diagnostics=None):
    """Build corpus-attested argument fillers and recurring frame shapes."""
    diagnostics = diagnostics if diagnostics is not None else Counter()
    path, checksum = checked_source(Path(project_root).resolve())
    slots = defaultdict(dict)
    frames = defaultdict(dict)

    def remember(item, fingerprint, witness):
        if len(item) < 4 and (fingerprint in item or witness["chapter"] not in {prior["chapter"]
                                                                              for prior in item.values()}):
            item.setdefault(fingerprint, witness)

    for sentence in read_sentences(path, diagnostics):
        for item in predicate_frames(sentence):
            identifier = item["head"]["id"]
            node = sentence.tokens[identifier]
            predicate = (node.lemma, node.xpos, node.gloss, item["kind"])
            observed = []
            for role in item["bindings"]:
                native = role["slot"]
                if native.partition(":")[0] not in LEXICAL_ARGUMENTS:
                    continue
                target = sentence.tokens[role["dependent"]["id"]]
                observed.append((native, role["frame_position"], target.upos, target.xpos))
                if not target.gloss or not target.lemma or len(target.xpos.split(",")) < 3:
                    continue
                key = (predicate, native, target.lemma, target.xpos, target.gloss)
                witness = {"native_sentence_id": sentence.id, "chapter": sentence.chapter,
                           "text_sha256": sentence.text_hash, "predicate_span": [node.start, node.end],
                           "argument_span": [target.start, target.end], "source_sha256": checksum}
                remember(slots[key], sentence.text_hash, witness)
            if observed:
                key = (predicate, tuple(sorted(observed)))
                witness = {"native_sentence_id": sentence.id, "chapter": sentence.chapter,
                           "text_sha256": sentence.text_hash, "predicate_span": [node.start, node.end],
                           "source_sha256": checksum}
                remember(frames[key], sentence.text_hash, witness)

    def labeled(values):
        lemma, taxonomy, gloss, pred_type = values
        return {"lemma": lemma, "native_xpos": taxonomy, "gloss": gloss, "kind": pred_type}

    def view(kind, key, pred, signature, witnesses):
        attestations = list(witnesses.values())
        ref = attestations[0]
        evidence = {"scheme": SCHEME, "predicate": labeled(pred), "signature": signature,
                    "scope": "overt attested grammatical roles only; omitted or implicit arguments unassessed",
                    "slot_namespace": SCHEME + ":grammatical-functions", "attestations": attestations,
                    "claim": "ATTESTED_NOT_REQUIRED_OR_EXCLUSIVE", "operation": "evaluate_kyoto_slots"}
        # In open complements, the syntax records the dependent clause; it need
        # not license a specific controller, implied subject, or argument omission.
        if "xcomp" in {entry["native_slot"].partition(":")[0] for entry in signature}:
            evidence["control_alignment"] = "UNASSESSED"
        fingerprint = stable({"scheme": SCHEME, "predicate": pred, "signature": signature})
        interpret_ud_record(kind, evidence)
        diagnostics[kind] += 1
        if len(witnesses) >= 2:
            diagnostics[kind + ":multichapter"] += 1
        return {"kind": kind, "key": key + ":" + fingerprint, "source": SOURCE, "version": VERSION,
                "file_sha": checksum, "language": LANGUAGE, "payload": evidence, "query": pred[0],
                "origin": "SOURCE_NORMALIZED", "split": "train", "group": ref["chapter"],
                "span": offset(*ref["predicate_span"]), "semantic_key": fingerprint}

    for (pred, role, lemma, taxonomy, gloss), witnesses in sorted(slots.items()):
        signature = [{"native_slot": role, "licensed_filler": {"lemma": lemma, "native_xpos": taxonomy,
                                                              "gloss": gloss}}]
        yield view("SELECTION_CONSTRAINT", "positive-lexical-slot", pred, signature, witnesses)
    for (pred, shape), witnesses in sorted(frames.items()):
        if len(witnesses) < 2:
            diagnostics["single_chapter_frame_excluded"] += 1
            continue
        signature = [{"native_slot": role, "position": side, "dependent_upos": pos, "dependent_xpos": taxonomy}
                     for role, side, pos, taxonomy in shape]
        yield view("VALENCY_FRAME", "recurrent-native-frame", pred, signature, witnesses)


def ud_views(project_root, *, diagnostics=None, patterns=True):
    """Yield eligible Kyoto train content. Official dev/test stay disconnected."""
    diagnostics = diagnostics if diagnostics is not None else Counter()
    path, checksum = checked_source(Path(project_root).resolve())
    pattern_evidence = defaultdict(dict)
    seen_applications = set()
    seen_views = set()

    def record(kind, key, payload, query, group, loc, semantic):
        return {"kind": kind, "key": key, "source": SOURCE, "version": VERSION, "file_sha": checksum,
                "language": LANGUAGE, "payload": payload, "query": query, "origin": "SOURCE_NORMALIZED",
                "split": "train", "group": group, "span": loc, "semantic_key": semantic}

    for sentence in read_sentences(path, diagnostics):
        applications = tuple(grammar_applications(sentence))
        frames = predicate_frames(sentence)
        markers = [cue for token in sentence.tokens.values() for cue in cue_roles(token, sentence.tokens.get(token.head))]
        if frames or markers:
            payload = {"scheme": SCHEME, "text_sha256": sentence.text_hash, "predications": frames,
                       "operator_cues": markers, "native_sentence_id": sentence.id,
                       "method": "explicit_source_lexical_gloss_xpos_and_grammatical_cues",
                       "scope": "NO_FACT_OR_GENERAL_AGENT_PATIENT_INFERENCE"}
            key = stable({"text": sentence.text_hash, "frames": frames, "operators": markers})
            if key not in seen_views:
                seen_views.add(key)
                interpret_ud_record("SENTENCE_SEMANTIC_VIEW", payload)
                diagnostics["SENTENCE_SEMANTIC_VIEW"] += 1
                yield record("SENTENCE_SEMANTIC_VIEW", sentence.id + ":predications", payload, sentence.text,
                             sentence.chapter, offset(0, len(sentence.text)), key)
            else:
                diagnostics["duplicate_sentence_view"] += 1
        else:
            diagnostics["no_explicit_semantic_view"] += 1

        for application in applications:
            key = stable({"text": sentence.text_hash, "application": application})
            if key in seen_applications:
                diagnostics["duplicate_grammar_application"] += 1
                continue
            seen_applications.add(key)
            head, child = application["head"], application["dependent"]
            native = f"{sentence.id}:governor-{head['id']}:dependent-{child['id']}:{application['concept']}"
            # Role span is a bounding region and makes no contiguity claim when
            # the native governor and dependent have intervening material.
            start = min(head["span"][0], child["span"][0])
            end = max(head["span"][1], child["span"][1])
            interpret_ud_record("GRAMMAR_APPLICATION", application)
            diagnostics["GRAMMAR_APPLICATION"] += 1
            yield record("GRAMMAR_APPLICATION", native, application, sentence.text, sentence.chapter,
                         offset(start, end), key)

        if patterns:
            for key, head, marked, other in grammar_patterns(sentence, applications):
                support = pattern_evidence[key]
                if len(support) < 6:
                    support.setdefault(sentence.chapter, {
                        "chapter": sentence.chapter, "native_sentence_id": sentence.id,
                        "source_sha256": checksum, "head": head, "marked": marked, "other": other,
                        "text_sha256": sentence.text_hash,
                    })

    if patterns:
        diagnostics["candidate_structural_signatures"] = len(pattern_evidence)
        for key, evidence in sorted(pattern_evidence.items(), key=lambda entry: stable(entry[0])):
            witnesses = list(evidence.values())
            if len(witnesses) < 4 or len({entry["text_sha256"] for entry in witnesses}) < 4:
                continue
            payload = grammar_record(key, witnesses)
            canon = stable({"pattern": key, "scope": SCHEME})
            reference = witnesses[0]
            diagnostics["GRAMMAR_ABSTRACTION"] += 1
            yield record("GRAMMAR_ABSTRACTION", "typed-construction:" + canon, payload,
                         "kyoto:" + payload["semantic_contribution"], reference["chapter"], None, canon)


def ud_modern_operator_views(project_root, *, diagnostics=None):
    """Project explicit native voice/aspect/polarity operators, excluding raw legacy rows."""
    diagnostics = diagnostics if diagnostics is not None else Counter()
    path, checksum = checked_source(Path(project_root).resolve(), source=GSD,
                                    commit=GSD_COMMIT, licence="CC BY-SA 4.0")
    seen = {}
    for sentence in read_sentences(path, diagnostics, fallback_chapter="FILE_ONLY:" + path.name):
        operators = []
        for token in sentence.tokens.values():
            if token.upos not in {"VERB", "ADJ", "AUX", "ADV", "PART"}:
                continue
            for name, value in token.feats.items():
                cue = GSD_OPERATOR_VALUES.get((name, value))
                if cue is None:
                    continue
                target = sentence.tokens.get(token.head)
                operators.append({"family": cue, "feature": name, "native_value": value,
                                  "cue": token.site(), "native_relation": token.relation,
                                  "attachment": target.site() if target else None,
                                  "scope": "NATIVE_ATTACHMENT_ONLY"})
        if not operators:
            continue
        key = stable({"text": sentence.text_hash, "operators": operators, "scheme": GSD_SCHEME})
        if key in seen:
            diagnostics["duplicate_operator_view"] += 1
            continue
        seen[key] = sentence.id
        payload = {"scheme": GSD_SCHEME, "native_sentence_id": sentence.id,
                   "text_sha256": sentence.text_hash, "operator_cues": operators,
                   "method": "deterministic FEATS and directed attachments",
                   "scope": "No inference of broad semantic scope, fact or thematic actor."}
        interpret_ud_record("SENTENCE_SEMANTIC_VIEW", payload)
        diagnostics["SENTENCE_SEMANTIC_VIEW"] += 1
        yield {"kind": "SENTENCE_SEMANTIC_VIEW", "key": sentence.id + ":native-operator-attachment",
               "source": GSD, "version": VERSION, "file_sha": checksum,
               "language": "zh-Hant-Mandarin", "payload": payload, "query": sentence.text,
               "origin": "SOURCE_NORMALIZED", "split": "train", "group": sentence.chapter,
               "span": offset(0, len(sentence.text)), "semantic_key": key}


def audit_heldout_structure_transfer(project_root):
    """Reapply unchanged contracts to unseen native chapter structures."""
    root = Path(project_root).resolve()
    records = {}
    for row in ud_views(root):
        if row["kind"] == "GRAMMAR_ABSTRACTION":
            records[row["semantic_key"]] = row["payload"]
    train, _ = checked_source(root)
    counts = Counter()
    texts = {row.text_hash for row in read_sentences(train, Counter())}
    chapters = set()
    contracts = set()
    for split in ("dev", "test"):
        path, _ = checked_source(root, split)
        parsed = Counter()
        seen_test_texts = set()
        for sentence in read_sentences(path, parsed):
            if sentence.text_hash in texts or sentence.text_hash in seen_test_texts:
                counts[f"{split}:deduplicated_sentences"] += 1
                continue
            seen_test_texts.add(sentence.text_hash)
            chapters.add(sentence.chapter)
            for spec, head, marked, other in grammar_patterns(sentence, grammar_applications(sentence)):
                counts[f"{split}:candidate_application_witnesses"] += 1
                key = stable({"pattern": spec, "scope": SCHEME})
                contract = records.get(key)
                if not contract:
                    continue
                counts[f"{split}:known_contracts_in_new_structures"] += 1
                graph = structural_graph(sentence, head["id"])
                result = match_observed_construction(contract, graph)
                if (marked["id"], other["id"]) not in result.get("bindings", []):
                    raise ValueError("heldout typed matcher did not reproduce recognized native endpoints")
                reversed_graph = {**graph, "direction": "DEPENDENT_TO_GOVERNOR"}
                if match_observed_construction(contract, reversed_graph)["matched"]:
                    raise ValueError("direction reversal accepted by grammar matcher")
                counts[f"{split}:direction_negative_control_rejections"] += 1
                counts[f"{split}:matched_attested_bindings"] += 1
                counts[f"{split}:multiple_possible_bindings"] += result["ambiguity"]
                contracts.add(key)
        counts[f"{split}:parsed"] = parsed["parsed"]
        counts[f"{split}:valid_distinct_heldout_sentences"] = len(seen_test_texts)
    return {"method": "train-only contract matching with native heldout typed input; not raw language parsing",
            "eligible_heldout_chapters": len(chapters), "contracts_with_heldout_witnesses": len(contracts),
            "counts": dict(counts)}


def audit_slot_contracts(project_root):
    """Read deterministic, stratified native slot decisions and authority negatives."""
    counts = Counter()
    coverage = defaultdict(Counter)
    for row in ud_predicate_observations(project_root):
        prefix = "sample:" + row["kind"]
        strata = row["payload"]["predicate"]["kind"]
        if int(row["semantic_key"][:8], 16) % 13 or coverage[prefix][strata] >= 1600:
            continue
        payload = row["payload"]
        offered = {"scheme": SCHEME, "namespace": payload["slot_namespace"],
                   "signature": payload["signature"]}
        if evaluate_kyoto_slots(payload, payload["predicate"], offered)["status"] != "MATCH":
            raise ValueError("attested slot contract application failed")
        # A synthetic contradiction to the offered type is outside the
        # observed scope and must remain unknown, not a negative judgement.
        negative = {"namespace": "UD-GSD:grammatical-functions"}
        if evaluate_kyoto_slots(payload, payload["predicate"], {**offered, **negative})["status"] != "UNKNOWN":
            raise ValueError("unsupported namespace was accepted")
        altered = [{**item, "native_slot": "VIRTUAL_UNATTESTED"} for item in offered["signature"]]
        if evaluate_kyoto_slots(payload, payload["predicate"], {**offered, "signature": altered})["status"] != "UNKNOWN":
            raise ValueError("unsupported argument roles were accepted")
        coverage[prefix][strata] += 1
        counts["positive_attestations"] += 1
        counts["unsupported_namespace_abstentions"] += 1
        counts["unsupported_signature_abstentions"] += 1
    return {"counts": dict(counts), "strata": {key: dict(value) for key, value in coverage.items()},
            "semantic_topology": "match only attested source scoped argument signatures"}


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--transfer", action="store_true")
    modes.add_argument("--predicates", action="store_true")
    modes.add_argument("--modern", action="store_true")
    modes.add_argument("--slot-audit", action="store_true")
    args = cli.parse_args()
    if args.transfer:
        print(json.dumps(audit_heldout_structure_transfer(args.project), ensure_ascii=False, sort_keys=True))
    elif args.slot_audit:
        print(json.dumps(audit_slot_contracts(args.project), ensure_ascii=False, sort_keys=True))
    else:
        counts = Counter()
        generate = ud_predicate_observations if args.predicates else ud_modern_operator_views if args.modern else ud_views
        for _ in generate(args.project, diagnostics=counts):
            pass
        print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
