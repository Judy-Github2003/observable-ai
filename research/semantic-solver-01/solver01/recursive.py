"""Codex, 2026-12-02. Recursive operator and typed discourse composition."""
from dataclasses import dataclass
from itertools import product

from scvc02.composition import bind_slot, control_subject, open_slots
from scvc02.engine import Candidate, Nominal, canonical, operator
from scvc02.scope import ScopeProposal, proposals, top_offsets

from .constraints import Constraint, solve
from .native_frames import NATIVE_PIVOTAL

BASE = "OA:SS01:SCOPE:"
SUBJECT = frozenset(("agent", "actor", "holder", "experiencer", "mover", "speaker"))
OBJECT = frozenset(("theme", "item", "asset", "patient"))
SAFE_SHARING_OPS = frozenset(("sequence", "temporal_order", "and"))


@dataclass(frozen=True, slots=True)
class Correlative:
    name: str
    head: str
    tails: tuple[str, ...]
    operation: str
    source_key: str


CORRELATIVES = (
    Correlative("trigger", "一旦", ("那么", "就", "便", "则"), "conditional", "condition"),
    Correlative("condition-hypothetical", "倘然", ("那么", "就", "便"), "conditional", "condition"),
    Correlative("concessive-invariance", "不论", ("仍然", "仍旧", "也"), "concession", "contrast"),
)


def _trim(text, lo, hi):
    while lo < hi and text[lo] in "，；：":
        lo += 1
    while lo < hi and text[hi - 1] in "，；：":
        hi -= 1
    return lo, hi


def additional_scopes(text, lo, hi):
    for family in CORRELATIVES:
        if not text.startswith(family.head, lo, hi):
            continue
        head_end = lo + len(family.head)
        offsets = tuple(top_offsets(text, head_end + 1, hi))
        pause = next((i for i in offsets if text[i] == "，"), None)
        if pause is not None:
            left = _trim(text, head_end, pause)
            right = _trim(text, pause + 1, hi)
            if left[0] < left[1] and right[0] < right[1]:
                for point in offsets:
                    if point < right[0]:
                        continue
                    tail = next((cue for cue in family.tails if text.startswith(cue, point, hi)), None)
                    if tail is None:
                        continue
                    if point == right[0]:
                        right = _trim(text, point + len(tail), hi)
                    if right[0] < right[1]:
                        yield ScopeProposal(family.operation, left, right, family.source_key,
                                            BASE + family.name, False, 3,
                                            ((lo, head_end), (pause, pause + 1)))
                    break
            continue
        for point in offsets:
            for cue in family.tails:
                if not text.startswith(cue, point, hi):
                    continue
                left = _trim(text, head_end, point)
                right = _trim(text, point + len(cue), hi)
                if left[0] < left[1] and right[0] < right[1]:
                    yield ScopeProposal(family.operation, left, right, family.source_key,
                                        BASE + family.name, False, 3,
                                        ((lo, head_end), (point, point + len(cue))))


def earlier_event(node):
    if node.get("kind") == "event" and not node.get("missing_roles"):
        return node
    if node.get("operator") in {"sequence", "temporal_order"} and node.get("args"):
        return earlier_event(node["args"][-1])
    return None


def share_arguments(left, right, accepts, budget, propagate=True):
    left_event = earlier_event(left)
    holes = open_slots(right)
    if left_event is None or not holes or len(holes) > 3:
        return None, (), None
    domains = {}
    for hole in holes:
        origin = right
        for index in hole.path:
            origin = origin["args"][index]
        role_family = SUBJECT if hole.role in SUBJECT else OBJECT if hole.role in OBJECT else ()
        options = {}
        for role, node in left_event["roles"].items():
            if (role in role_family and node.get("kind") == "entity"
                    and node.get("type") not in {"entity", "unknown", None}
                    and accepts(origin, hole.role, node)):
                options.setdefault(canonical(node), (role, node))
        domains[(hole.path, hole.role)] = tuple(options.values())
    constraints = [Constraint("shared_role_stable_identity", (a, b), lambda x, y: x[1] == y[1])
                   for a, b in zip(domains, tuple(domains)[1:]) if a[1] == b[1]]
    result = solve(domains, constraints, max_nodes=budget, max_checks=budget * 32,
                   max_solutions=2, trace=True, propagate=propagate)
    if not result.exhaustive or len(result.solutions) != 1:
        return None, (), result
    bound = right
    records = []
    for hole in holes:
        role, entity = result.solutions[0][(hole.path, hole.role)]
        revised = bind_slot(bound, hole, entity)
        if revised is None:
            return None, (), result
        records.append({"slot": hole.role, "path": list(hole.path), "antecedent_role": role,
                        "identity": canonical(entity)})
        bound = revised
    return bound, tuple(records), result


