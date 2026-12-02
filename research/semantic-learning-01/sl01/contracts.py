"""Codex, 2026-12-02. Explicit, local Mandarin semantic conversion contracts.

The contracts propose graphs during the real A/B clause search. Their outputs
pass through the inherited validator, scorer and reversible dialogue memory.
"""
from dataclasses import replace
from functools import partial

from scvc02.discourse import correction_prefix
from scvc02.engine import Candidate, Nominal, canonical, operator
from scvc02.scope import top_offsets
from scvc02.teacher import Lexeme, is_a
from solver02.construction import ConstructionAnalysis, ConstructionRecoveryAnalysis, graded_pairs
from solver02.memory import GradedSession, _resolve


PREFIX = "OA:SL01:CONTRACT:"
LEXICAL_PREFIX = "OA:SL01:LEX:"
QUESTION_TAILS = ("呢", "呀", "啊")
LOCATION_QUESTIONS = ("哪里", "哪儿")
WH_ADJUNCTS = ("现在", "目前", "如今", "此刻", "当下", "到底", "究竟", "具体")
LOCATIVE_FORMS = ("坐落在", "位于", "在")
STATE_ASPECTS = ("一直", "已经", "仍然", "早已", "还", "仍", "始终")
PLACEMENT_FORMS = ("存放在", "放在", "摆在", "搁在")
INSIDE = ("里面", "里边", "内部", "里", "内")
CONFIRMATION = ("刚确认过", "刚核实过", "我确认", "刚确认", "我刚核实", "我核实过")
PREVENTION = ("以免", "免得", "以防")
LOCATIVE_CHOICES = ("要么", "或者")
# A bounded metalinguistic suffix. No additional assertion may be consumed.
REPAIR_SUBJECTS = ("前面的地点", "此前的位置", "刚才的地点", "原先的位置", "我刚才的地点")
REPAIR_ERRORS = ("记错了", "报错了", "说错了")
PUNCT = "，；："
ENTITY_GENERIC = frozenset((None, "", "any", "entity", "unknown"))
SCOPE_CUES = ("如果", "假如", "据说", "听说", "假设", "请", "别", "不要", "不能", "未必")

# Directly reviewed everyday lexical types. These are generic lexical records,
# independent of discourse referents, questions, and evaluation data.
LEXICAL_CONTRACTS = {
    "木匣": ("container", "以木材制成的匣子"),
    "包裹": ("container", "用于容纳或包住物品的包件，限容器义"),
    "纸盒": ("container", "以纸材制成的盒子"),
    "木箱": ("container", "木制箱子"),
    "信封": ("container", "可装书信的纸套"),
    "笔筒": ("container", "存放笔的筒状容器"),
    "篮子": ("container", "容纳物品的篮状器具"),
    "塑料球": ("thing", "以塑料制成的球形物体"),
    "铅球": ("thing", "体育投掷用的重球，限实物义"),
    "卡片": ("thing", "片状实物，限实体载体义"),
    "画册": ("document", "以图画为主要内容的册子"),
    "印章": ("thing", "用于钤印的器具，限实物义"),
    "阅览室": ("location", "供阅览的房间"),
    "实验室": ("location", "进行实验的场所"),
    "病房": ("location", "医院中供病人住院的房间"),
    "客厅": ("location", "供会客或日常共同活动的室内空间"),
    "仓库": ("location", "储存物资的场所"),
}


def attach_contract_knowledge(engine):
    """Load only missing exact surface/type readings in the research registry."""
    if not getattr(engine, "new_contracts", False) or engine.disabled.intersection(
        ("sl01-contracts", "sl01-lexical")
    ):
        return
    for surface, (semantic_type, _definition) in LEXICAL_CONTRACTS.items():
        readings = engine.lexicon.get(surface, ())
        if any(item.category == "N" and is_a(item.semantic_type, semantic_type) for item in readings):
            continue
        key = LEXICAL_PREFIX + surface
        engine.lexicon[surface].append(Lexeme(surface, key, "N", semantic_type, (key,)))


def _trim(text, lo, hi):
    while lo < hi and text[lo] in PUNCT:
        lo += 1
    while lo < hi and text[hi - 1] in PUNCT:
        hi -= 1
    return lo, hi


