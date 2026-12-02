"""Codex, 2026-12-02: bounded role assignment with reversible constraint search."""

from collections import defaultdict, deque
from dataclasses import dataclass
import json
from typing import Callable


@dataclass(frozen=True, slots=True)
class Constraint:
    code: str
    variables: tuple
    accepts: Callable


@dataclass(frozen=True, slots=True)
class SearchResult:
    solutions: tuple
    exhaustive: bool
    visited_nodes: int
    checks: int
    pruned_values: int
    reasons: tuple
    trace: tuple
    trace_truncated: bool

    @property
    def status(self):
        if not self.exhaustive:
            return "BUDGET_EXHAUSTED"
        return "SAT" if self.solutions else "UNSAT"


class _BudgetReached(Exception):
    pass


def solve(domains, constraints, *, max_nodes=128, max_checks=8192,
          max_solutions=128, trace=False, propagate=True):
    """Enforce unary and grouped binary consistency, then branch by MRV."""
    if min(max_nodes, max_checks, max_solutions) < 1:
        raise ValueError("constraint limits must be positive")
    constraints = tuple(constraints)
    choices = {var: tuple(domain) for var, domain in domains.items()}
    positions = {var: index for index, var in enumerate(choices)}
    current = {var: tuple(range(len(domain))) for var, domain in choices.items()}
    unary = defaultdict(list)
    paired = defaultdict(list)
    neighbors = defaultdict(list)
    for rule in constraints:
        if len(rule.variables) not in (1, 2) or not all(v in choices for v in rule.variables):
            raise ValueError(f"invalid variables for constraint {rule.code}")
        first = rule.variables[0]
        if len(rule.variables) == 1 or first == rule.variables[-1]:
            unary[first].append(rule)
            continue
        second = rule.variables[1]
        key = tuple(sorted((first, second), key=positions.__getitem__))
        if key not in paired:
            neighbors[first].append(second)
            neighbors[second].append(first)
        paired[key].append(rule)

    checks = visited = pruned = 0
    trail = []
    solutions = []
    reasons = {}
    events = []
    dropped_events = 0

    def log(event, **details):
        nonlocal dropped_events
        if trace:
            if len(events) < 192:
                events.append({"event": event, **details})
            else:
                dropped_events += 1

    def check(rule, values):
        nonlocal checks
        if checks == max_checks:
            raise _BudgetReached("constraint_check_budget")
        checks += 1
        return rule.accepts(*(choices[var][values[var]] for var in rule.variables))

    def restrict(var, retained):
        before = current[var]
        if before != retained:
            trail.append((var, before))
            current[var] = retained
        return len(before) - len(retained)

    def restore(mark):
        while len(trail) > mark:
            var, prior = trail.pop()
            current[var] = prior

    def revise(var, retained, rule_codes, peer=None):
        nonlocal pruned
        before = current[var]
        count = restrict(var, retained)
        if count:
            pruned += count
            log("propagated", variable=var, peer=peer, rules=rule_codes,
                removed=tuple(i for i in before if i not in retained), retained=retained)
        if not retained:
            reasons.setdefault(("empty_domain", var, *rule_codes), None)
        return bool(retained), count

    def propagate_domains():
        for var, rules in unary.items():
            retained = tuple(i for i in current[var] if all(check(r, {var: i}) for r in rules))
            if not revise(var, retained, tuple(r.code for r in rules))[0]:
                return False
        queue = deque((v, w) for v in choices for w in neighbors[v])
        queued = set(queue)
        while queue:
            var, peer = queue.popleft()
            queued.remove((var, peer))
            key = tuple(sorted((var, peer), key=positions.__getitem__))
            rules = paired[key]
            # A single witness for the whole conjunction is required. Checking
            # rules in isolation could match each against a different value.
            retained = tuple(i for i in current[var] if any(
                all(check(rule, {var: i, peer: j}) for rule in rules)
                for j in current[peer]
            ))
            ok, changed = revise(var, retained, tuple(r.code for r in rules), peer)
            if not ok:
                return False
            if changed:
                for neighbor in neighbors[var]:
                    arc = (neighbor, var)
                    if arc not in queued:
                        queue.append(arc)
                        queued.add(arc)
        return True

    def visit():
        nonlocal visited
        if visited == max_nodes:
            raise _BudgetReached("constraint_node_budget")
        if len(solutions) == max_solutions:
            raise _BudgetReached("constraint_solution_budget")
        visited += 1
        for var, values in current.items():
            if not values:
                reasons.setdefault(("empty_input_domain", var), None)
                return
        if propagate and not propagate_domains():
            return
        remaining = [var for var in current if len(current[var]) > 1]
        if not remaining:
            ids = {var: values[0] for var, values in current.items()}
            if not propagate:
                for rule in constraints:
                    if not check(rule, ids):
                        reasons.setdefault(("terminal_conflict", rule.code), None)
                        log("terminal_conflict", rule=rule.code, assignment=tuple(ids.items()))
                        return
            solutions.append({var: choices[var][i] for var, i in ids.items()})
            log("solution", assignment=tuple(ids.items()))
            return
        var = min(remaining, key=lambda v: (len(current[v]), positions[v]))
        for candidate in current[var]:
            mark = len(trail)
            before = len(solutions)
            restrict(var, (candidate,))
            log("branch", variable=var, candidate=candidate)
            try:
                visit()
            finally:
                restore(mark)
                log("backtrack", variable=var, candidate=candidate,
                    solutions_added=len(solutions) - before)

    exhaustive = True
    try:
        visit()
    except _BudgetReached as exc:
        exhaustive = False
        reasons.setdefault((str(exc),), None)
        log("budget", reason=str(exc))
    return SearchResult(tuple(solutions), exhaustive, visited, checks, pruned, tuple(reasons),
                        tuple(events), bool(dropped_events))


