"""Codex, 2026-12-02: typed clause holes, controlled subjects and local scope.

This module owns graph transformations. It does not query the source store or
modify conversation state. A search caller supplies the predicate's type check.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import permutations


PREFIX = "OA:SCVC02:COMPOSE:"
_TRANSPARENT = frozenset({
    "negation", "not_actual", "certain", "uncertain", "possible", "necessary",
    "ought", "able", "future", "permission", "continuing",
})
_CONTROL_FRAMES = frozenset({
    "want", "plan", "decide", "try", "promise", "intend", "agree", "refuse",
    "continue", "start", "stop", "prepare", "attempt",
})
_SUBJECT_ROLES = frozenset({"agent", "experiencer", "speaker", "mover", "holder"})
_CONTENT_ROLES = frozenset({"content", "proposition", "action", "message"})


@dataclass(frozen=True, slots=True)
class UnaryDraft:
    boundary: int
    operators: tuple[str, ...]
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class UnaryContract:
    forms: tuple[str, ...]
    chain: tuple[str, ...]
    identity: str


def _unary(identity, forms, *chain):
    return UnaryContract(tuple(forms.split()), chain, PREFIX + "auxiliary:" + identity)


UNARY_CONTRACTS = (
    _unary("negation", "并不是 并不 并非 不是 不", "negation"),
    _unary("event-not-actual", "并没有 尚未 未曾 没有 没 未", "not_actual"),
    _unary("negative-capacity", "无法 不能", "negation", "able"),
    _unary("unsuccessful-capacity", "没能 未能", "not_actual", "able"),
    _unary("uncertainty", "不一定 未必 不见得", "uncertain"),
    _unary("epistemic-possibility", "有可能 或许 可能 也许 大概", "possible"),
    _unary("epistemic-certainty", "一定 肯定 必定", "certain"),
    _unary("obligation", "必须 务必 不得不", "necessary"),
    _unary("normative-recommendation", "应该 应当", "ought"),
    _unary("ability", "能够 能 会", "able"),
    _unary("future", "将会 将要 会", "future"),
    _unary("permission", "可以 准许", "permission"),
    _unary("prohibition", "不许 不准 禁止 别 不要", "prohibit"),
    _unary("already", "已经", "adverb:已经"),
    _unary("progressive", "正在 正 在", "adverb:正在"),
    _unary("continuing", "仍然 依然", "adverb:仍然"),
    _unary("repeated", "又", "adverb:又"),
    _unary("order-adjunct", "马上", "adverb:马上"),
    _unary("distributive", "全都 都", "adverb:都"),
    _unary("focus-necessary", "才", "adverb:才"),
    _unary("focus-consequent", "就", "adverb:就"),
    _unary("focus-additive", "也", "adverb:也"),
)


def _index(position):
    index = defaultdict(list)
    for contract in UNARY_CONTRACTS:
        for form in contract.forms:
            index[form[position]].append((form, contract))
    return {char: tuple(sorted(entries, key=lambda item: (-len(item[0]), item[1].identity)))
            for char, entries in index.items()}


_HEAD = _index(0)
_TAIL = _index(-1)


def _matching(text, lo, hi, boundary, left_to_right):
    index = _HEAD if left_to_right else _TAIL
    char = text[boundary] if left_to_right else text[boundary - 1]
    matched = []
    for form, contract in index.get(char, ()):
        if matched and len(form) < len(matched[0][0]):
            break
        before, after = ((boundary, boundary + len(form)) if left_to_right
                         else (boundary - len(form), boundary))
        if before >= lo and after <= hi and text.startswith(form, before, after):
            matched.append((form, contract))
    return matched


def _scopes(text, lo, hi, left_to_right, max_layers=4):
    if not 0 <= lo <= hi <= len(text):
        raise ValueError("scope bounds must be inside normalized input")
    if not 1 <= max_layers <= 6:
        raise ValueError("unary scope permits one to six adjacent layers")
    initial = lo if left_to_right else hi
    frontier = (UnaryDraft(initial, (), ()),)
    results = {}
    for _ in range(max_layers):
        ready = {}
        for state in frontier:
            if not (lo <= state.boundary < hi if left_to_right else lo < state.boundary <= hi):
                continue
            for form, contract in _matching(text, lo, hi, state.boundary, left_to_right):
                if left_to_right:
                    value = UnaryDraft(state.boundary + len(form), state.operators + contract.chain,
                                       state.evidence + (contract.identity,))
                else:
                    value = UnaryDraft(state.boundary - len(form), contract.chain + state.operators,
                                       (contract.identity,) + state.evidence)
                # Distinct readings of the same modal survive; duplicate lexical
                # decompositions do not create extra scope candidates.
                key = (value.boundary, value.operators)
                results.setdefault(key, value)
                ready.setdefault(key, value)
        frontier = tuple(ready.values())
        if not frontier:
            break
    return tuple(results.values())


def prefix_scopes(text, lo, hi, max_layers=4):
    """Consume scope words from a clause's left boundary."""
    return _scopes(text, lo, hi, True, max_layers)


