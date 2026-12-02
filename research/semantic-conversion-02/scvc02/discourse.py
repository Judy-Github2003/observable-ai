"""Codex, 2026-12-02: local discourse contracts and targeted state revision.

All operations build proposals for the research engine. They never mutate a
graph, a session, a source database, or a formally committed world state.
"""
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
import json

from .composition import bind_slot, open_slots
from .scope import top_offsets


PREFIX = "OA:SCVC02:DISCOURSE:"
_SUBJECT = ("agent", "experiencer", "mover", "speaker", "holder", "actor")
_THEME = ("theme", "item", "asset")
_ANTECEDENT_ROLES = {**{name: _SUBJECT for name in _SUBJECT}, **{name: _THEME for name in _THEME}}
_EXPLICIT_REPAIR = (
    "我刚才说错了", "刚才说错了", "前面说错了", "我说错了", "说错了",
    "准确地说", "更正一下", "纠正一下", "更正", "不对",
)
_BOUNDARY = frozenset("，,；;。:：！？!? \t\r\n")
_DOCUMENT_END = frozenset("。！？?!；;\n")
_DOCUMENT_SOFT = frozenset("，,")


@dataclass(frozen=True, slots=True)
class RoleShare:
    role: str
    antecedent_role: str
    argument: dict


@dataclass(frozen=True, slots=True)
class SharedRoles:
    graph: dict
    bindings: tuple[RoleShare, ...]
    evidence: tuple[str, ...]


def _event_immediately_before(left):
    """A sequence may supply its last assertion, never an older scoped child."""
    depth = 0
    while left.get("operator") == "sequence" and depth < 12:
        args = left.get("args", ())
        if len(args) < 2:
            return None
        left = args[-1]
        depth += 1
    if left.get("kind") != "event" or left.get("missing_roles"):
        return None
    return left


def _stable(node):
    return json.dumps(node, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _independently_named(argument):
    return (isinstance(argument, dict) and argument.get("kind") == "entity"
            and argument.get("type") not in {None, "entity", "unknown"}
            and argument.get("name") and not argument.get("uncertain"))


def _at_slot(graph, path):
    for index in path:
        graph = graph["args"][index]
    return graph


def share_sequence(left_graph, right_graph, accepts):
    """Bind only compatible, unique local participants, keeping right-hand scope."""
    left = _event_immediately_before(left_graph)
    holes = open_slots(right_graph)
    if left is None or not 1 <= len(holes) <= 2:
        return None
    current = right_graph
    bindings = []
    for hole in holes:
        origin = _at_slot(current, hole.path)
        antecedents = {}
        for role in _ANTECEDENT_ROLES.get(hole.role, ()):
            argument = left.get("roles", {}).get(role)
            if _independently_named(argument) and accepts(origin, hole.role, argument):
                antecedents.setdefault(_stable(argument), (role, argument))
        if len(antecedents) != 1:
            return None
        precedent, argument = next(iter(antecedents.values()))
        revised = bind_slot(current, hole, argument)
        if revised is None:
            return None
        current = revised
        bindings.append(RoleShare(hole.role, precedent, argument))
    return SharedRoles(current, tuple(bindings),
                       tuple(PREFIX + "sequence-share:" + item.role for item in bindings))


def correction_prefix(text, lo, hi):
    """Recognize an overt repair marker terminated by a surface boundary."""
    if not 0 <= lo <= hi <= len(text):
        raise ValueError("correction bounds must lie within the input")
    for wording in _EXPLICIT_REPAIR:
        boundary = lo + len(wording)
        if boundary >= hi or not text.startswith(wording, lo, hi) or text[boundary] not in _BOUNDARY:
            continue
        while boundary < hi and text[boundary] in _BOUNDARY:
            boundary += 1
        if boundary < hi:
            return boundary
    return None


def document_spans(normalized, limit=192):
    """Preserve all offsets and split only at overt top-level boundaries.

    A range that cannot be divided within the limit is returned whole. The
    caller can mark that range as unsupported while parsing the other ranges.
    """
    if type(limit) is not int or limit < 1:
        raise ValueError("clause limit must be a positive integer")
    if not normalized:
        return ()
    ends, soft = [], []
    size = len(normalized)
    for position in top_offsets(normalized, 0, size):
        char = normalized[position]
        next_position = position + 1
        if char in _DOCUMENT_END and (
            next_position == size or normalized[next_position] not in _DOCUMENT_END
        ):
            ends.append(next_position)
        elif char in _DOCUMENT_SOFT:
            numeric = (position > 0 and next_position < size
                       and normalized[position - 1].isdigit() and normalized[next_position].isdigit())
            if not numeric:
                soft.append(next_position)
    if not ends or ends[-1] != size:
        ends.append(size)

    ranges = []
    lo = 0
    for hi in ends:
        while hi - lo > limit:
            first = bisect_right(soft, lo)
            if first >= len(soft) or soft[first] >= hi:
                break
            last_within_limit = bisect_right(soft, lo + limit, lo=first) - 1
            cut = soft[max(first, last_within_limit)]
            ranges.append((lo, cut))
            lo = cut
        ranges.append((lo, hi))
        lo = hi
    return tuple(ranges)


@dataclass(frozen=True, slots=True)
class LocationCorrection:
    target: str
    previous_locations: tuple[str, ...]
    replacement_location: str
    superseded: tuple[str, ...]
    evidence: tuple[str, ...]


def _entity_identity(node):
    for key in ("entity_id", "referent_id"):
        if value := node.get(key):
            return key, value
    return ("descriptor", node["name"], node.get("type"), node.get("sense"),
            _stable(node.get("modifiers", [])), node.get("determiner"), node.get("quantity"))


def _temporal_identity(event):
    roles = event.get("roles", {})
    return _stable({
        "fact_time": event.get("time"),
        "temporal_scope": event.get("temporal"),
        "bounded_slots": {role: roles[role] for role in ("time", "date", "duration") if role in roles},
    })


def _single_location_claim(graph, derive):
    if graph.get("kind") != "event" or graph.get("missing_roles"):
        return None
    effects = tuple(derive(graph))
    if len(effects) != 1 or effects[0].relation != "location":
        return None
    entry = effects[0]
    roles = graph.get("roles", {})
    matches = {}
    for target_role in _THEME:
        target = roles.get(target_role)
        if _independently_named(target) and target["name"] == entry.subject:
            matches[_entity_identity(target)] = target
    if len(matches) != 1 or not entry.value:
        return None
    identity = next(iter(matches))
    return (identity, _temporal_identity(graph)), entry


def plan_location_correction(assertions: Mapping[str, dict], replacement, derive):
    """Revise only the conflicting location state of the explicitly named target."""
    new = _single_location_claim(replacement, derive)
    if new is None:
        return None
    target_key, new_location = new
    previous, superseded = [], []
    for identity, graph in assertions.items():
        claim = _single_location_claim(graph, derive)
        if claim is None or claim[0] != target_key:
            continue
        current = claim[1]
        previous.append(current.value)
        if current.value != new_location.value:
            superseded.append(identity)
    if not previous:
        return None
    return LocationCorrection(new_location.subject, tuple(previous), new_location.value,
                              tuple(superseded), (PREFIX + "explicit-location-slot-repair",))
