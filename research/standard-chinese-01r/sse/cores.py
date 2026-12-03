"""Codex, 2026-12-03. Explicit structures from the independently validated SSE syntax tree."""
from hashlib import sha256
import json
import unicodedata


VERSION = "sse-extraction-v1"
NON_ASSERTED = {
    "conditional", "question", "negated", "volition", "quoted", "hypothetical", "hypothesis",
    "reported", "modal", "embedded_relative", "embedded_complement", "command",
}
_INHERITED_SCOPE = {"CONDITION": "conditional", "QUOTE": "quoted"}
_NOMINAL_MODIFIERS = {
    "owner": "owner", "modifier": "attribute", "attribute": "attribute",
    "quantity": "quantity", "determiner": "determiner", "relative": "relative",
    "region": "region", "localizer": "region", "location": "location",
    "unknown_owner": "unknown_owner",
}
_PREDICATE_MODIFIERS = {
    "aspect": "aspect", "adverb": "manner", "adverbial": "manner", "manner": "manner",
    "time": "time", "negation": "negation", "modality": "modality", "volition": "modality",
    "complement": "complement", "location": "location", "direction": "direction",
    "degree": "degree", "instrument": "instrument", "result": "result", "source": "source",
    "oblique": "oblique",
}
_PRONOUNS = frozenset("他 她 它 他们 她们 它们 自己 其 其中".split())
_UNKNOWN_PREFIXES = ("归属未知", "身份未知", "位置未知", "时间未知", "来源未知")
_UNKNOWN_SLOT = {"归属": "owner", "身份": "identity", "位置": "location", "时间": "time", "来源": "source"}
_SEMANTIC_ROLES = (
    "agent", "theme", "patient", "recipient", "location", "topic", "holder", "possessor",
    "source", "destination", "attribute", "content", "experiencer", "instrument", "ground",
)
_ACTION_FRAMES = frozenset({"intransitive", "transitive", "placement", "ditransitive", "transfer"})


def _token_text(token):
    return token.get("surface", token.get("text", ""))


def _token_span(token):
    return token.get("span", [token.get("start"), token.get("end")])


def _many(value):
    if value is None:
        return ()
    return value if isinstance(value, (tuple, list)) else (value,)


def _binding(node, key):
    values = _many(node.get("bindings", {}).get(key))
    return values[0] if values else None


def _unique(values):
    return list(dict.fromkeys(value for value in values if value is not None))