@dataclass(frozen=True, slots=True)
class RoleChoice:
    nominal: object
    span: tuple[int, int] | None = None
    scope: tuple[str, ...] = ()

    @property
    def graph(self):
        return self.nominal.graph

    @property
    def identity(self):
        # The graph may carry a discourse identity. A surface name by itself
        # does not equate alternatives with different types or modifiers.
        graph = self.graph
        if graph.get("entity_id"):
            return ("entity", graph["entity_id"])
        if graph.get("variable_id"):
            return ("variable", self.scope, graph["variable_id"])
        return ("structure", json.dumps(graph, sort_keys=True, ensure_ascii=False,
                                         separators=(",", ":")))


@dataclass(frozen=True, slots=True)
class BindingResult:
    bindings: tuple
    exhaustive: bool
    visited_nodes: int
    checks: int
    pruned_values: int
    reasons: tuple
    trace: tuple
    trace_truncated: bool
    status: str


def delayed_bindings(frame, domains, *, accepts=None, order=(), equal=(), distinct=(),
                     scope=(), bound_variables=None, max_nodes=128, max_checks=8192,
                     max_solutions=128, trace=False, propagate=True):
    """Build constraints from the selected SCVC02 predicate's real roles."""
    domains = {index: tuple(options) for index, options in domains.items()}
    if any(not isinstance(i, int) or not 0 <= i < len(frame.roles) for i in domains):
        return BindingResult((), True, 0, 0, 0, (("undeclared_role", frame.key),), (), False, "UNSAT")

    def accepts_role(role, value):
        if accepts is not None:
            return accepts(role, value.nominal)
        if role.types and value.graph.get("type") == "unknown":
            return False
        return role.accepts(value.graph)

    rules = [
        Constraint("role_type:" + frame.roles[index].name, (index,),
                   lambda option, role=frame.roles[index]: accepts_role(role, option))
        for index in domains
    ]
    rules.extend(
        Constraint("directed_span_order", (left, right),
                   lambda first, second: first.span is not None and second.span is not None
                   and first.span[1] <= second.span[0])
        for left, right in zip(order, order[1:])
    )
    rules.extend(Constraint("shared_identity", pair, lambda a, b: a.identity == b.identity)
                 for pair in equal)
    rules.extend(Constraint("distinct_identity", pair, lambda a, b: a.identity != b.identity)
                 for pair in distinct)
    rules.extend(Constraint("scope_accessibility", pair,
                            lambda host, nested: nested.scope[:len(host.scope)] == host.scope)
                 for pair in scope)
    if bound_variables is not None:
        permitted = frozenset(bound_variables)
        rules.extend(Constraint("bound_variable", (index,),
                                lambda value: value.graph.get("kind") != "variable"
                                or value.graph.get("variable_id") in permitted)
                     for index in domains)
    result = solve(domains, tuple(rules), max_nodes=max_nodes, max_checks=max_checks,
                   max_solutions=max_solutions, trace=trace, propagate=propagate)
    return BindingResult(tuple({i: option.nominal for i, option in solution.items()}
                               for solution in result.solutions), result.exhaustive, result.visited_nodes,
                         result.checks, result.pruned_values, result.reasons, result.trace,
                         result.trace_truncated, result.status)
