"""Codex, 2026-12-02. Evidence-backed lexical types over the immutable SC02 indexes."""
from dataclasses import dataclass
from collections import defaultdict
import json
import re

from .teacher import is_a


@dataclass(frozen=True, slots=True)
class LexicalSupport:
    namespace: str
    native_identity: str
    type_contracts: tuple[str, ...]
    root_terms: tuple[str, ...] = ()
    native_roles: tuple[tuple[str, str], ...] = ()


# Only noun senses receive the additional root inventory. A root is a type
# proposal for this sense; it does not equate same-spelled source identities.
HOWNET_NOUN_ROOTS = {
    "food|食品": "food",
    "vegetable|蔬菜": "food",
    "InfoElement|信息元素": "information",
    "LandVehicle|车": "vehicle",
    "time|时间": "time",
    "community|团体": "social",
    "disease|疾病": "medical",
    "medicine|药物": "medical",
    "material|材料": "thing",
    "text|语文": "language",
    "knowledge|知识": "information",
    "land|陆地": "geography",
    "waters|水域": "geography",
    "FlowerGrass|花草": "plant",
    "tree|树": "plant",
    "facilities|设施": "artifact",
    "clothing|衣物": "clothing",
    "Unit|单位": "quantity",
    "cardinal|基数": "number",
}

# These constraints read a named child relation on the current sememe branch,
# rather than assuming every embedded mention of a type describes the head.
HOWNET_ROLE_TYPES = {
    ("food|食品", "modifier", "StateLiquid|液态"): "liquid-food",
}

# These COW native synset IDs were checked against the original lexical view
# and independently typed teacher vocabulary. Only an exact directed upward
# edge can transport this type to a particular descendant sense.
COW_UPPER_TYPES = {
    "cow-07557434-n": "food",
    "cow-04424218-n": "thing",
    "cow-06333653-n": "name",
    "cow-07933274-n": "drink",
    "cow-06929742-n": "language",
    "cow-04468005-n": "vehicle",
    "cow-03051540-n": "clothing",
    "cow-07573696-n": "food",
    "cow-04081281-n": "restaurant",
    "cow-11669921-n": "plant",
    "cow-05145118-n": "information",
    "cow-13306870-n": "financial",
    "cow-06267145-n": "document",
    "cow-04049098-n": "geography",
    "cow-08615374-n": "geography",
    "cow-07804323-n": "food",
    "cow-03841666-n": "room",
    "cow-07747607-n": "fruit",
    "cow-03925226-n": "artifact",
    "cow-09918248-n": "person",
    "cow-13403331-n": "financial",
    "cow-03147509-n": "container",
    "cow-04199027-n": "clothing",
    "cow-03699975-n": "device",
    "cow-13134947-n": "fruit",
    "cow-08491027-n": "information",
    "cow-08524735-n": "geography",
    "cow-07881800-n": "drink",
    "cow-06634376-n": "information",
    "cow-12041446-n": "plant",
    "cow-02834778-n": "vehicle",
    "cow-10665698-n": "person",
    "cow-08208560-n": "organization",
    "cow-10753442-n": "person",
    "cow-13384557-n": "amount",
    "cow-10162991-n": "person",
    "cow-13163250-n": "plant",
    "cow-07884567-n": "drink",
    "cow-08226699-n": "geography",
    "cow-14845743-n": "liquid",
    "cow-13104059-n": "plant",
}
_COW_ID = re.compile(r"OA:SCV2:SENSE:COW-1\.1:(cow-\d{8}-n)-w\d+")


def _most_specific(types):
    unique = frozenset(types)
    fits = sorted(t for t in unique if all(is_a(t, other) for other in unique))
    return fits[0] if len(fits) == 1 else None


