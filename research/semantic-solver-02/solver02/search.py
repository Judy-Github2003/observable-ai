"""Codex, 2026-12-02. Upstream weighted assignment and retention over the frozen parser."""
from collections import Counter, deque
from dataclasses import dataclass, replace
from hashlib import sha256
from heapq import heappop, heappush
from itertools import count
from math import isfinite

from scvc02.engine import Analysis, canonical
from scvc02.teacher import is_a
from solver01.engine import ObservedAnalysis


ROLE_KINDS = frozenset({"entity", "variable", "event", "operator"})
WEIGHTS = {"role": 1.8, "lexical": 0.8, "open": 0.65, "construction": 0.45}
DEFAULT_LAYOUT_BONUS = {"disposal": 1.0, "passive": 1.0, "source-disposal": 1.0, "topic": 0.6,
                        "dative": 0.7, "double-object": 0.6, "relative": 0.55, "active": 0.2}


def role_grade(role, graph):
    """Graded selection restrictions. A type conflict remains a viable fragment."""
    if not role.types:
        return "NOT_REQUIRED", 0.0
    node = graph.get("kind")
    actual = "proposition" if node == "operator" else "event" if node == "event" else graph.get("type")
    wanted = tuple(role.types)
    if actual in (None, "", "unknown", "any", "entity"):
        return "UNKNOWN", -0.25
    if actual in wanted:
        return "EXACT", 1.0
    if any(is_a(actual, expected) for expected in wanted):
        return "SUBTYPE", 0.8
    if any(is_a(expected, actual) for expected in wanted):
        return "COMPATIBLE", 0.15
    return "CONFLICT", -0.88


def lexical_grade(nominal):
    if not nominal.certain:
        return -0.4
    if nominal.graph.get("kind") in {"event", "operator"}:
        # Child structure is propagated separately, not disguised as lexical evidence.
        return 0.0
    return max(-1.0, min(1.0, nominal.score / 9))


@dataclass(frozen=True, slots=True)
class RoleSearch:
    assignments: tuple
    expansions: int
    structural_rejections: int
    frontier: int
    frontier_upper_bound: float | None
    limits: tuple


def weighted_bind(domains, support, *, max_nodes, top_k):
    """Best-first on fixed syntactic span alternatives with an admissible bound.

    Each concrete domain member retains its own lexical and role score. Overlap
    crosses two distinct overt slots in this layout, so it remains hard.
    """
    if not domains:
        return RoleSearch(({},), 0, 0, 0, None, ())
    if any(not options for options in domains.values()):
        return RoleSearch((), 0, 1, 0, None, ())
    order = sorted(domains, key=lambda i: (len(domains[i]), i))
    scored = {i: sorted(((support(i, option), option) for option in domains[i]),
                        key=lambda row: -row[0]) for i in order}
    pending_best = [0.0]
    for i in reversed(order):
        pending_best.append(pending_best[-1] + scored[i][0][0])
    pending_best.reverse()
    sequence = count()
    agenda = [(-pending_best[0], 0, next(sequence), 0.0, ())]
    found = []
    expansions = rejected = 0
    while agenda and expansions < max_nodes and len(found) < top_k:
        _, neg_depth, _, total, assigned = heappop(agenda)
        depth = -neg_depth
        expansions += 1
        if depth == len(order):
            found.append(dict(zip(order, assigned)))
            continue
        for quality, option in scored[order[depth]]:
            span = option.span
            if span is not None and (span[0] >= span[1] or any(
                    other.span is not None and span[0] < other.span[1] and other.span[0] < span[1]
                    for other in assigned)):
                rejected += 1
                continue
            score = total + quality
            heappush(agenda, (-score - pending_best[depth + 1], -depth - 1, next(sequence),
                             score, (*assigned, option)))
    limits = ()
    if agenda:
        limits = ("NODE_BUDGET",) if expansions == max_nodes else ("ASSIGNMENT_CAPACITY",)
    return RoleSearch(tuple(found), expansions, rejected, len(agenda),
                      -agenda[0][0] if agenda else None, limits)


def graph_family(graph):
    """Stable broad family used to protect alternative first-level scopes."""
    if graph.get("kind") == "operator":
        return ("scope", graph.get("operator"),
                tuple(child.get("operator", child.get("predicate")) for child in graph.get("args", ())))
    if graph.get("kind") == "event":
        return ("roles", graph.get("predicate"),
                tuple(sorted((role, value.get("sense", value.get("type")))
                             for role, value in graph.get("roles", {}).items())))
    return ("fragment", graph.get("type"))