class RecursiveScopes:
    """Compose objects returned by child searches and retain exact marker spans."""
    def pre(self, lo, end):
        options = super().pre(lo, end)
        if not self.engine.use_recursion:
            return options
        for boundary, effects in tuple(options):
            for cue in ("便", "则", "仍旧"):
                if boundary - len(cue) > lo and self.text[boundary - len(cue):boundary] == cue:
                    options.append((boundary - len(cue), ("adverb:就", *effects)))
        return options

    def complements(self, lo, hi):
        yield from super().complements(lo, hi)
        if not self.engine.use_recursion:
            return
        for start, end, frame in self.frame_anchors(lo, hi):
            if frame.key not in NATIVE_PIVOTAL or not lo < start < end < hi:
                continue
            for left, polarity in self.pre(lo, start):
                for pivot in range(end + 1, hi):
                    if not self.tick("native_pivotal_span"):
                        return
                    for speaker, recipient in product(self.nominal(lo, left), self.nominal(end, pivot)):
                        if (not speaker.certain or not recipient.certain
                                or not frame.roles[0].accepts(speaker.graph)
                                or not frame.roles[1].accepts(recipient.graph)):
                            continue
                        for clause in self.local_control_complement(pivot, hi):
                            action = control_subject(clause.graph, recipient.graph, self.accepts_embedded)
                            if action is None or clause.uncertain:
                                continue
                            witness = BASE + "pivotal-controller:" + frame.key
                            value = Nominal(action, clause.score, (*clause.evidence, witness))
                            candidate = self.finish(frame, {0: speaker, 1: recipient, 2: value},
                                                    "pivotal", None, polarity, (start, end))
                            if candidate:
                                self.note("native_pivotal", spans=((lo, left), (end, pivot), (pivot, hi)),
                                          role="recipient", frame=frame.key, evidence=witness)
                                yield candidate

    def local_control_complement(self, lo, hi):
        if not self.context.get("subjects"):
            return self.clause(lo, hi)
        # The overt controller binds the embedded subject locally. A separate
        # cache prevents an outer subject from pre-filling that embedded slot.
        remaining = self.budget - self.used
        if remaining <= 0:
            self.exhausted = True
            return ()
        context = {key: value for key, value in self.context.items() if key != "subjects"}
        child = type(self)(self.engine, self.text, self.route, remaining, context,
                           self.verbose, self.beam, self.diagnostic, forest=self.forest)
        result = child.clause(lo, hi)
        self.used += child.used
        self.operations.update({key: self.operations[key] + value for key, value in child.operations.items()})
        self.csp.update(child.csp)
        self.exhausted |= child.exhausted
        self.pruning.extend(child.pruning)
        self.fragments.extend(child.fragments)
        self.note("local_controller_scope", span=(lo, hi), used=child.used,
                  suppressed="outer_dialogue_subject", operations=child.report())
        return result

    def paired(self, lo, hi):
        if not self.engine.use_recursion or "scope-constraints" in self.engine.disabled:
            yield from super().paired(lo, hi)
            return
        drafts = (*proposals(self.text, lo, hi), *additional_scopes(self.text, lo, hi))
        if not drafts:
            yield from super().paired(lo, hi)
            return
        for draft in drafts:
            if not self.tick("recursive_scope_proposal"):
                return
            surface_order = sorted((draft.left, draft.right))
            if surface_order[0][1] > surface_order[1][0]:
                self.note("scope_rejected", rule=draft.contract_id, reason="overlapping_operands")
                continue
            marked = tuple((a, b) for a, b in draft.marker_spans if lo <= a < b <= hi)
            if len(marked) != len(draft.marker_spans) or not marked:
                self.note("scope_rejected", rule=draft.contract_id, reason="unattested_operator")
                continue
            if any(a < d and c < b for a, b in marked for c, d in surface_order):
                self.note("scope_rejected", rule=draft.contract_id, reason="marker_inside_operand")
                continue
            for left, right in product(self.clause(*draft.left), self.clause(*draft.right)):
                if not self.tick("recursive_scope_join"):
                    return
                if any(item.graph.get("kind") not in {"event", "operator"} for item in (left, right)):
                    continue
                graph, filled = right.graph, right.complete
                refs = (draft.contract_id, BASE + draft.operator,
                        *self.engine.source_support("discourse", draft.source_key))
                links = ()
                if (draft.operator in SAFE_SHARING_OPS and draft.left[0] < draft.right[0]
                        and left.complete and not left.uncertain and not right.complete and not right.uncertain):
                    proposal, links, outcome = share_arguments(
                        left.graph, right.graph, self.accepts_embedded,
                        max(1, min(64, self.budget - self.used)),
                        propagate="type-propagation" not in self.engine.disabled)
                    if outcome is not None:
                        # Multiple witnessed solutions establish ambiguity even if
                        # further branches were left after the witness limit.
                        if not outcome.exhaustive:
                            self.exhausted = True
                        self.csp.update(shared_searches=1, csp_nodes=outcome.visited_nodes,
                                        csp_checks=outcome.checks)
                        self.note("discourse_search", span=[lo, hi], status=outcome.status,
                                  steps=outcome.trace, witnesses=links)
                    if proposal is not None:
                        graph, filled = proposal, True
                        refs += tuple(BASE + "licensed-shared-role:" + link["slot"] for link in links)
                composed = operator(draft.operator, left.graph, graph)
                self.justifications[canonical(composed)] = {
                    "rule": draft.contract_id, "scope": draft.operator, "root_span": [lo, hi],
                    "marker_spans": marked, "operand_spans": (draft.left, draft.right),
                    "operands": (canonical(left.graph), canonical(right.graph)), "shared": links,
                }
                self.note("composed_scope", **self.justifications[canonical(composed)])
                yield Candidate(composed, left.score + right.score + draft.strength,
                                (*left.evidence, *right.evidence, *refs), draft.operator,
                                left.complete and filled, self.route, left.uncertain or right.uncertain)