class _Extraction:
    def __init__(self, tokens, syntax):
        self.tokens = tokens
        self.nodes = {node["id"]: node for node in syntax["nodes"]}
        self.root = syntax["root"]
        self.cores = []
        self.modifiers = []
        self.scopes = []
        self.references = []
        self.unknowns = []
        self._scope_by_key = {}
        self._visited = set()
        self._descendants = {}

    def text(self, span):
        start, end = span
        return "".join(_token_text(tok) for tok in self.tokens
                       if start <= _token_span(tok)[0] < _token_span(tok)[1] <= end)

    def mention(self, node_id):
        if node_id is None:
            return None
        node = self.nodes[node_id]
        idx = node["head"]
        token = self.tokens[idx]
        senses = token.get("sense_candidates", token.get("senses", ()))
        sense_ids = [item.get("sense_id") if isinstance(item, dict) else item for item in senses]
        semantic_types = sorted({item["semantic_type"] for item in senses
                                 if isinstance(item, dict) and item.get("semantic_type")})
        return {"id": node_id, "text": self.text(node["span"]), "head": _token_text(token),
                "span": list(node["span"]), "head_span": list(_token_span(token)), "head_index": idx,
                "lexeme_id": token.get("lexeme_id"), "sense_candidates": _unique(sense_ids),
                "semantic_types": semantic_types, "selected_sense": token.get("sense_selected"),
                "syntax_rule": node["rule"]}

    def scope(self, node, scope_kind, target=None):
        key = node["id"], scope_kind, target
        if key not in self._scope_by_key:
            ref = f"scope:{node['id']}:{scope_kind}"
            item = {"id": ref, "kind": scope_kind, "target": target or node["id"],
                    "source_spans": [list(node["span"])],
                    "commitment": "non_asserted" if scope_kind in NON_ASSERTED else "textual_assertion",
                    "verified_fact": False}
            self._scope_by_key[key] = item
            self.scopes.append(item)
        return self._scope_by_key[key]

    def event(self, node, inherited, relative_target):
        features = node.get("features", {})
        local_kind = features.get("scope") or "asserted"
        outer = next((item["kind"] for item in reversed(inherited) if item["kind"] in NON_ASSERTED), None)
        effective = (outer if outer == "conditional" and local_kind in {"asserted", "modal"}
                     else local_kind if local_kind in NON_ASSERTED else outer or "asserted")
        obligations = list(inherited)
        if local_kind != "asserted" or outer is None:
            obligations.append(self.scope(node, local_kind))
        subject = _binding(node, "subject")
        pred = _binding(node, "predicate")
        role_mapping = {role: ref for role in _SEMANTIC_ROLES if (ref := _binding(node, role))}
        voice = features.get("voice", "active")
        object_nodes = _unique([*_many(node.get("bindings", {}).get("objects")),
                                _binding(node, "object"), _binding(node, "recipient")])
        if voice == "passive":
            object_nodes = [ref for ref in object_nodes if ref != subject]
        if voice == "active" and features.get("frame") in _ACTION_FRAMES:
            if subject is not None:
                role_mapping.setdefault("agent", subject)
            if direct := _binding(node, "object"):
                role_mapping.setdefault("theme", direct)
        theme = role_mapping.get("theme") or role_mapping.get("patient")
        if relative_target is not None and theme is None and features.get("open_role") == "object":
            theme = relative_target
            role_mapping["theme"] = theme
            self.references.append({"kind": "licensed_relative_binding", "mention": node["id"],
                                    "antecedent": theme, "role": "theme",
                                    "source_spans": [list(node["span"]), list(self.nodes[theme]["span"])]})
        if voice == "ba" and theme is not None:
            object_nodes = _unique([*object_nodes, theme])
        object_nodes.sort(key=lambda ref: self.nodes[ref]["span"])
        mentions = {ref: self.mention(ref) for ref in _unique([subject, pred, *object_nodes, *role_mapping.values()])}
        sentence_kind = (voice if voice in {"ba", "passive"} else
                         "question" if effective == "question" else features.get("frame", "clause"))
        core = {"id": f"core:{node['id']}", "syntax_node": node["id"], "voice": "active" if voice == "ba" else voice,
                "kind": sentence_kind, "frame": features.get("frame"), "construction_voice": voice,
                "subject": mentions.get(subject), "predicate": mentions.get(pred),
                "objects": [mentions[ref] for ref in object_nodes], "role_mapping": role_mapping,
                "role_mentions": {role: mentions[ref] for role, ref in role_mapping.items()},
                "construction": features.get("construction") or node["rule"],
                "source_spans": [list(node["span"])], "scope": effective,
                "scope_ids": [item["id"] for item in obligations],
                "commitment": "textual_assertion" if effective == "asserted" else "non_asserted",
                "verified_fact": False}
        self.cores.append(core)
        # PRED owns its local modifiers while surface-oriented PP links may live on CLAUSE.
        self.record_modifiers(node, pred, _PREDICATE_MODIFIERS)
        return obligations

    def record_modifiers(self, node, target, policy):
        if target is None:
            return
        target_mention = self.mention(target)
        for binding, kind in policy.items():
            for child in _many(node.get("bindings", {}).get(binding)):
                if child == target:
                    continue
                child_node = self.nodes[child]
                value = self.mention(child)
                normalized = value
                effective_kind = kind
                if kind in {"location", "oblique"} and child_node["kind"] == "PP":
                    normalized = self.mention(_binding(child_node, "head")) or value
                    marker = _binding(child_node, "marker")
                    if marker is not None and (aspect := _binding(self.nodes[marker], "aspect")):
                        self.record_modifiers({"bindings": {"aspect": aspect}, "kind": "MOD",
                                               "rule": self.nodes[marker]["rule"]}, target, _PREDICATE_MODIFIERS)
                if kind == "owner" and child_node["rule"] == "owner-marker":
                    normalized = self.mention(_binding(child_node, "head")) or value
                if kind == "attribute" and child_node["rule"] == "adjective-marked":
                    normalized = self.mention(_binding(child_node, "head")) or value
                if kind == "location" and node["kind"] == "NP" and child_node.get("category") == "LOC":
                    effective_kind = "region"
                if kind == "manner" and ("time" in value["semantic_types"] or
                   child_node.get("category") == "TIME" or node["rule"] == "predicate-time"):
                    effective_kind = "time"
                data = {"target": target, "target_head": target_mention["head"],
                        "target_span": target_mention["head_span"], "kind": effective_kind,
                        "value": normalized["text"], "value_head": normalized["head"],
                        "source_spans": [normalized["span"]], "source_node": normalized["id"],
                        "expression": value["text"], "expression_span": value["span"],
                        "syntax_rule": node["rule"]}
                # Binders may explicitly assert missing information. This carries no invented identity.
                missing = None
                if kind in {"attribute", "unknown_owner"}:
                    missing = next((prefix for prefix in _UNKNOWN_PREFIXES if value["text"].startswith(prefix)), None)
                if kind == "unknown_owner" or missing is not None:
                    slot = "owner" if missing is None else _UNKNOWN_SLOT[missing[:2]]
                    data.update(kind=f"unknown_{slot}", value=None, explicit=True, expression=value["text"])
                    unknown = {"slot": slot, "target": target, "value": None, "explicit": True,
                               "expression": value["text"], "source_spans": [value["span"]]}
                    if unknown not in self.unknowns:
                        self.unknowns.append(unknown)
                self._add_modifier(data)
                if kind == "attribute" and (degree := _binding(child_node, "degree")):
                    self.record_modifiers({"bindings": {"degree": degree}, "kind": "MOD", "rule": child_node["rule"]},
                                          child, _PREDICATE_MODIFIERS)

    def _add_modifier(self, data):
        key = data["target"], data["kind"], data["source_node"]
        for index, old in enumerate(self.modifiers):
            if (old["target"], old["kind"], old["source_node"]) == key:
                if len(data["expression"]) > len(old["expression"]):
                    self.modifiers[index] = data
                return
        self.modifiers.append(data)

    def descendants(self, node_id):
        if node_id not in self._descendants:
            self._descendants[node_id] = {node_id}.union(*map(self.descendants, self.nodes[node_id]["children"]))
        return self._descendants[node_id]

    def walk(self, node_id, scopes=(), nominal_target=None, predicate_target=None, relative_target=None):
        if (node_id, tuple(item["id"] for item in scopes), nominal_target, predicate_target, relative_target) in self._visited:
            return
        self._visited.add((node_id, tuple(item["id"] for item in scopes), nominal_target, predicate_target, relative_target))
        node = self.nodes[node_id]
        kind = node["kind"]
        child_scopes = scopes
        if kind == "CLAUSE" and _binding(node, "predicate") is not None:
            child_scopes = self.event(node, scopes, relative_target)
        elif kind == "CLAUSE" and node.get("features", {}).get("scope") == "question":
            child_scopes = (*scopes, self.scope(node, "question"))
        if kind == "NP":
            nominal_target = nominal_target or node_id
            self.record_modifiers(node, nominal_target, _NOMINAL_MODIFIERS)
        if kind == "PRED":
            predicate_target = predicate_target or node_id
            self.record_modifiers(node, predicate_target, _PREDICATE_MODIFIERS)
        if not node["children"]:
            token = self.tokens[node["head"]]
            if _token_text(token) in _PRONOUNS:
                entry = {"kind": "unresolved_reference", "mention": node_id, "antecedent": None,
                         "source_spans": [list(node["span"])], "expression": _token_text(token)}
                if entry not in self.references:
                    self.references.append(entry)
        for child in node["children"]:
            nested = child_scopes
            shared = None
            contained = self.descendants(child)
            bound_relative = bool(contained.intersection(_many(node.get("bindings", {}).get("relative"))))
            nested_content = _binding(node, "content") in contained
            if kind == "CONDITION" and contained.intersection((_binding(node, "antecedent"), _binding(node, "consequent"))):
                nested = (*scopes, self.scope(node, _INHERITED_SCOPE[kind]))
            elif kind == "QUOTE" and nested_content:
                nested = (*scopes, self.scope(node, node.get("features", {}).get("scope") or _INHERITED_SCOPE[kind]))
            elif bound_relative:
                nested = (*scopes, self.scope(node, "embedded_relative", nominal_target))
                shared = nominal_target
            elif kind in {"CLAUSE", "PRED"} and nested_content:
                nested = (*child_scopes, self.scope(node, "embedded_complement"))
            child_node = self.nodes[child]
            if kind == "CLAUSE" and _binding(node, "predicate") in contained:
                next_predicate = _binding(node, "predicate")
            elif kind in {"PRED", "VP"} and child_node["head"] == node["head"]:
                next_predicate = predicate_target
            else:
                next_predicate = None
            next_nominal = nominal_target if kind == "NP" and child_node["head"] == node["head"] else None
            self.walk(child, nested, next_nominal, next_predicate, shared or relative_target)


