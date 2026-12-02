"""Codex, 2026-12-02. Evidence-bearing Mandarin constructions for live SCVC02 charts."""
from dataclasses import dataclass, replace
from heapq import heappop, heappush

from scvc02.engine import Analysis, Candidate, canonical, operator
from scvc02.composition import bind_slot, open_slots
from scvc02.scope import top_offsets
from scvc02.teacher import Frame, Role
from solver01.constraints import RoleChoice
from solver01.recursive import share_arguments

from .search import GradedAnalysis


PREFIX = "OA:SS02:CONSTRUCTION:"
FRAME_PREFIX = "OA:SS02:FRAME:"
PUNCT = "，；："
ADDITIVE_HEADS = ("不仅", "不但", "不光")
TRANSFER_RELAY = ("转给", "转交给")


@dataclass(frozen=True, slots=True)
class ScopeDraft:
    contract: str
    operation: str
    operands: tuple
    markers: tuple
    reject_first: bool = False
    allow_sharing: bool = False
    require_relay: bool = False


def _trim(text, lo, hi):
    while lo < hi and text[lo] in PUNCT:
        lo += 1
    while lo < hi and text[hi - 1] in PUNCT:
        hi -= 1
    return lo, hi


def scope_drafts(text, lo, hi):
    """Open local structure by attested markers, always outside quotation."""
    offsets = set(top_offsets(text, lo, hi))
    if hi - lo < 5 or not offsets:
        return ()
    drafts = {}
    additive = tuple((point, head) for point in sorted(offsets)
                     for head in ADDITIVE_HEADS if text.startswith(head, point, hi))
    for point in sorted(offsets):
        if point <= lo:
            continue
        cue = next((s for s in ("不久之后", "过一会儿", "再后来", "紧接着", "接下来", "后来")
                    if text.startswith(s, point, hi)), None)
        operation = None
        if cue and text[point - 1] in PUNCT:
            operation = ScopeDraft("later-sequence", "sequence",
                                   (_trim(text, lo, point), _trim(text, point + len(cue), hi)),
                                   ((point, point + len(cue)),), allow_sharing=True)
        elif text[point] in "，；":
            if any(text.startswith(marker, i, hi) for i in offsets if i > point for marker in TRANSFER_RELAY):
                operation = ScopeDraft("relay-adjacency", "sequence",
                                       (_trim(text, lo, point), _trim(text, point + 1, hi)),
                                       ((point, point + 1),), require_relay=True)
        elif text.startswith("而是", point, hi) and text.startswith("不是", lo, point):
            operation = ScopeDraft("explicit-rectification", "contrast",
                                   (_trim(text, lo + 2, point), _trim(text, point + 2, hi)),
                                   ((lo, lo + 2), (point, point + 2)), reject_first=True)
        elif additive:
            tail = next((s for s in ("而且", "并且", "还") if text.startswith(s, point, hi)), None)
            head = next(((i, w) for i, w in additive if i + len(w) < point), None)
            if head and tail and text[point - 1] in PUNCT:
                start, opening = head
                left = lo + len(opening) if start == lo else lo
                markers = ((point, point + len(tail)),)
                if start == lo:
                    markers = ((start, start + len(opening)), *markers)
                operation = ScopeDraft("correlative-additive", "and",
                                       (_trim(text, left, point), _trim(text, point + len(tail), hi)),
                                       markers, allow_sharing=True)
        if operation and all(a < b for a, b in operation.operands):
            drafts[(operation.contract, operation.operands)] = operation
    return tuple(drafts.values())


def attach_knowledge(engine):
    """Extend each research engine's private registry. Frozen objects stay intact."""
    if "new-construction" in engine.disabled:
        return
    see = Frame("see-event", ("看见", "看到", "目睹"),
                (Role("experiencer", ("person", "animal")), Role("content", ("event", "proposition"))),
                (FRAME_PREFIX + "perception-of-event",))
    hold = Frame("hold-in-hand", ("拿着", "手持", "握着"),
                 (Role("agent", ("person",)), Role("theme", ("thing",))),
                 (FRAME_PREFIX + "maintained-manual-holding",))
    for frame in (see, hold):
        engine.frames_by_key[frame.key] = frame
        for form in frame.forms:
            engine.frames[form].append(frame)
    transfer = engine.frames_by_key.get("give")
    if transfer is not None:
        relay = replace(transfer, forms=TRANSFER_RELAY, evidence=(*transfer.evidence, FRAME_PREFIX + "relay-transfer"))
        engine.frames_by_key[transfer.key] = replace(transfer, forms=(*transfer.forms, *TRANSFER_RELAY))
        for form in relay.forms:
            engine.frames[form].append(relay)