def suffix_scopes(text, lo, hi, max_layers=4):
    """Consume scope words directly before an event anchor."""
    return _scopes(text, lo, hi, False, max_layers)


def content_index(frame):
    """Return an unambiguous slot declared able to carry a proposition."""
    matches = [i for i, role in enumerate(frame.roles)
               if role.name in _CONTENT_ROLES and {"proposition", "event"}.intersection(role.types)]
    return matches[0] if len(matches) == 1 else None


@dataclass(frozen=True, slots=True)
class OpenSlot:
    path: tuple[int, ...]
    predicate: str
    role: str


def _event_under_scope(graph):
    """Reach only the event governed by transparent local unary scope."""
    path = ()
    while graph.get("kind") == "operator":
        args = graph.get("args", ())
        if graph.get("operator") not in _TRANSPARENT or len(args) != 1:
            return None, ()
        graph = args[0]
        path += (0,)
    return (graph, path) if graph.get("kind") == "event" else (None, ())


def open_slots(graph):
    """Describe holes that may be bound without crossing quotation or another proposition."""
    event, path = _event_under_scope(graph)
    return tuple(OpenSlot(path, event["predicate"], role)
                 for role in event.get("missing_roles", ())) if event is not None else ()


def _rewrite(graph, path, operation):
    if not path:
        return operation(graph)
    position, *tail = path
    args = list(graph["args"])
    args[position] = _rewrite(args[position], tail, operation)
    return {**graph, "args": args}


def bind_slot(graph, hole, argument):
    """Return a rewritten graph or no result for an invalid, stale or occupied slot."""
    if hole not in open_slots(graph) or not isinstance(argument, dict):
        return None
    event, _ = _event_under_scope(graph)
    if hole.role in event.get("roles", {}):
        return None

    def bind(event):
        roles = {**event.get("roles", {}), hole.role: argument}
        missing = [role for role in event["missing_roles"] if role != hole.role]
        result = {**event, "roles": roles}
        if missing:
            result["missing_roles"] = missing
        else:
            result.pop("missing_roles", None)
        return result

    return _rewrite(graph, hole.path, bind)


def controlled_content(frame_key, actor, graph, accepts):
    """Fill a uniquely open, typed subject slot for licensed controller frames."""
    return control_subject(graph, actor, accepts) if frame_key in _CONTROL_FRAMES else None


def control_subject(graph, actor, accepts):
    """Bind an explicit construction controller, with a supplied role constraint."""
    holes = open_slots(graph)
    if len(holes) != 1 or holes[0].role not in _SUBJECT_ROLES:
        return None
    event, _ = _event_under_scope(graph)
    hole = holes[0]
    if actor.get("kind") not in {"entity", "variable"} or not accepts(event, hole.role, actor):
        return None
    return bind_slot(graph, hole, actor)