def extract(tokens, syntax):
    """Consume semantic bindings from validated syntax. No text reparse or effect dispatch."""
    state = _Extraction(tokens, syntax)
    state.walk(syntax["root"])
    return {"cores": state.cores, "modifiers": state.modifiers, "scopes": state.scopes,
            "references": state.references, "unknowns": state.unknowns, "version": VERSION}


def _is_punctuation_or_space(value):
    return all(char.isspace() or unicodedata.category(char).startswith("P") for char in value)


def realize(raw_text, tokens, syntax, structure):
    """Recompose from token leaves and inert separators, checking exact source coverage."""
    errors = []
    nodes = {node["id"]: node for node in syntax.get("nodes", ())}
    covered_indices = {node["head"] for node in nodes.values() if not node["children"]}
    pieces = []
    end = 0
    for idx, token in enumerate(tokens):
        start, stop = _token_span(token)
        value = _token_text(token)
        if not (end <= start < stop <= len(raw_text)) or raw_text[start:stop] != value:
            errors.append("INVALID_TOKEN_SPAN")
            continue
        gap = raw_text[end:start]
        if gap:
            pieces.append({"span": [end, start], "literal": gap, "kind": "separator"})
            if not _is_punctuation_or_space(gap):
                errors.append("UNREPRESENTED_INPUT")
        if idx not in covered_indices and not _is_punctuation_or_space(value):
            errors.append("NO_SYNTAX_LEAF")
        pieces.append({"span": [start, stop], "literal": value, "kind": "token", "index": idx})
        end = stop
    if tail := raw_text[end:]:
        pieces.append({"span": [end, len(raw_text)], "literal": tail, "kind": "separator"})
        if not _is_punctuation_or_space(tail):
            errors.append("UNREPRESENTED_INPUT")
    rebuilt = "".join(item["literal"] for item in pieces)
    if rebuilt != raw_text:
        errors.append("RECONSTRUCTION_MISMATCH")
    for modifier in structure.get("modifiers", ()):
        if modifier["target"] not in nodes or modifier["source_node"] not in nodes:
            errors.append("DANGLING_MODIFIER")
    for core in structure.get("cores", ()):
        if any(ref not in nodes for ref in core["role_mapping"].values()):
            errors.append("DANGLING_ROLE")
    return {"version": VERSION, "normalized_sentence": rebuilt if not errors else None,
            "valid": not errors, "errors": _unique(errors), "pieces": pieces,
            "source_sha256": sha256(raw_text.encode()).hexdigest(),
            "reconstructed_sha256": sha256(rebuilt.encode()).hexdigest(),
            "structure_fingerprint": structure_fingerprint(structure)}