def _clear_top(text, lo, hi):
    return (hi - lo == sum(1 for _ in top_offsets(text, lo, hi))
            and not any(mark in text[lo:hi] for mark in PUNCT)
            and not text.startswith(SCOPE_CUES, lo, hi))


def _peel_adverbs(text, lo, hi, forms):
    """Return overt suffixes of the topic span and the remaining topic."""
    peeled = []
    while True:
        token = next((form for form in forms if hi - len(form) > lo
                      and text.startswith(form, hi - len(form), hi)), None)
        if token is None or token in peeled or len(peeled) >= 3:
            return hi, tuple(reversed(peeled))
        peeled.append(token)
        hi -= len(token)


def _repair_comment(text):
    return any(text == subject + pointing for subject in REPAIR_SUBJECTS for pointing in REPAIR_ERRORS)


class ContractAnalysisMixin:
    """Research proposals that retain original source spans and type evidence."""
    def _enabled(self, name):
        return getattr(self.engine, "new_contracts", False) and not self.engine.disabled.intersection(
            ("sl01-contracts", "sl01-" + name)
        )

    def _typed_nominals(self, span, role):
        return (n for n in self.nominal(*span) if n.graph.get("kind") == "entity"
                and n.graph.get("type") not in ENTITY_GENERIC and role.accepts(n.graph))

    def _emit_located(self, frame, theme_span, location_span, anchor, family, *,
                       variable=None, cues=(), relation=None):
        left, right = frame.roles
        themes = tuple(self._typed_nominals(theme_span, left))
        if variable is not None:
            places = (Nominal({"kind": "variable", "name": variable, "type": "location"}, 5,
                              ("T:question-variable",)),)
        else:
            places = tuple(self._typed_nominals(location_span, right))
        for theme in themes:
            for place in places:
                if not self.tick("sl01_contract_binding"):
                    return
                option = self.finish(frame, {0: theme, 1: place}, "sl01-" + family, None, (), anchor)
                if option is None:
                    continue
                proof = PREFIX + family
                graph = option.graph
                if relation is not None:
                    graph = {**graph, "spatial_relation": relation}
                    base = self._aggregate(option.graph)
                    self._aggregates[canonical(graph)] = base
                self.note("sl01_contract", family=family, contract=proof, topic=theme_span,
                          complement=location_span, anchor=anchor, cues=cues, relation=relation)
                self._graded["sl01_contract_generated"] += 1
                yield replace(option, graph=graph, evidence=(*option.evidence, proof))

    def _wh(self, lo, hi):
        if not self._enabled("wh") or hi - lo < 4:
            return
        stop = hi - int(self.text[hi - 1] in QUESTION_TAILS)
        if not self.text.endswith(LOCATION_QUESTIONS, lo, stop) or not _clear_top(self.text, lo, hi):
            return
        for wh in LOCATION_QUESTIONS:
            wh_start = stop - len(wh)
            if wh_start <= lo or not self.text.startswith(wh, wh_start, stop):
                continue
            for verb in LOCATIVE_FORMS:
                verb_start = wh_start - len(verb)
                if verb_start <= lo or not self.text.startswith(verb, verb_start, wh_start):
                    continue
                if self.text[verb_start - 1] in "不没未别":
                    continue
                topic_end, cues = _peel_adverbs(self.text, lo, verb_start, WH_ADJUNCTS)
                # Keep the frozen canonical question path for unadorned forms.
                if not cues and stop == hi:
                    continue
                frame = self.engine.frame_contract("located")
                if frame is not None:
                    yield from self._emit_located(frame, (lo, topic_end), (wh_start, stop),
                                                  (verb_start, wh_start), "location-question",
                                                  variable=wh, cues=(*cues, self.text[stop:hi]))
                break

    def _location(self, lo, hi):
        if (not self._enabled("location") or hi - lo < 4 or not _clear_top(self.text, lo, hi)
                or not any(verb in self.text[lo:hi] for verb in LOCATIVE_FORMS)):
            return
        frame = self.engine.frame_contract("located")
        if frame is None:
            return
        for at in range(lo + 1, hi - 1):
            plain = next((verb for verb in LOCATIVE_FORMS if self.text.startswith(verb, at, hi)), None)
            result = next((verb for verb in PLACEMENT_FORMS if self.text.startswith(verb, at, hi)), None)
            verb = result or plain
            if verb is None:
                continue
            if self.text[at - 1] in "不没未别":
                continue
            stop = at + len(verb)
            subject_end, aspects = _peel_adverbs(self.text, lo, at, STATE_ASPECTS)
            # An unmarked placement with an omitted actor may be an imperative.
            if result and not aspects and not self.text.endswith("着", stop, hi):
                continue
            if plain and at > lo and self.text[at - 1] in "放摆搁存":
                continue
            end = hi - int(result is not None and self.text.endswith("着", stop, hi))
            inner = next((part for part in INSIDE if self.text.endswith(part, stop, end)
                          and end - len(part) > stop), None)
            if not result and not inner:
                continue
            # Explicit inside markers keep their semantic tag, while their role
            # refers to the actual container or room rather than its name+"里".
            bare = end - len(inner or "")
            yield from self._emit_located(frame, (lo, subject_end), (stop, bare), (at, stop),
                                          "position-state" if result else "place-interior",
                                          cues=(*aspects, inner) if inner else aspects,
                                          relation="inside" if inner else None)

    def _local_layouts(self, lo, hi, inherited):
        if not self.engine.disabled.intersection(("grammar", "grammar:sl01-location-question")):
            yield from self._wh(lo, hi)
        interiors = set()
        if not self.engine.disabled.intersection(("grammar", "grammar:sl01-position-state")):
            for new in self._location(lo, hi):
                if new.construction == "sl01-place-interior":
                    roles = new.graph["roles"]
                    interiors.add((canonical(roles["theme"]), roles["location"]["name"]))
                yield new
        for old in inherited:
            if interiors and self._pseudo_localizer(old, interiors):
                self.note("sl01_explicit_location_relation", prior_location=old.graph["roles"]["location"]["name"])
                continue
            yield old

    @staticmethod
    def _pseudo_localizer(option, interiors):
        if option.graph.get("predicate") != "located" or "T:localizer" not in option.evidence:
            return False
        roles = option.graph["roles"]
        topic = canonical(roles.get("theme"))
        name = roles.get("location", {}).get("name", "")
        return any(topic == prior and name in {base + suffix for suffix in INSIDE}
                   for prior, base in interiors)

    def chart(self, lo, hi):
        yield from self._local_layouts(lo, hi, super().chart(lo, hi))

    def constraint(self, lo, hi):
        yield from self._local_layouts(lo, hi, super().constraint(lo, hi))

    def _lift_discourse(self, lo, hi):
        begin = correction_prefix(self.text, lo, hi)
        cuts = [pos for pos in top_offsets(self.text, lo, hi) if self.text[pos] in PUNCT]
        if begin is not None:
            for pos in cuts:
                if begin < pos < hi - 1 and _repair_comment(self.text[pos + 1:hi]):
                    yield "locative-repair-comment", (begin, pos), ((lo, begin), (pos, hi)), True
        for marker in CONFIRMATION:
            end = lo + len(marker)
            if self.text.startswith(marker, lo, hi) and end in cuts and end + 1 < hi:
                yield "first-person-confirmation", (end + 1, hi), ((lo, end + 1),), False

    def _discourse(self, lo, hi):
        for family, operand, marks, repair in self._lift_discourse(lo, hi):
            for child in self.clause(*operand):
                if not self.tick("sl01_discourse_lift"):
                    return
                if (child.graph.get("kind") != "event" or child.graph.get("predicate") != "located"
                        or not child.complete or child.uncertain
                        or any(n.get("kind") == "variable" for n in child.graph.get("roles", {}).values())):
                    continue
                ref = PREFIX + family
                graph = operator("correction", child.graph) if repair else child.graph
                evidence = (*child.evidence, ref, *(("T:explicit-correction",) if repair else ()))
                self.justifications[canonical(graph)] = {
                    "rule": ref, "scope": "correction" if repair else "asserted-proposition",
                    "root_span": (lo, hi), "marker_spans": marks, "operand_spans": (operand,),
                    "operands": (canonical(child.graph),), "shared": (),
                }
                self.note("sl01_discourse", **self.justifications[canonical(graph)])
                self._graded["sl01_contract_generated"] += 1
                yield Candidate(graph, child.score + 2, evidence, family, True, self.route)

    def _preventive_purpose(self, lo, hi):
        if not any(marker in self.text[lo:hi] for marker in PREVENTION):
            return
        for pos in top_offsets(self.text, lo, hi):
            if pos == lo:
                continue
            marker = next((term for term in PREVENTION if self.text.startswith(term, pos, hi)), None)
            if marker is None:
                continue
            left_span = _trim(self.text, lo, pos)
            right_span = _trim(self.text, pos + len(marker), hi)
            if any(a >= b for a, b in (left_span, right_span)):
                continue
            children = []
            for span in (left_span, right_span):
                children.append(tuple(c for c in self.clause(*span)
                                      if c.graph.get("kind") in {"event", "operator"}))
            capacity = min(12, self._beam_limit)
            pairs = len(children[0]) * len(children[1])
            if pairs > capacity:
                self._limit((lo, hi), "SL01_PREVENTION_CAPACITY", pairs - capacity,
                            contract=PREFIX + "preventive-purpose", omitted_count_known=True)
            for left, right in graded_pairs(*children, self._quality, capacity):
                if not self.tick("sl01_scope_join"):
                    return
                graph = operator("purpose", left.graph, operator("negation", right.graph))
                ref = PREFIX + "preventive-purpose"
                self.justifications[canonical(graph)] = {
                    "rule": ref, "scope": "purpose", "root_span": (lo, hi),
                    "marker_spans": ((pos, pos + len(marker)),), "operand_spans": (left_span, right_span),
                    "operands": (canonical(left.graph), canonical(right.graph)), "shared": (),
                }
                self.note("sl01_scope_join", **self.justifications[canonical(graph)])
                self._graded["sl01_contract_generated"] += 1
                yield Candidate(graph, left.score + right.score + 2,
                                (*left.evidence, *right.evidence, ref, "OA:SS01:SCOPE:purpose",
                                 "T:unary-scope:negation"),
                                "preventive-purpose", left.complete and right.complete,
                                self.route, left.uncertain or right.uncertain)

    def _locative_choice(self, lo, hi):
        """Resolve one overt theme across two nonassertive location alternatives."""
        if not any(term in self.text[lo:hi] for term in LOCATIVE_CHOICES):
            return
        frame = self.engine.frame_contract("located")
        if frame is None:
            return
        cuts = [p for p in top_offsets(self.text, lo, hi) if self.text[p] == "，"]
        if len(cuts) != 1 or self.text.startswith(SCOPE_CUES, lo, hi):
            return
        cut, = cuts
        for marker in LOCATIVE_CHOICES:
            second = cut + 1 + len(marker)
            if not self.text.startswith(marker, cut + 1, hi):
                continue
            for first in top_offsets(self.text, lo, cut):
                if first == lo or not self.text.startswith(marker, first, cut):
                    continue
                starts = (first + len(marker), second)
                stops = (cut, hi)
                verbs = tuple(next((v for v in LOCATIVE_FORMS if self.text.startswith(v, a, b)), "")
                              for a, b in zip(starts, stops))
                if not all(verbs):
                    continue
                bindings = [tuple(self._emit_located(frame, (lo, first), (a + len(v), b),
                                                     (a, a + len(v)), "locative-choice-branch"))
                            for a, b, v in zip(starts, stops, verbs)]
                capacity = min(12, self._beam_limit)
                pairs = len(bindings[0]) * len(bindings[1])
                if pairs > capacity:
                    self._limit((lo, hi), "SL01_LOCATIVE_CHOICE_CAPACITY", pairs - capacity,
                                contract=PREFIX + "locative-choice", omitted_count_known=True)
                for left, right in graded_pairs(*bindings, self._quality, capacity):
                    if not self.tick("sl01_scope_join"):
                        return
                    lr, rr = left.graph["roles"], right.graph["roles"]
                    if lr["theme"] != rr["theme"] or lr["location"] == rr["location"]:
                        continue
                    graph = operator("or", left.graph, right.graph)
                    ref = PREFIX + "locative-choice"
                    self.justifications[canonical(graph)] = {
                        "rule": ref, "scope": "or", "root_span": (lo, hi),
                        "marker_spans": ((first, starts[0]), (cut + 1, second)),
                        "operand_spans": tuple(zip(starts, stops)),
                        "operands": (canonical(left.graph), canonical(right.graph)),
                        "shared": (("theme", (lo, first)),),
                    }
                    self.note("sl01_scope_join", **self.justifications[canonical(graph)])
                    self._graded["sl01_contract_generated"] += 1
                    yield Candidate(graph, left.score + right.score + 2,
                                    (*left.evidence, *right.evidence, ref, "OA:SS01:SCOPE:or"),
                                    "locative-choice", left.complete and right.complete,
                                    self.route, left.uncertain or right.uncertain)

    def paired(self, lo, hi):
        if self.engine.use_recursion and "scope" not in self.engine.disabled:
            if self._enabled("discourse") and (self.text.startswith((*CONFIRMATION, "更正", "不对", "我刚才说错了",
                                                                     "准确地说", "纠正一下", "更正一下"), lo, hi)):
                yield from self._discourse(lo, hi)
            if self._enabled("purpose"):
                yield from self._preventive_purpose(lo, hi)
            if self._enabled("choice"):
                yield from self._locative_choice(lo, hi)
        yield from super().paired(lo, hi)


