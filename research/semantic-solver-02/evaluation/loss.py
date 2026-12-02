"""Codex, 2026-12-02. Offline loss with separate omission and commission."""
from collections import Counter

from metrics import match, normalize_operator

LAYER_SCALE = {"scope":3.0,"predicate":2.0,"role":1.0,"value":2.0,"mention":1.0}


def describe(graph, path=()):
    if not isinstance(graph, dict):
        return
    if "operator" in graph:
        yield ("scope", (*path, normalize_operator(graph["operator"])))
        for index, child in enumerate(graph.get("args",())):
            yield from describe(child, (*path,index))
    if "predicate" in graph:
        term = graph["predicate"]
        yield ("predicate",(*path,term))
        for role, arg in graph.get("roles",{}).items():
            if term == "see" and role == "agent":
                role = "experiencer"
            yield ("role",(*path,role))
            val = arg.get("name") if isinstance(arg,dict) else arg
            if isinstance(val, str):
                yield ("value",(*path,role,val))
            elif isinstance(arg,dict):
                yield from describe(arg,(*path,role))
    elif isinstance(graph.get("name"),str):
        yield ("mention",(*path,graph["name"]))


def loss(gold, predicted):
    want = set(describe(gold))
    have = set(describe(predicted))
    missing = Counter(layer for layer, _ in want - have)
    extra = Counter(layer for layer, _ in have - want)
    denom = max(1.,sum(LAYER_SCALE[layer] for layer, _ in want | have))
    value = sum(LAYER_SCALE[k]*(missing[k]+extra[k]) for k in LAYER_SCALE)/denom
    exact = match(gold, predicted)
    return {"exact":exact,"omissions":dict(missing),"commissions":dict(extra),
            "loss":0. if exact else max(0.04, value)}
