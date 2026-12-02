"""Codex, 2026-12-02. Compile a real SS02 role layout into an additive derivation forest."""
from dataclasses import dataclass
from itertools import combinations
from math import isfinite, prod

from .forest_training import checked_objective, forest_nll
from .packed import Edge


BASE_OFFSET = "@ss02:role-offset"
CERTIFICATE = {"acyclic": True, "interface_compatible": True, "additive_score": True,
               "additive_loss": True, "derivation_measure_declared": True}


class UnfactorableRoleForest(ValueError):
    """The recorded role assignment space is empty, malformed, or over budget."""


def _intersects(first, second):
    return first is not None and second is not None and first[0] < second[1] and second[0] < first[1]


@dataclass(frozen=True, slots=True)
class Option:
    identity: str
    span: tuple | None
    features: tuple
    sources: tuple


@dataclass(frozen=True, slots=True)
class RoleForest:
    forest: dict
    root: str
    premises: dict
    interface: dict
    labels: dict
    counts: dict

    @staticmethod
    def score_weights(learned):
        if BASE_OFFSET in learned:
            raise ValueError("baseline offsets are fixed and cannot be learned")
        return {**learned, BASE_OFFSET: 1.0}

    def evaluate(self, learned, *, objective="risk"):
        result = checked_objective(self.forest, self.root, self.score_weights(learned),
                                   certificate=CERTIFICATE, objective=objective)
        result["fixed_offset_adjoint"] = result["gradient"].pop(BASE_OFFSET, 0.)
        return result

    def constrained(self):
        # Reference subforest is formed only by deletion. Existing edge IDs,
        # child states and every factor remain byte-for-byte unchanged.
        selected = {}
        visited = set()

        def visit(node):
            if node in visited:
                return bool(selected.get(node))
            visited.add(node)
            options = []
            for edge in self.forest[node]:
                role, identity = self.premises[edge.id][:2]
                if role in self.labels and identity not in self.labels[role]:
                    continue
                if all(visit(child) for child in edge.children):
                    options.append(edge)
            selected[node] = tuple(options)
            return bool(options)

        return selected if visit(self.root) else None

    def evaluate_nll(self, learned):
        if not self.labels:
            return {"status": "UNOBSERVED_REFERENCE", "gradient": {}}
        gold = self.constrained()
        if not gold:
            return {"status": "NO_REFERENCE_ASSIGNMENT", "gradient": {}}
        result = forest_nll(self.forest, self.root, gold, self.root, self.score_weights(learned),
                            certificate={**CERTIFICATE, "gold_subforest_subset": True})
        result["fixed_offset_adjoint"] = result["gradient"].pop(BASE_OFFSET, 0.)
        result["status"] = "OK"
        return result


def _role_options(rows):
    by_identity = {}
    for item in rows:
        identity = item["id"]
        if not isinstance(identity, str) or not identity:
            raise UnfactorableRoleForest("invalid-choice-identity")
        raw_span = item.get("span")
        span = tuple(raw_span) if raw_span is not None else None
        if span is not None and (len(span) != 2 or any(type(x) is not int for x in span) or span[0] < 0):
            raise UnfactorableRoleForest("invalid-role-span")
        if span is not None and span[0] >= span[1]:
            # The actual weighted binder cannot use this option.
            continue
        source = tuple(sorted(set(item.get("sources", ()))))
        factors = dict(item["features"])
        if BASE_OFFSET in factors or not all(isinstance(key, str) and isfinite(value)
                                             for key, value in factors.items()):
            raise UnfactorableRoleForest("invalid-role-features")
        baseline = item["offset"]
        if not isfinite(baseline):
            raise UnfactorableRoleForest("nonfinite-baseline")
        if baseline:
            factors[BASE_OFFSET] = baseline
        choice = Option(identity, span, tuple(sorted(factors.items())), source)
        if by_identity.setdefault(identity, choice) != choice:
            raise UnfactorableRoleForest("conflicting-choice-identity")
    return tuple(by_identity.values())