def diverse_rank(candidates, capacity):
    """Reserve part of each bounded beam for different scope or frame layouts."""
    if len(candidates) <= capacity:
        return candidates
    if capacity == 1:
        return candidates[:1]
    leading = list(candidates[:max(1, capacity * 2 // 3)])
    selected = {key for key, _ in leading}
    families = {graph_family(row.graph) for _, row in leading}
    for entry in candidates[len(leading):]:
        key, row = entry
        family = graph_family(row.graph)
        if family not in families:
            families.add(family)
            selected.add(key)
            leading.append(entry)
            if len(leading) == capacity:
                return tuple(leading)
    for entry in candidates:
        if entry[0] not in selected:
            leading.append(entry)
            if len(leading) == capacity:
                break
    return tuple(leading)


class GradedAnalysis(ObservedAnalysis):
    """Weight legal alternatives inside real A/B generation, before parent joins."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        weights = getattr(self.engine, "upstream_weights", {})
        self.weights = {**WEIGHTS, **weights}
        if any(not isfinite(v) or v < 0 for v in self.weights.values()):
            raise ValueError("upstream weights must be finite and nonnegative")
        self.local_scores = {}
        self._aggregates = {}
        self._graded = Counter()
        self._graded_limits = []
        self._beam_limit = self.beam

    def role_ok(self, role, value):
        graph = value.graph
        if not isinstance(graph, dict) or graph.get("kind") not in ROLE_KINDS:
            return False
        if "soft-role" in self.engine.disabled:
            return super().role_ok(role, value)
        return True

    def accepts_embedded(self, event, role, actor):
        # Giving a local hypothesis a score does not grant new authority to
        # insert an implicit speaker or referent into a different clause.
        frame = self.engine.frame_contract(event["predicate"])
        return frame is not None and any(slot.name == role and slot.accepts(actor) for slot in frame.roles)

    def _solve_roles(self, frame, domains, construction, polarity, anchor):
        if "weighted-binding" in self.engine.disabled:
            return super()._solve_roles(frame, domains, construction, polarity, anchor)
        if any(i < 0 or i >= len(frame.roles) for i in domains):
            self._graded["invalid_domain_roles"] += 1
            return ()
        structural = {
            i: tuple(option for option in choices if self.role_ok(frame.roles[i], option.nominal))
            for i, choices in domains.items()
        }
        if "soft-role" in self.engine.disabled:
            structural = {i: tuple(option for option in values if frame.roles[i].accepts(option.nominal.graph))
                          for i, values in structural.items()}

        def support(index, option):
            current = option.nominal
            type_value = role_grade(frame.roles[index], current.graph)[1]
            return self.weights["role"] * type_value + self.weights["lexical"] * lexical_grade(current)

        remaining = min(80, self.budget - self.used)
        if remaining <= 0:
            self.exhausted = True
            return ()
        outcome = weighted_bind(structural, support, max_nodes=remaining, top_k=16)
        self._graded.update(binding_calls=1, binding_expansions=outcome.expansions,
                            structural_rejections=outcome.structural_rejections,
                            unvisited_frontier=outcome.frontier)
        for _ in range(outcome.expansions):
            self.tick("weighted_binding")
        if outcome.limits:
            self._graded["binding_limited"] += 1
            self._limit(anchor, outcome.limits[0], outcome.frontier,
                        frontier_upper_bound=outcome.frontier_upper_bound, omitted_count_known=False)
            if self.used >= self.budget:
                self.exhausted = True
        self.note("weighted_binding", span=anchor, predicate=frame.key, construction=construction,
                  slots={i: len(values) for i, values in structural.items()}, expansions=outcome.expansions,
                  result=len(outcome.assignments), upper_bound=outcome.frontier_upper_bound,
                  unexplored=outcome.frontier, limits=outcome.limits)
        # Preserve inherited binding order for deterministic graph role iteration.
        return tuple({i: assignment[i].nominal for i in domains} for assignment in outcome.assignments)

    def _limit(self, span, reason, discarded, **details):
        record = {"span": list(span), "route": self.route, "reason": reason,
                  "discarded": discarded, **details}
        self.pruning.append(record)
        # The original proof trace accepts a bounded list of detailed receipts.
        if len(self._graded_limits) < 160:
            self._graded_limits.append(record)

    def finish(self, frame, bindings, construction, aspect, polarity, anchor):
        if any(i < 0 or i >= len(frame.roles) for i in bindings):
            self._graded["invalid_domain_roles"] += 1
            return None
        option = super().finish(frame, bindings, construction, aspect, polarity, anchor)
        if option is None:
            return None
        opportunity = max(1, len(frame.roles))
        factors = []
        for index, role in enumerate(frame.roles):
            if index not in bindings:
                if not role.optional:
                    factors.append((role.name, "open", "MISSING", -1.0, ()))
                continue
            value = bindings[index]
            relation, grade = role_grade(role, value.graph)
            if grade or relation != "NOT_REQUIRED":
                factors.append((role.name, "role", relation, grade, value.evidence))
            factors.append((role.name, "lexical", "EVIDENCE", lexical_grade(value), value.evidence))
        factors.append(("@", "construction", construction, DEFAULT_LAYOUT_BONUS.get(construction, 0.2),
                        ("T:construction:" + construction,)))
        contribution = sum(self.weights[feature] * value / (1 if feature == "construction" else opportunity)
                           for _, feature, _, value, _ in factors)
        child = [self._aggregate(val.graph) for val in bindings.values()
                 if val.graph.get("kind") in ("event", "operator")]
        aggregate = ((contribution + sum(item[0] for item in child)) / (1 + len(child))
                     if "propagation" not in self.engine.disabled else contribution)
        identity = canonical(option.graph)
        record = {"frame": frame.key, "anchor": list(anchor), "contract_ids": frame.evidence,
                  "construction": construction, "normalizer": opportunity, "local_score": contribution,
                  "recursive_score": aggregate, "legacy_score": option.score,
                  "factors": [{"role": name, "feature": feature, "relation": relation, "value": value,
                               "weight": self.weights[feature],
                               "contribution": self.weights[feature] * value / (1 if feature == "construction" else opportunity),
                               "evidence": tuple(refs)}
                              for name, feature, relation, value, refs in factors]}
        previous = self.local_scores.get(identity)
        if previous is None or aggregate > previous["recursive_score"]:
            self.local_scores[identity] = record
            self._aggregates[identity] = (aggregate, 1)
        self._graded["scored_bindings"] += 1
        self._graded["soft_type_conflicts"] += sum(record["relation"] == "CONFLICT" for record in record["factors"])
        self.note("graded_finish", **record)
        return replace(option, score=option.score + aggregate * 2)

    def _aggregate(self, graph, key=None):
        key = canonical(graph) if key is None else key
        if key in self._aggregates:
            return self._aggregates[key]
        if graph.get("kind") == "operator":
            children = [self._aggregate(child) for child in graph.get("args", ()) if child.get("kind") != "entity"]
            if children and "propagation" not in self.engine.disabled:
                total = sum(value * weight for value, weight in children)
                count = sum(weight for _, weight in children)
                estimate = (total / max(1, count), count)
            else:
                estimate = (0.0, 0)
        else:
            # Quantification and role sharing can clone an earlier event key.
            estimate = (0.0, 0)
        self._aggregates[key] = estimate
        return estimate

    def _retention_key(self, entry):
        identity, option = entry
        grade, n = self._aggregate(option.graph, identity)
        if "graded-retention" in self.engine.disabled:
            return not option.complete, -option.score, identity
        # Clip the inherited lexical prior so length and duplicate derivation
        # frequency do not outweigh the explicit, expression-level estimate.
        scale = max(1, n)
        structure_prior = (0.18 if option.complete else 0.0) + (0 if option.uncertain else 0.12)
        quality = grade + structure_prior + 0.38 * max(-1.0, min(1.0, option.score / (scale * 25)))
        return -quality, identity

    def clause(self, lo, hi):
        visible_limit = self._beam_limit
        saved_beam = self.beam
        can_widen = "graded-retention" not in self.engine.disabled
        # Reuse the actual inherited chart and operator generators. Allow a
        # larger local proposal pool, then return the scored/diverse winners
        # to the real parent recursion. This is before global ranking.
        pool = min(256, max(visible_limit + 16, visible_limit * 3)) if can_widen else visible_limit
        self.beam = pool
        try:
            previous = self.candidate_counts["discarded"]
            known = len(self.pruning)
            options = Analysis.clause(self, lo, hi)
        finally:
            self.beam = saved_beam
        nested = sum(item["discarded"] for item in self.pruning[known:] if item["reason"] in
                     {"INHERITED_POOL_LIMIT", "GRADED_SPAN_CAPACITY"})
        inherited_drop = self.candidate_counts["discarded"] - previous - nested
        if inherited_drop > 0:
            self._limit((lo, hi), "INHERITED_POOL_LIMIT", inherited_drop, capacity=pool,
                        identities_available=False)
        if not can_widen or not options:
            if self.forest is not None and options and (lo, hi) != (0, len(self.text)):
                self.fragments.append(((lo, hi), options))
            return options
        by_key = {canonical(option.graph): option for option in options}
        ranked = tuple(sorted(by_key.items(), key=self._retention_key))
        selected = (diverse_rank(ranked, visible_limit) if "diverse-retention" not in self.engine.disabled
                    else ranked[:visible_limit])
        retained = tuple(value for _, value in selected)
        chosen_keys = {identity for identity, _ in selected}
        dropped = len(options) - len(retained)
        if dropped:
            rejected = [sha256(key.encode()).hexdigest() for key, _ in ranked if key not in chosen_keys]
            self._limit((lo, hi), "GRADED_SPAN_CAPACITY", dropped, capacity=visible_limit,
                        omitted_graph_ids=rejected, identities_available=True)
            self.candidate_counts.update(retained=-dropped, discarded=dropped)
        if self.diagnostic and (lo, hi) == (0, len(self.text)):
            for item in self.root_generations:
                item["retained"] = canonical(item["graph"]) in chosen_keys
        if self.forest is not None and retained and (lo, hi) != (0, len(self.text)):
            self.fragments.append(((lo, hi), retained))
        return retained

    def report(self):
        result = super().report()
        result["graded"] = {**dict(self._graded), "limits": self._graded_limits,
                            "weights": self.weights, "local_factors": len(self.local_scores)}
        return result


class GradedRecoveryAnalysis(GradedAnalysis):
    """Inherited B route with shared graded finish/retention and disclosed ancestry."""
    def constraint(self, lo, hi):
        yield from Analysis.constraint(self, lo, hi)
