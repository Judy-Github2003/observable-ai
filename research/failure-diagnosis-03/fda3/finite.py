"""Codex, 2026-12-02. Proof discipline for a closed, typed constructor sublanguage."""
from dataclasses import dataclass
from itertools import product

from .opportunities import digest


@dataclass(frozen=True)
class Constructor:
    name: str
    arguments: tuple[str, ...]
    result: str


def closure(target, symbols, constructors, *, depth, budget, comparable=True, declared=True):
    """Enumerate all ordered expressions of depth <= depth, with a disclosed work limit."""
    if depth < 0 or budget < 0:
        raise ValueError("depth and budget must be nonnegative")
    domain = {"symbols": symbols, "constructors": [(op.name, op.arguments, op.result) for op in constructors],
              "depth": depth, "budget": budget}
    prefix = {"declared_domain_sha256": digest(domain), "depth": depth, "budget": budget}
    if not comparable or not declared:
        return prefix | {"status": "REFERENCE_NOT_COMPARABLE" if not comparable else "UNKNOWN_OPERATION_SPACE"}
    # Each node includes its type and minimum witnessed depth. Enumeration counts
    # exclude duplicate recipes, not repeated contents with distinct symbol IDs.
    found = {tuple(node): (typ, 0) for node, typ in symbols}
    if target in found:
        return prefix | {"status": "WITNESS_FOUND_NOT_MINIMAL", "target": target, "witness_depth": 0,
                         "operations_attempted": 0, "unique_expressions": len(found)}
    attempts = 0
    seen = set()
    for level in range(1, depth + 1):
        pools = {}
        for expr, (typ, _) in found.items():
            pools.setdefault(typ, []).append(expr)
        extra = {}
        for op in constructors:
            for inputs in product(*(pools.get(typ, ()) for typ in op.arguments)):
                recipe = (op.name, *inputs)
                if recipe in seen:
                    continue
                if attempts == budget:
                    return prefix | {"status": "NOT_FOUND_WITHIN_BOUND", "operations_attempted": attempts,
                                     "unique_expressions": len(found) + len(extra), "engine_exhausted": False}
                attempts += 1
                seen.add(recipe)
                extra[recipe] = (op.result, level)
                if recipe == target:
                    return prefix | {"status": "WITNESS_FOUND_NOT_MINIMAL", "target": target,
                                     "witness_depth": level, "operations_attempted": attempts,
                                     "engine_exhausted": False, "unique_expressions": len(found) + len(extra)}
        found.update(extra)
        if not extra:
            break
    return prefix | {"status": "UNEXPRESSIBLE_PROVEN_IN_DECLARED_DSL", "operations_attempted": attempts,
                     "unique_expressions": len(found), "engine_exhausted": True}