def _components(domains):
    """A dependency edge exists iff two distinct role spans can overlap."""
    adjacency = {role: set() for role in domains}
    for first, second in combinations(domains, 2):
        if any(_intersects(one.span, two.span) for one in domains[first] for two in domains[second]):
            adjacency[first].add(second)
            adjacency[second].add(first)
    todo = set(domains)
    for start in domains:
        if start not in todo:
            continue
        component = set()
        pending = [start]
        while pending:
            role = pending.pop()
            if role in todo:
                todo.remove(role)
                pending.extend(adjacency[role] & todo)
                component.add(role)
        # Preserve frame slot order for tied domain cardinalities.
        yield tuple(sorted((r for r in domains if r in component), key=lambda r: len(domains[r])))


def compile_role_forest(domains, *, predicate, construction, anchor, labels=None, max_states=4096,
                        max_edges=16384, polarity=(), source_profile="SCVC02-Mandarin"):
    """Compile the available pre-pruning SS02 role space for a single anchored layout.

    Node identity is local to this invocation. An overlap-connected component
    keeps future-relevant occupied spans in its interface. An AND joins only
    components for which no cross-component span conflict can occur. OR
    measures explicit derivations, preserving distinct sense and offset
    evidence even when their surface outputs coincide. Upstream lexical
    truncation, later typed binding, global operators and cross-turn identity
    are outside this certificate.
    """
    if max_states < 1 or max_edges < 1:
        raise ValueError("forest size bounds must be positive")
    anchor = tuple(anchor)
    if len(anchor) != 2 or any(type(x) is not int for x in anchor) or not 0 <= anchor[0] < anchor[1]:
        raise UnfactorableRoleForest("invalid-predicate-anchor")
    options = {role: _role_options(rows) for role, rows in domains.items()}
    labels = {role: frozenset(choices) for role, choices in (labels or {}).items() if role in options}
    if any(not rows for rows in options.values()):
        raise UnfactorableRoleForest("empty-role-domain")
    components = tuple(_components(options))
    forest, premises, numbers = {}, {}, {}
    inspected = 0

    def add_node(identity, items, count):
        forest[identity] = tuple(items)
        numbers[identity] = count

    def make_edge(node, alternatives, role=None, choice=None, children=()):
        identity = f"{node}/e{len(alternatives)}"
        refs = choice.sources if choice else ()
        premises[identity] = (role, choice.identity if choice else None, choice.span if choice else None, refs)
        if len(premises) > max_edges:
            raise UnfactorableRoleForest("edge-budget")
        return Edge(identity, children, choice.features if choice else (),
                    float(role in labels and choice.identity not in labels[role]))

    child_roots = []
    for component_no, roles in enumerate(components):
        memo = {}
        future_spans = [
            frozenset(o.span for r in roles[step:] for o in options[r] if o.span is not None)
            for step in range(len(roles) + 1)
        ]

        def visit(step, occupied):
            nonlocal inspected
            state = (step, occupied)
            if state in memo:
                return memo[state]
            inspected += 1
            if inspected > max_states:
                raise UnfactorableRoleForest("state-budget")
            node = f"c{component_no}.s{len(memo)}"
            # Reserve a stable state ID before compiling children. The slot
            # advances at every recursive call, which makes cycles impossible.
            memo[state] = node
            if step == len(roles):
                add_node(node, (make_edge(node, ()),), 1)
                return node
            role = roles[step]
            edges = []
            count = 0
            for choice in options[role]:
                if any(_intersects(choice.span, used) for used in occupied):
                    continue
                live = tuple(sorted(
                    used for used in {*occupied, choice.span} if used is not None
                    and any(_intersects(used, future) for future in future_spans[step + 1])
                ))
                child = visit(step + 1, live)
                if child is not None:
                    edges.append(make_edge(node, edges, role, choice, (child,)))
                    count += numbers[child]
            if not edges:
                memo[state] = None
                return None
            add_node(node, edges, count)
            return node

        child = visit(0, ())
        if child is None:
            raise UnfactorableRoleForest("unsatisfiable-overlap")
        child_roots.append(child)

    root = "assignment"
    add_node(root, (make_edge(root, (), children=tuple(child_roots)),),
             prod(numbers[child] for child in child_roots))
    interface = {"predicate": predicate, "construction": construction, "anchor": anchor,
                 "polarity": tuple(polarity), "profile": source_profile,
                 "support": "local pre-pruning role assignments",
                 "independence": "no span overlap across distinct role components"}
    counts = {"roles": len(options), "choices": sum(map(len, options.values())),
              "components": len(components), "states_inspected": inspected,
              "derivations": numbers[root], "observed_roles": len(labels)}
    return RoleForest(forest, root, premises, interface, labels, counts)