def hownet_projection(payload, reviewed_roots):
    """Return a branch-compatible type and bounded native feature evidence."""
    identity = str(payload["native_sense_id"])
    roots, branches, native, contract_ids = [], [], [], []
    tree = payload["definition_tree"]
    if len(tree) > 16:
        return None, LexicalSupport("HowNet KDML", identity, ())
    for branch in tree:
        if not branch:
            continue
        head = branch[0]
        root = head["name"]
        roots.append(root)
        typing = reviewed_roots.get(root)
        if payload["pos"] == "noun" and root in HOWNET_NOUN_ROOTS:
            typing = HOWNET_NOUN_ROOTS[root]
            contract_ids.append("OA:SCVC02:TYPE:HOWNET:root:" + root)
        role_types = []
        for child in head.get("children", ())[:16]:
            role = child.get("role")
            name = child.get("name")
            if not role or not name:
                continue
            native.append((role, name))
            rule = (root, role, name)
            if payload["pos"] == "noun" and rule in HOWNET_ROLE_TYPES:
                role_types.append(HOWNET_ROLE_TYPES[rule])
                contract_ids.append("OA:SCVC02:TYPE:HOWNET:role:" + "/".join(rule))
        if role_types:
            typing = _most_specific((typing, *role_types) if typing else role_types)
        branches.append(typing)
    # An untyped branch remains a live unknown. A mapped sibling alone does
    # not eliminate ambiguity for the complete individual native sense.
    semantic_type = _most_specific(branches) if branches and all(branches) else None
    features = LexicalSupport("HowNet KDML", identity, tuple(dict.fromkeys(contract_ids)) if semantic_type else (),
                              tuple(dict.fromkeys(roots)), tuple(dict.fromkeys(native)))
    return semantic_type, features


def cow_upward_index(connection):
    """Compile a small in-memory projection of the verified source relations."""
    observations = defaultdict(list)
    for relation in ("hypernym", "instance_hypernym"):
        prefix = relation + "|"
        rows = connection.execute(
            "SELECT key,pattern,examples FROM contract WHERE kind='lexical_relation' "
            "AND source='COW-1.1' AND key>=? AND key<? ORDER BY key,pattern",
            (prefix, prefix + "\U0010ffff"))
        for key, body, raw_proof in rows:
            pattern = json.loads(body)
            witnesses = json.loads(raw_proof)
            target = pattern.get("target")
            source = pattern.get("source_synset")
            if (not witnesses or not source or key != prefix + source
                or pattern.get("native_relation") != relation
                or pattern.get("direction") != "native_from_to"
                or target not in COW_UPPER_TYPES):
                continue
            observations[source].append((COW_UPPER_TYPES[target], target, witnesses))
    results = {}
    for source, neighbors in observations.items():
        semantic_type = _most_specific(n[0] for n in neighbors)
        if semantic_type:
            contracts = tuple(dict.fromkeys("OA:SCVC02:TYPE:COW:" + n[1] for n in neighbors))
            proof = tuple(dict.fromkeys(ref for _, _, witnesses in neighbors for ref in witnesses[:2]))
            results[source] = semantic_type, contracts, proof
    return results


def cow_projection(index, lexical_id):
    """Type a COW noun from its own upward relation, never its surface alias."""
    native = _COW_ID.fullmatch(lexical_id)
    if native and native.group(1) in index:
        semantic_type, contracts, proof = index[native.group(1)]
        features = LexicalSupport("COW 1.1 noun sense", lexical_id, contracts)
        return semantic_type, features, proof
    return None, None, ()


# Cue tables rank a typed sense modestly. They never manufacture its class or
# override role unification. Feature tags remain source-local.
_CONTEXT_CUES = (
    ("OA:SCVC02:CONTEXT:material-information", "InfoElement|信息元素",
     ("查阅", "查找", "阅读", "提供", "整理", "发送", "传递", "提交"), ()),
    ("OA:SCVC02:CONTEXT:vegetable-consumption", "vegetable|蔬菜",
     ("吃", "尝", "炒", "煮", "夹"), ()),
    ("OA:SCVC02:CONTEXT:food-consumption", "food|食品", ("吃", "喝", "尝", "煮", "做"), ()),
    ("OA:SCVC02:CONTEXT:vehicle-motion", "LandVehicle|车",
     ("乘坐", "搭乘", "开", "坐"), ("驶", "停", "开往", "到")),
)


def contextual_weight(value, left, right):
    """Return bounded rank support and the rule used for a native sense."""
    if not isinstance(value, LexicalSupport) or value.namespace != "HowNet KDML":
        return 0, ()
    left = left.rstrip("了过着") if left.endswith(("了", "过", "着")) else left
    supports = tuple(identity for identity, root, left_cues, right_cues in _CONTEXT_CUES
                     if root in value.root_terms and (left.endswith(left_cues) or right.startswith(right_cues)))
    return (1, supports) if supports else (0, ())