class ContractChart(ContractAnalysisMixin, ConstructionAnalysis):
    pass


class ContractRecovery(ContractAnalysisMixin, ConstructionRecoveryAnalysis):
    pass


class ContractSession(GradedSession):
    """Keep disjunctive location premises available without asserting either arm."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._location_choices = {}

    def _turn(self, record, trace):
        result = super()._turn(record, trace)
        rows, _ = self._candidates(result)
        observed = []
        for row in rows:
            ref = PREFIX + "locative-choice"
            graph = row["graph"]
            if graph.get("operator") == "or" and ref in row["evidence"]:
                left, right = (child["roles"] for child in graph["args"])
                observed.append({"theme": left["theme"], "places": (left["location"], right["location"]),
                                 "turn": record.identity, "candidate": row["candidate_id"], "contract": ref})
        if observed:
            self._location_choices[record.identity] = observed
            result["trace"]["memory"]["uncommitted_location_choices"] = observed
        return result

    def _change_activation(self, identity, *, active):
        if identity not in {item.identity for item in self._history} or (identity not in self._retracted) == active:
            return super()._change_activation(identity, active=active)
        previous = self._location_choices
        self._location_choices = {}
        try:
            return super()._change_activation(identity, active=active)
        except Exception:
            self._location_choices = previous
            raise

    def _query_worlds(self, rows, surface):
        answer = super()._query_worlds(rows, surface)
        if answer["value"] is None or not self._location_choices:
            return answer
        by_choices = {world.choices: world for world in self.worlds}
        relevant = {}
        for observation in answer["hypotheses"]:
            if answer["value"] not in observation["values"] or observation["reason"] != "END":
                continue
            world = by_choices[observation["world"]]
            support = observation["support"]
            path = {support[0]["subject"], *(link["value"] for link in support)}
            for turn, alternatives in self._location_choices.items():
                for alternative in alternatives:
                    anchor, _ = _resolve(world, alternative["theme"], accepted_reference=True)
                    if anchor is not None and anchor.identity in path and not any(
                        claim.subject == anchor.identity and claim.relation == "location" and not claim.time
                        and claim.polarity == "positive" and claim.turn > turn for claim in world.claims
                    ):
                        relevant[(turn, alternative["candidate"])] = alternative
        if relevant:
            answer.update(status="UNKNOWN", value=None, alternatives=[],
                          unresolved_location_choices=list(relevant.values()))
        return answer


def configure_contracts(engine, *, chart=ContractChart, recovery=ContractRecovery):
    """Activate reviewed contracts in an explicitly opted-in graded engine."""
    engine.new_contracts = True
    engine.analysis_type = chart
    engine.recovery_type = recovery
    attach_contract_knowledge(engine)
    if not engine.disabled.intersection(("sl01-contracts", "sl01-choice", "graded-memory")):
        engine.session = partial(ContractSession, engine)


def attach(engine):
    """Compose reviewed contracts with the live sparse learning machinery."""
    from .live import LearnMixin

    class LearningChart(LearnMixin, ContractChart):
        pass

    class LearningRecovery(LearnMixin, ContractRecovery):
        pass

    configure_contracts(engine, chart=LearningChart, recovery=LearningRecovery)