def structure_fingerprint(structure):
    """Compare meaning-bearing spans on reparse without commitment from arbitrary node IDs."""
    def mention_key(mention):
        return None if mention is None else [mention["head"], mention["span"]]

    body = {
        "cores": [{"subject": mention_key(core["subject"]), "predicate": mention_key(core["predicate"]),
                   "objects": [mention_key(obj) for obj in core["objects"]],
                   "roles": {role: mention_key(ref) for role, ref in core["role_mentions"].items()},
                   "scope": core["scope"], "voice": core["voice"]} for core in structure.get("cores", ())],
        "modifiers": sorted([(item["kind"], item["target_span"], item["source_spans"])
                             for item in structure.get("modifiers", ())]),
        "scopes": sorted([(item["kind"], item["source_spans"]) for item in structure.get("scopes", ())]),
        "unknowns": sorted([(item["slot"], item["source_spans"]) for item in structure.get("unknowns", ())]),
    }
    return sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def render(result):
    """A deterministic human-facing answer grounded in the reference-checked parse."""
    header = result["admission"]
    lines = [f"准入 {header['status']}｜句法 {header['syntax_status']}｜支持 {header['support']}"]
    if header["status"] != "ACCEPT":
        return "\n".join([*lines, "判定依据 " + "、".join(header.get("reason_codes", ()))])
    text_by_scope = {"asserted": "输入陈述", "question": "疑问", "negated": "否定", "volition": "意愿",
                     "conditional": "条件", "quoted": "引用", "reported": "转述",
                     "embedded_relative": "定语子句", "embedded_complement": "补足子句"}
    for core in result.get("cores", ()):
        subj = core["subject"]["head"] if core["subject"] else "无独立表层主语"
        pred = core["predicate"]["head"] if core["predicate"] else "无谓语"
        objects = "、".join(value["head"] for value in core["objects"])
        gloss = " ".join(value for value in (subj, pred, objects) if value)
        lines.append(f"{text_by_scope.get(core['scope'], core['scope'])}｜{gloss}")
    for item in result.get("modifiers", ()):
        value = item["value"] if item["value"] is not None else "未知"
        lines.append(f"修饰 {value} → {item['target_head']}（{item['kind']}）")
    return "\n".join(lines)