_QUANTIFIERS = {
    "每个": "forall", "每": "forall", "所有": "forall", "all": "forall", "universal": "forall",
    "有些": "exists", "一些": "exists", "existential": "exists",
}


def quantified_graphs(graph):
    """Bind quantified argument domains without manufacturing entity instances.

    Multiple quantified roles keep each possible relative scope (up to six for
    three binders). Missing role proposals deliberately keep their old partial
    graph until the role is filled. Larger binder sets lack a bounded contract.
    """
    body, path = _event_under_scope(graph)
    if body is None or body.get("missing_roles"):
        return (graph,)
    binders = []
    roles = dict(body.get("roles", {}))
    for role, argument in roles.items():
        determiner = argument.get("determiner")
        if argument.get("kind") != "entity" or determiner not in _QUANTIFIERS:
            continue
        variable = "q:" + role
        roles[role] = {"kind": "variable", "name": variable, "variable_id": variable,
                       "type": argument.get("type"), "quantified": True}
        binders.append((_QUANTIFIERS[determiner], role, variable, {**argument, "determiner": None}))
    if not binders:
        return (graph,)
    if len(binders) > 3:
        return ()
    bounded = _rewrite(graph, path, lambda node: {**node, "roles": roles})
    graphs = []
    for order in permutations(binders):
        result = bounded
        for operation, role, variable, domain in reversed(order):
            result = {"kind": "operator", "operator": operation, "args": [domain, result],
                      "binder": {"role": role, "variable_id": variable}}
        graphs.append(result)
    return tuple(graphs)


def has_free_query(graph, bound=frozenset()):
    """Recognize free interrogative variables without leaking an embedded scope."""
    if not isinstance(graph, dict):
        return False
    if graph.get("kind") == "variable":
        return not graph.get("quantified") and graph.get("variable_id") not in bound
    operation = graph.get("operator")
    if operation in {"quote", "reported", "question"}:
        return False
    if operation in {"forall", "exists"}:
        args = graph.get("args", ())
        identity = graph.get("binder", {}).get("variable_id")
        if len(args) != 2 or not identity:
            return False
        domain, body = args
        return (has_free_query(domain, bound)
                or has_free_query(body, bound | {identity}))
    return any(has_free_query(part, bound)
               for part in (*graph.get("args", ()), *graph.get("roles", {}).values()))


def well_bound(graph, bound=frozenset()):
    """Reject malformed or dangling quantified variables before asserting or rendering."""
    if not isinstance(graph, dict):
        return False
    if graph.get("kind") == "variable" and graph.get("quantified"):
        return graph.get("variable_id") in bound
    if graph.get("operator") in {"forall", "exists"}:
        args = graph.get("args", ())
        identity = graph.get("binder", {}).get("variable_id")
        if len(args) != 2 or not identity:
            return False
        return well_bound(args[0], bound) and well_bound(args[1], bound | {identity})
    return all(well_bound(part, bound)
               for part in (*graph.get("args", ()), *graph.get("roles", {}).values()))


def realizable_quantifier(graph):
    """Restore a surface determiner only for a locally licensed single binder."""
    operation = graph.get("operator")
    if operation not in {"forall", "exists"} or len(graph.get("args", ())) != 2 or not well_bound(graph):
        return None
    domain, body = graph["args"]
    binding = graph.get("binder", {})
    event, path = _event_under_scope(body)
    if event is None or domain.get("kind") != "entity":
        return None
    role = binding.get("role")
    variable = event.get("roles", {}).get(role, {})
    if (variable.get("kind") != "variable" or not variable.get("quantified")
            or variable.get("variable_id") != binding.get("variable_id")):
        return None
    determiner = "每个" if operation == "forall" else "有些"
    return _rewrite(body, path, lambda item: {
        **item, "roles": {**item["roles"], role: {**domain, "determiner": determiner}}
    })