def graded_pairs(left, right, quality, limit=24):
    """Best-first join of two score-ordered child beams without a Cartesian sort."""
    if not left or not right:
        return
    lhs = sorted(left, key=quality, reverse=True)
    rhs = sorted(right, key=quality, reverse=True)
    todo = [(-quality(lhs[0]) - quality(rhs[0]), 0, 0)]
    seen = {(0, 0)}
    for _ in range(limit):
        if not todo:
            return
        _, a, b = heappop(todo)
        yield lhs[a], rhs[b]
        for i, j in ((a + 1, b), (a, b + 1)):
            if i < len(lhs) and j < len(rhs) and (i, j) not in seen:
                seen.add((i, j))
                heappush(todo, (-quality(lhs[i]) - quality(rhs[j]), i, j))


class ConstructionAnalysis(GradedAnalysis):
    """Compose new surface families from the same child ASTs and source contracts."""
    def pre(self, lo, end):
        options = super().pre(lo, end)
        if "new-construction" in self.engine.disabled:
            return options
        for boundary, effects in tuple(options):
            for cue in ADDITIVE_HEADS:
                start = boundary - len(cue)
                if start > lo and self.text[start:boundary] == cue:
                    options.append((start, ("adverb:就", *effects)))
        return options

    def _quality(self, candidate):
        grade, opportunities = self._aggregate(candidate.graph)
        return grade + max(-0.4, min(0.4, candidate.score / max(20, opportunities * 20)))

    def _open_transfer_layouts(self, lo, hi):
        """Typed dative and disposal fragments, with an explicit open role."""
        if "new-construction" in self.engine.disabled:
            return
        if not any(cue in self.text[lo:hi] for cue in (*TRANSFER_RELAY, "把")):
            return
        for start, end, frame in self.frame_anchors(lo, hi):
            if tuple(slot.name for slot in frame.roles) != ("agent", "theme", "recipient"):
                continue
            if self.text.startswith("把", lo, start):
                kind, left_lo, left_role = "ellipsis-disposal", lo + 1, 1
            elif self.text[start:end] in TRANSFER_RELAY:
                kind, left_lo, left_role = "relay-dative", lo, 0
            else:
                continue
            for left_end, polarity in self.pre(left_lo, start):
                for right_lo, final, aspect in self.post(end, hi):
                    prefix = self.nominal(left_lo, left_end)
                    suffix = self.nominal(right_lo, final)
                    if not prefix or not suffix:
                        continue
                    domains = {
                        left_role: tuple(RoleChoice(item, (left_lo, left_end)) for item in prefix),
                        2: tuple(RoleChoice(item, (right_lo, final)) for item in suffix),
                    }
                    for binding in self._solve_roles(frame, domains, kind, polarity, (start, end)):
                        outcome = self.finish(frame, binding, kind, aspect, polarity, (start, end))
                        if outcome is not None:
                            self._graded["new_layout_generated"] += 1
                            yield replace(outcome, evidence=(*outcome.evidence, PREFIX + kind))

    def chart(self, lo, hi):
        yield from self._open_transfer_layouts(lo, hi)
        yield from super().chart(lo, hi)

    def constraint(self, lo, hi):
        yield from self._open_transfer_layouts(lo, hi)
        yield from super().constraint(lo, hi)

    def _relay(self, left, right):
        """The preceding recipient licenses only an overt matching relay actor."""
        if left.get("kind") != "event" or right.get("kind") != "event":
            return None
        if left.get("predicate") not in {"give", "gift"} or right.get("predicate") != "give":
            return None
        lhs = left.get("roles", {})
        rhs = right.get("roles", {})
        actor, recipient = rhs.get("agent"), lhs.get("recipient")
        if not actor or not recipient or canonical(actor) != canonical(recipient):
            return None
        if not lhs.get("theme"):
            return None
        missing = open_slots(right)
        if {slot.role for slot in missing} != {"theme"}:
            return None
        hole, = missing
        if not self.accepts_embedded(right, hole.role, lhs["theme"]):
            return None
        bound = bind_slot(right, hole, lhs["theme"])
        return bound, ({"antecedent": "theme", "slot": hole.role, "identity": canonical(lhs["theme"])},)

    def paired(self, lo, hi):
        if "new-construction" in self.engine.disabled or not self.engine.use_recursion:
            yield from super().paired(lo, hi)
            return
        drafts = scope_drafts(self.text, lo, hi)
        for draft in drafts:
            if not self.tick("construction_agenda"):
                return
            left, right = (self.clause(*span) for span in draft.operands)
            capacity = min(24, self._beam_limit)
            possible = len(left) * len(right)
            if possible > capacity:
                self._limit((lo, hi), "CONSTRUCTION_JOIN_CAPACITY", possible - capacity,
                            contract=PREFIX + draft.contract, omitted_count_known=True)
            for antecedent, continuation in graded_pairs(left, right, self._quality, capacity):
                if not self.tick("graded_scope_join"):
                    return
                if antecedent.graph.get("kind") not in {"event", "operator"} or continuation.graph.get("kind") not in {"event", "operator"}:
                    continue
                links = ()
                right_graph, complete = continuation.graph, continuation.complete
                if draft.require_relay:
                    if FRAME_PREFIX + "relay-transfer" not in continuation.evidence:
                        continue
                    relay = self._relay(antecedent.graph, continuation.graph)
                    if relay is None or antecedent.uncertain or continuation.uncertain:
                        continue
                    right_graph, links = relay
                    complete = True
                elif (draft.allow_sharing and antecedent.complete and not antecedent.uncertain
                      and not continuation.complete and not continuation.uncertain):
                    result, links, receipt = share_arguments(
                        antecedent.graph, continuation.graph, self.accepts_embedded,
                        max(1, min(32, self.budget - self.used)),
                    )
                    if receipt is not None:
                        self.csp.update(shared_searches=1, csp_nodes=receipt.visited_nodes,
                                        csp_checks=receipt.checks)
                        if not receipt.exhaustive:
                            self._limit((lo, hi), "GRADED_SCOPE_SHARED_ROLE_LIMIT", 0,
                                        omitted_count_known=False, contract=PREFIX + draft.contract)
                    if result is not None:
                        right_graph, complete = result, not open_slots(result)
                lhs = (operator("negation", antecedent.graph) if draft.reject_first
                       else antecedent.graph)
                graph = operator(draft.operation, lhs, right_graph)
                supports = (PREFIX + draft.contract, "OA:SS01:SCOPE:" + draft.operation)
                if draft.reject_first:
                    supports += ("T:unary-scope:negation",)
                if links:
                    supports += (PREFIX + "role-sharing",)
                lhs_score, lhs_n = self._aggregate(antecedent.graph)
                rhs_score, rhs_n = self._aggregate(continuation.graph)
                score = (lhs_score * lhs_n + rhs_score * rhs_n) / max(1, lhs_n + rhs_n)
                key = canonical(graph)
                if "propagation" not in self.engine.disabled:
                    self._aggregates[key] = (score + min(0.12, .06 * len(links)), max(1, lhs_n + rhs_n))
                self.justifications[key] = {
                    "rule": PREFIX + draft.contract, "scope": draft.operation, "root_span": [lo, hi],
                    "marker_spans": draft.markers, "operand_spans": draft.operands,
                    "operands": (canonical(antecedent.graph), canonical(continuation.graph)), "shared": links,
                }
                self.note("graded_scope_join", **self.justifications[key], child_scores=[lhs_score, rhs_score],
                          propagated_score=self._aggregate(graph, key)[0])
                self._graded["new_scope_generated"] += 1
                yield Candidate(graph, antecedent.score + continuation.score + 2 + score,
                                (*antecedent.evidence, *continuation.evidence, *supports), draft.operation,
                                antecedent.complete and complete, self.route,
                                antecedent.uncertain or continuation.uncertain)
        yield from super().paired(lo, hi)


class ConstructionRecoveryAnalysis(ConstructionAnalysis):
    def constraint(self, lo, hi):
        yield from self._open_transfer_layouts(lo, hi)
        yield from Analysis.constraint(self, lo, hi)
