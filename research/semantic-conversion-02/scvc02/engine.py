"""Codex, 2026-12-02: extend SCV2 search with explicit scope and stage diagnosis."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import product
import json
import re
from time import perf_counter

from .composition import (content_index, control_subject, controlled_content, has_free_query,
                          open_slots, prefix_scopes, quantified_graphs, suffix_scopes)
from .discourse import correction_prefix, document_spans, plan_location_correction, share_sequence
from .inference import Deriver, Presentation
from .source_lexical import contextual_weight
from .teacher import FRAMES, LEXEMES, NEW_FRAMES, NEW_SENSES, is_a


QUESTION = ("什么", "哪里", "哪儿", "谁", "多少")
NEGATION = ("并没有", "没有", "并不", "未曾", "没", "不", "未")
MODALS = (
    ("不一定", "uncertain"), ("有可能", "possible"), ("可能", "possible"),
    ("也许", "possible"), ("必须", "necessary"), ("一定", "necessary"),
)
CLASSIFIERS = ("个", "本", "张", "只", "件", "条", "位", "份", "台", "杯", "辆", "块", "颗", "支")
NUMBER = dict(zip("零一二两三四五六七八九十", (0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
PERSON = re.compile(r"(?:小[李王张赵刘陈林周孙吴郑何罗高]|[张王李赵刘陈杨黄孙周吴郑何徐郭林高罗梁宋唐谢许][\u4e00-\u9fff]{1,2})$")
TITLE = re.compile(r"[张王李赵刘陈杨黄孙周吴郑何徐郭林高罗梁宋唐谢许](?:老师|医生|教授|同学|先生|女士|师傅)$")
PROFILE = "mandarin"
MAX_LENGTH = 192
MAX_DOCUMENT_SEGMENTS = 32
SPAN_TRANSLATION = str.maketrans(",?‘’「」", "，？“”“”")
MODIFIER_FORMS = {"很", "特别", "非常", "最", "更", "比较", "太"}
SEQUENCERS = ("已经", "正在", "仍然", "马上", "才", "就", "又", "也", "正", "在")
ANIMATE = {"person", "human", "animal", "animate", "organization"}


def canonical(graph):
    return json.dumps(graph, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def operator(name, *args):
    return {"kind": "operator", "operator": name, "args": list(args)}


def number(text):
    if text.isascii() and text.isdigit() and len(text) <= 8:
        return int(text)
    if text in NUMBER:
        return NUMBER[text]
    if len(text) <= 3 and text.count("十") == 1:
        left, right = text.split("十")
        if (not left or left in NUMBER and NUMBER[left] < 10) and (not right or right in NUMBER and NUMBER[right] < 10):
            return NUMBER.get(left, 1) * 10 + NUMBER.get(right, 0)
    return None


def entity(name, typ, modifiers=(), quantity=None, determiner=None):
    return {"kind": "entity", "name": name, "type": typ, "modifiers": list(modifiers),
            "quantity": quantity, "determiner": determiner}


@dataclass(frozen=True)
class Nominal:
    graph: dict
    score: int
    evidence: tuple
    certain: bool = True


@dataclass(frozen=True)
class Candidate:
    graph: dict
    score: int
    evidence: tuple
    construction: str
    complete: bool
    route: str
    uncertain: bool = False


@dataclass(frozen=True)
class Layout:
    key: str
    before: tuple
    after: tuple
    minimum_roles: int = 1
    maximum_roles: int = 8


# Integers name slots of the predicate's own signature. Strings are lexical daughters.
LAYOUTS = (
    Layout("active", (0,), (), 1, 1),
    Layout("active", (0,), (1,), 2),
    Layout("active", (0,), (1, 2), 3),
    Layout("double-object", (0,), (2, 1), 3),
    Layout("double-object", (0,), (1, "给", 2), 3),
    Layout("dative", (0, "给", 2), (1,), 3),
    Layout("disposal", (0, "把", 1), (), 2),
    Layout("disposal", (0, "把", 1), (2,), 3),
    Layout("disposal", (0, "把", 1), ("给", 2), 3),
    Layout("passive", (1, "被", 0), (), 2),
    Layout("passive", (1, "被", 0), (2,), 3),
    Layout("topic", (1, "，", 0), (), 2),
    Layout("topic", (1, "，", 0), (2,), 3),
    Layout("topic-question", (1, 0), (), 2),
    Layout("ellipsis", (), (1,), 2),
    Layout("ellipsis-recipient", (), (2,), 3),
    Layout("ellipsis", (), (), 1, 1),
)
HARD_ALTERNATIONS = {"disposal", "passive", "topic", "source-disposal"}


class Engine:
    """An immutable knowledge overlay. Sessions own their state."""
    def __init__(self, source_path=None, disabled=(), overlay=None, *, source_mode="proposal",
                 context_overlay=None, lexical_prefetch=False):
        if source_mode not in {"off", "support", "proposal"}:
            raise ValueError("source_mode must be off, support or proposal")
        self.source_mode = source_mode
        self.lexical_prefetch = lexical_prefetch
        self.analysis_factory = Analysis
        self.disabled = frozenset(disabled)
        self.lexicon = defaultdict(list)
        self.frames = defaultdict(list)
        self.frames_by_key = {}
        if "teacher" not in self.disabled:
            for item in LEXEMES:
                if "teacher-expansion" in self.disabled and item in NEW_SENSES:
                    continue
                self.lexicon[item.surface].append(item)
            for frame in FRAMES:
                if "teacher-expansion" in self.disabled and frame in NEW_FRAMES:
                    continue
                self.frames_by_key[frame.key] = frame
                for form in frame.forms:
                    self.frames[form].append(frame)
        self.max_lexeme = max((len(key) for key in self.lexicon), default=1)
        self.sources = None
        self.frame_source_forms = frozenset()
        self.source_layouts = ()
        self._context_forms = ()
        if (source_path is not None or overlay is not None or context_overlay is not None) and "sources" not in self.disabled:
            from .sources import SourceContracts
            self.sources = SourceContracts(source_path, disabled=disabled, overlay=overlay,
                                           context_overlay=context_overlay)
            self._context_forms = self.sources.context_forms()
            if source_mode == "proposal" and self.sources.overlay is not None:
                from .source_frames import FRAME_FORMS
                from .source_layouts import licensed_disposals
                self.frame_source_forms = FRAME_FORMS
                if "source-layouts" not in self.disabled:
                    self.source_layouts = licensed_disposals(self.sources, source_mode)

    @lru_cache(maxsize=16384)
    def source_lexemes(self, surface):
        return tuple(self.sources.lexemes(surface)) if self.sources else ()

    @lru_cache(maxsize=4096)
    def source_support(self, kind, key):
        if kind == "valency" and self.source_mode == "off":
            return ()
        return tuple(self.sources.support(kind, key)) if self.sources else ()

    @lru_cache(maxsize=4096)
    def source_frames(self, surface):
        if surface not in self.frame_source_forms:
            return ()
        from .source_frames import infer_frames
        return infer_frames(self.sources, surface)

    @lru_cache(maxsize=256)
    def frame_contract(self, identity):
        if identity in self.frames_by_key:
            return self.frames_by_key[identity]
        return next((frame for surface in sorted(self.frame_source_forms)
                     for frame in self.source_frames(surface) if frame.key == identity), None)

    def lexical_views(self, text):
        selected = []
        for form in self._context_forms:
            for match in re.finditer(re.escape(form), text):
                view = self.sources.contextual_senses(text, *match.span())
                if view["candidates"]:
                    selected.append({"span": match.span(), **view})
        return selected

    def parse(self, text, route="joint", budget=2048, context=None, trace=False,
              *, beam=16, display=12, diagnostic=False):
        if route not in {"a", "b", "joint"}:
            raise ValueError("route must be a, b or joint")
        if not 0 < budget <= 32768:
            raise ValueError("budget must be between 1 and 32768")
        if not 1 <= beam <= 256 or not 1 <= display <= 256:
            raise ValueError("beam and display must be between 1 and 256")
        started = perf_counter()
        offsets = tuple(i for i, char in enumerate(text) if not char.isspace())
        text = "".join(text[i] for i in offsets).translate(SPAN_TRANSLATION)
        if len(text) > MAX_LENGTH:
            if "document-chunks" not in self.disabled:
                return self.parse_document(text, offsets, route, budget, context, trace, beam, display, diagnostic)
            return {"status": "PARTIAL", "graph": None, "candidates": [], "bindings": {},
                    "trace": {"reason": "length_budget", "maximum": MAX_LENGTH}}
        interrogative = text.endswith("？") or text.rstrip("。！").endswith(("吗", "么"))
        text = text.rstrip("。！？!")
        if text.endswith(("吗", "么")) and not text.endswith("什么"):
            text = text[:-1]
        # Joint arms get disjoint budget shares; independent arms get the same total budget.
        routes = ("a", "b") if route == "joint" else (route,)
        works = [self.analysis_factory(self, text, arm, max(1, budget // len(routes)), context or {},
                                       trace, beam, diagnostic)
                 for arm in routes]
        paths = defaultdict(list)
        for work in works:
            for option in work.clause(0, len(text)):
                graph = option.graph
                if interrogative or has_free_query(graph):
                    graph = operator("question", graph)
                if text.startswith("请"):
                    graph = operator("imperative", graph)
                paths[canonical(graph)].append(Candidate(
                    graph, option.score, option.evidence, option.construction, option.complete, option.route,
                    option.uncertain
                ))
        ranked = []
        for family in paths.values():
            leader = max(family, key=lambda item: (item.complete, item.score))
            ancestry = sorted({c.route for c in family})
            evidence = sorted({ref for c in family for ref in c.evidence})
            ranked.append({"graph": leader.graph, "score": leader.score + int(len(ancestry) == 2),
                           "routes": ancestry, "construction": leader.construction, "complete": leader.complete,
                           "evidence": evidence, "uncertain": leader.uncertain})
        ranked.sort(key=lambda c: (-c["complete"], -c["score"], canonical(c["graph"])))
        top = ranked[0] if ranked else None
        tied = top and len(ranked) > 1 and all(top[k] == ranked[1][k] for k in ("score", "complete"))
        exhausted = any(w.exhausted for w in works)
        if tied:
            status = "AMBIGUOUS"
        elif top and top["complete"] and not exhausted:
            status = "RESOLVED"
        elif top or exhausted:
            status = "PARTIAL"
        else:
            status = "UNKNOWN"
        graph = top["graph"] if top and not tied else None
        detail = {"normalized": text, "profile": PROFILE, "route": route, "budget": budget,
                  "used": sum(w.used for w in works), "budget_exhausted": exhausted,
                  "reason": None if top else "no_compatible_graph",
                  "branches": [w.report() for w in works], "elapsed_ms": 1000 * (perf_counter() - started),
                  "beam": beam, "display_limit": display, "ranked_count": len(ranked),
                  "source_mode": self.source_mode}
        if diagnostic:
            detail["pre_display"] = ranked
        if trace or diagnostic:
            detail["normalized_to_input_offsets"] = offsets[:len(text)]
        return {"status": status, "graph": graph, "candidates": ranked[:display],
                "bindings": graph.get("roles", {}) if graph else {}, "trace": detail,
                "lexical_views": self.lexical_views(text)}

    def session(self, route="joint", budget=2048):
        return Session(self, route, budget)

    def parse_document(self, text, offsets, route, budget, context, trace, beam, display, diagnostic):
        started = perf_counter()
        spans = document_spans(text, MAX_LENGTH)
        parsed_parts = []
        allowance = budget
        used_total = 0
        for index, (lo, hi) in enumerate(spans):
            row = {"normalized_span": [lo, hi], "input_span": [offsets[lo], offsets[hi - 1] + 1],
                   "status": "PARTIAL", "graph": None}
            if index >= MAX_DOCUMENT_SEGMENTS or allowance <= 0:
                row["reason"] = "document_budget"
            elif hi - lo > MAX_LENGTH:
                row["reason"] = "indivisible_length"
            else:
                local_budget = max(1, allowance // (min(len(spans), MAX_DOCUMENT_SEGMENTS) - index))
                parsed = self.parse(text[lo:hi], route, local_budget, context, trace,
                                    beam=beam, display=display, diagnostic=diagnostic)
                trace_data = parsed["trace"]
                consumed = trace_data.get("used", local_budget)
                allowance -= consumed
                used_total += consumed
                row.update(status=parsed["status"], graph=parsed["graph"], work=consumed)
                if trace or diagnostic:
                    row["trace"] = trace_data
            parsed_parts.append(row)
        complete = len(parsed_parts) > 1 and all(row["status"] == "RESOLVED" for row in parsed_parts)
        graph = {"kind": "document", "segments": [{k: v for k, v in row.items() if k != "trace"}
                                                   for row in parsed_parts]}
        status = "RESOLVED" if complete else "PARTIAL"
        return {"status": status, "graph": graph, "candidates": [], "bindings": {},
                "trace": {"reason": "document_boundary", "segments": parsed_parts, "used": used_total,
                          "budget_exhausted": any(row.get("reason") == "document_budget" for row in parsed_parts),
                          "elapsed_ms": 1000 * (perf_counter() - started), "route": route}}


class Analysis:
    def __init__(self, engine, text, route, budget, context, verbose, beam=16, diagnostic=False):
        self.engine = engine
        self.text = text
        self.route = route
        self.budget = budget
        self.context = context
        self.verbose = verbose
        self.beam = beam
        self.diagnostic = diagnostic
        self.used = 0
        self.exhausted = False
        self.operations = defaultdict(int)
        self.rejections = defaultdict(int)
        self.events = []
        self.candidate_counts = Counter()
        self.root_generations = []
        self.source_lexical_batch = None
        # The cache is scoped to the single input and control arm.
        self.nominal = lru_cache(None)(self.nominal)
        self.clause = lru_cache(None)(self.clause)
        self.frame_anchors = lru_cache(None)(self.frame_anchors)

    def tick(self, stage):
        if self.used >= self.budget:
            self.exhausted = True
            return False
        self.used += 1
        self.operations[stage] += 1
        return True

    def note(self, stage, **values):
        if self.verbose and len(self.events) < 500:
            self.events.append({"stage": stage, **values})

    def report(self):
        report = {"route": self.route, "operations": dict(self.operations),
                  "rejections": dict(self.rejections), "trace": self.events,
                  "clause_candidates": dict(self.candidate_counts)}
        if self.diagnostic:
            report["root_before_beam"] = self.root_generations
        return report

    def lookup_nominal(self, value):
        teacher = tuple(self.engine.lexicon.get(value, ()))
        if self.engine.sources is None or "source-competition" in self.engine.disabled:
            source = () if teacher or len(value) > 8 else self.engine.source_lexemes(value)
            return teacher, source
        if len(value) > 8:
            return teacher, ()
        # Prefetch on short utterances and use the existing indexed single lookup
        # on longer clauses to avoid materializing unrelated spans from documents.
        if self.engine.lexical_prefetch and self.source_lexical_batch is None and len(self.text) <= 32:
            surfaces = {self.text[i:j] for i in range(len(self.text))
                        for j in range(i + 1, min(len(self.text), i + 8) + 1)
                        if all(ch not in "，。？！；：“”" for ch in self.text[i:j])}
            self.source_lexical_batch = self.engine.sources.lexemes_many(surfaces)
            self.operations["lexical_batch_keys"] += len(surfaces)
        source = (self.source_lexical_batch.get(value, ()) if self.source_lexical_batch is not None
                  else self.engine.source_lexemes(value))
        return teacher, source

    def nominal(self, lo, hi):
        if not self.tick("constituent" if self.route == "a" else "entity_domain"):
            return ()
        value = self.text[lo:hi]
        if not value or len(value) > 42 or any(p in value for p in "。；，：！“”"):
            return ()
        variants = []
        if value in QUESTION:
            typ = {"谁": "person", "哪里": "location", "哪儿": "location"}.get(value, "entity")
            variants.append(Nominal({"kind": "variable", "name": value, "type": typ}, 5, ("T:question-variable",)))
        if value in {"我", "我们", "你", "您", "你们", "您们"}:
            variants.append(Nominal(entity(value, "person"), 6, ("T:speech-participant",)))
        if value in {"他", "她", "它", "他们", "她们", "它们", "这", "那", "其"}:
            referents = self.context.get("people" if value in {"他", "她", "他们", "她们"} else "things", ())
            if referents:
                for index, ref in enumerate(referents[:2]):
                    variants.append(Nominal(ref, 4 - index, ("T:recency-reference",)))
            else:
                variants.append(Nominal(entity(value, "entity"), 0, ("T:unbound-reference",), False))
        teacher, source = self.lookup_nominal(value)
        for item in (*teacher, *source):
            if item.category in {"N", "NAME", "PRON", "NUM"} and not (item.category == "PRON" and variants):
                name = item.value if isinstance(item.value, str) else value
                graph = entity(name, item.semantic_type)
                evidence = (*item.evidence, item.key)
                certain = True
                score = 8 if item.category == "NAME" else 5 if teacher else 4
                if item not in teacher:
                    graph["sense"] = item.key
                    certain = item.semantic_type not in {"entity", "unknown"}
                    score = 3 if certain and teacher else 4 if certain else 1
                    if "source-types" not in self.engine.disabled:
                        weight, refs = contextual_weight(item.value, self.text[max(0, lo - 10):lo],
                                                        self.text[hi:hi + 10])
                        score += weight
                        evidence += refs
                    for context_key in ("left", "right"):
                        adjacent = self.text[:lo] if context_key == "left" else self.text[hi:]
                        for size in range(1, min(3, len(adjacent)) + 1):
                            cue = adjacent[-size:] if context_key == "left" else adjacent[:size]
                            key = value + "|" + context_key + "|" + cue
                            refs = self.engine.source_support("micls_context", key)
                            # This is general contextual evidence, not an equivalence of source IDs.
                            if refs:
                                evidence += refs
                variants.append(Nominal(graph, score, evidence, certain))
        if not variants and TITLE.fullmatch(value):
            variants.append(Nominal(entity(value, "person"), 4, ("T:surname-title-composition",)))
        if not variants and PERSON.fullmatch(value):
            variants.append(Nominal(entity(value, "person"), 1, ("T:surname-name-hypothesis",), False))
        for cut in range(lo + 1, hi):
            left, right = self.text[lo:cut], self.text[cut:hi]
            if right in {"上", "下", "内", "外", "里", "旁", "里面", "外面", "旁边", "上面", "下面"}:
                for base in self.nominal(lo, cut):
                    if any(is_a(base.graph["type"], t) for t in ("thing", "location", "container")):
                        variants.append(Nominal(
                            entity(base.graph["name"] + right, "location"), base.score + 1,
                            (*base.evidence, "T:localizer"), base.certain))
            if left in {"这个", "那个", "这些", "那些", "每个", "所有", "这", "那", "每", "有些", "一些"}:
                for noun in self.nominal(cut, hi):
                    if noun.graph["kind"] == "entity":
                        variants.append(Nominal({**noun.graph, "determiner": left}, noun.score + 1,
                                                (*noun.evidence, "T:deixis-quantifier"), noun.certain))
            if len(left) > 1 and left[0] in "这那每" and left[1:] in CLASSIFIERS:
                for noun in self.nominal(cut, hi):
                    if noun.graph["kind"] == "entity":
                        graph = {**noun.graph, "determiner": left[0], "classifier": left[1:]}
                        variants.append(Nominal(graph, noun.score + 2,
                                                (*noun.evidence, "T:deixis-classifier"), noun.certain))
            quant = next(((number(left[:-len(unit)]), unit) for unit in CLASSIFIERS
                          if left.endswith(unit) and number(left[:-len(unit)]) is not None), None)
            if quant is not None:
                for noun in self.nominal(cut, hi):
                    if noun.graph["kind"] == "entity" and noun.graph.get("quantity") is None:
                        variants.append(Nominal({**noun.graph, "quantity": quant[0]}, noun.score + 1,
                                                (*noun.evidence, "T:numeral-classifier"), noun.certain))
            modifier = left.rstrip("的")
            if modifier[:2] in MODIFIER_FORMS:
                modifier = modifier[2:]
            elif modifier[:1] in MODIFIER_FORMS:
                modifier = modifier[1:]
            if modifier:
                for sense in self.engine.lexicon.get(modifier, ()):
                    if sense.category not in {"ADJ", "MOD"}:
                        continue
                    for noun in self.nominal(cut, hi):
                        if noun.graph["kind"] == "entity":
                            graph = {**noun.graph, "modifiers": [left.rstrip("的"), *noun.graph["modifiers"]]}
                            variants.append(Nominal(graph, noun.score + 1,
                                                    (*noun.evidence, *sense.evidence, sense.key, "T:adjectival-modification"),
                                                    noun.certain))
            if left.endswith("的") and len(left) > 1:
                for owner in self.nominal(lo, cut - 1):
                    if owner.graph["kind"] != "entity":
                        continue
                    if right in {"价格", "价钱", "地址", "位置", "电话", "名称", "名字", "颜色", "时间"}:
                        variants.append(Nominal({**entity(right, "information"), "attributed_to": owner.graph},
                                                owner.score + 2, (*owner.evidence, "T:attribute-information"), owner.certain))
                    for noun in self.nominal(cut, hi):
                        if noun.graph["kind"] == "entity" and is_a(owner.graph["type"], "social"):
                            variants.append(Nominal({**noun.graph, "attributed_to": owner.graph},
                                                    noun.score + owner.score + 1,
                                                    (*noun.evidence, *owner.evidence, "T:genitive-association"),
                                                    noun.certain and owner.certain))
            if right in {"公司", "集团", "大学", "学校", "银行", "法院", "工厂", "研究院", "委员会"} and 2 <= len(left) <= 5:
                if left.isalpha() and all(c not in left for c in "的把被没为给在于从和与") and not self.frame_anchors(lo, cut):
                    variants.append(Nominal(entity(value, "organization"), 3,
                                            ("T:institutional-name-morphology",), False))
            if left.endswith("的") and len(left) > 2 and "relative" not in self.engine.disabled:
                for clause in self.clause(lo, cut - 1):
                    missing = open_slots(clause.graph)
                    if len(missing) != 1:
                        continue
                    gap = missing[0]
                    for noun in self.nominal(cut, hi):
                        if noun.graph.get("kind") != "entity":
                            continue
                        contract = self.engine.frame_contract(gap.predicate)
                        if not contract or not self.role_ok(next(r for r in contract.roles if r.name == gap.role), noun):
                            continue
                        if gap.path:
                            relative = {"predicate": contract.key, "head_role": gap.role,
                                        "scoped_body": clause.graph}
                        else:
                            relative = {"predicate": contract.key, "head_role": gap.role,
                                        "roles": clause.graph["roles"], "aspect": clause.graph["aspect"]}
                            if clause.graph.get("adverbial"):
                                relative["adverbial"] = clause.graph["adverbial"]
                        variants.append(Nominal({**noun.graph, "relative": relative}, noun.score + clause.score + 2,
                                                (*noun.evidence, *clause.evidence, "T:relative",
                                                 *self.engine.source_support("construction", "relative")),
                                                noun.certain and not clause.uncertain))
        unique = {}
        for item in sorted(variants, key=lambda n: (-n.certain, -n.score, canonical(n.graph))):
            unique.setdefault(canonical(item.graph), item)
        result = tuple(list(unique.values())[:8])
        if result:
            self.note("nominal", span=[lo, hi], forms=[n.graph for n in result],
                      evidence=[n.evidence for n in result])
        return result

    def frame_anchors(self, lo, hi):
        anchors = []
        for start in range(lo, hi):
            for end in range(start + 1, min(hi, start + 7) + 1):
                text = self.text[start:end]
                frames = self.engine.frames.get(text, ())
                if text in self.engine.frame_source_forms:
                    frames = (*frames, *self.engine.source_frames(text))
                for frame in frames:
                    anchors.append((start, end, frame))
                    self.note("predicate_anchor", span=[start, end], frame=frame.key, evidence=frame.evidence)
        return tuple(anchors)

    def role_ok(self, role, value):
        if not role.types or value.graph.get("type") in {"entity", "unknown"}:
            return True
        return role.accepts(value.graph)

    def finish(self, frame, bindings, construction, aspect, polarity, anchor):
        if not self.tick("typed_binding"):
            return None
        if construction in HARD_ALTERNATIONS and len(frame.roles) < 2:
            return None
        if construction == "ellipsis-recipient" and (
                len(frame.roles) < 3 or frame.roles[1].name != "theme" or frame.roles[2].name != "recipient"):
            return None
        for index, value in bindings.items():
            if not self.role_ok(frame.roles[index], value):
                self.rejections["role_type_conflict"] += 1
                self.note("role_type_conflict", predicate=frame.key, role=frame.roles[index].name,
                          actual=value.graph.get("type", value.graph["kind"]))
                return None
        if construction == "topic-question" and (bindings.get(0) is None or bindings[0].graph["kind"] != "variable"):
            return None
        resolved = {frame.roles[i].name: n.graph for i, n in bindings.items()}
        missing = [role.name for role in frame.roles if not role.optional and role.name not in resolved]
        if not resolved and (frame.key not in {"rain", "snow"} or missing):
            return None
        certain = not missing and all(x.certain for x in bindings.values())
        cue = self.text[anchor[0]:anchor[1]]
        extras = ()
        if construction == "source-disposal":
            extras = tuple(reference for layout in self.engine.source_layouts if layout.accepts(frame)
                           for reference in (layout.identity, *layout.evidence))
        if frame.key in {"freeze-assets", "lift-freeze", "increase-holding", "reduce-holding", "pledge", "disclose", "buy", "sell"}:
            if any(n.graph.get("type") in {"financial", "amount"} for n in bindings.values()):
                extras = self.engine.source_support("event", "financial-disclosure|" + cue)
        if frame.key in {"ask-content", "ask-price", "want", "book-service", "request"}:
            for domain in ("酒店", "餐馆", "景点", "出租", "地铁"):
                if any(domain in canonical(n.graph) for n in bindings.values()):
                    extras += self.engine.source_support("dialogue", "request|" + domain)
        evidence = (*frame.evidence, "T:construction:" + construction,
                    *(ref for item in bindings.values() for ref in item.evidence),
                    *self.engine.source_support("construction", construction),
                    *self.engine.source_support("valency", cue), *extras)
        graph = {"kind": "event", "predicate": frame.key, "roles": resolved, "aspect": aspect}
        if missing:
            graph["missing_roles"] = missing
        for marker in reversed(polarity):
            if marker.startswith("adverb:"):
                # Association is explicit rather than treating 然后/就 as negation.
                if marker != "adverb:就":
                    graph = {**graph, "adverbial": marker.split(":", 1)[1]}
            else:
                graph = operator(marker, graph)
        evidence += tuple("T:unary-scope:" + marker for marker in polarity)
        bonus = 2 if construction in HARD_ALTERNATIONS else int(construction in {"dative", "double-object"})
        score = sum(x.score for x in bindings.values()) + bonus + anchor[1] - anchor[0] - 2 * len(missing)
        self.note("bound", construction=construction, anchor=anchor, bindings=resolved, rule=frame.key, evidence=evidence)
        return Candidate(graph, score, tuple(evidence), construction, certain, self.route,
                         not all(item.certain for item in bindings.values()))

    def pre(self, lo, end):
        if "typed-scope" not in self.engine.disabled:
            widths = [(draft.boundary, draft.operators) for draft in suffix_scopes(self.text, lo, end)]
            if widths:
                return [(end, ()), *widths]
        spans = [(end, ())]
        boundary, operators = end, []
        # Rightmost scope markers are closest to the event. Keep a no-strip
        # alternative so a marker can still belong to a longer lexical item.
        while boundary > lo and len(operators) < 4:
            hits = [(form, name) for form, name in (*MODALS, *((form, "negation") for form in NEGATION),
                                                   *((form, "adverb:" + form) for form in SEQUENCERS))
                    if boundary - len(form) >= lo and self.text[boundary - len(form):boundary] == form]
            if not hits:
                break
            form, name = max(hits, key=lambda match: len(match[0]))
            boundary -= len(form)
            operators.insert(0, name)
            spans.append((boundary, tuple(operators)))
        return spans

    def post(self, start, hi):
        options = [(start, hi, None)]
        if start < hi and self.text[start] in "了过着":
            options.append((start + 1, hi, self.text[start]))
        if hi > start and self.text[hi - 1] == "了":
            options.append((start, hi - 1, "了"))
        return options

    def daughters(self, slots, lo, hi):
        if lo > hi:
            return
        if not slots:
            if lo == hi:
                yield {}
            return
        head, *tail = slots
        if isinstance(head, str):
            if self.text.startswith(head, lo) and lo + len(head) <= hi:
                yield from self.daughters(tail, lo + len(head), hi)
            return
        cuts = range(lo + 1, hi + 1) if tail else (hi,)
        for cut in cuts:
            if cut <= lo or not self.tick("chart_daughter"):
                continue
            for val in self.nominal(lo, cut):
                for rest in self.daughters(tail, cut, hi):
                    yield {head: val, **rest}

    def implicit(self):
        mentions = self.context.get("subjects", ())
        if mentions:
            return ((0, Nominal(mentions[0], 2, ("T:context-subject",))),)
        return ()

    def chart(self, lo, hi):
        for start, end, frame in self.frame_anchors(lo, hi):
            source_layouts = tuple(
                Layout("source-disposal", (0, item.marker, 1), suffix, n)
                for item in self.engine.source_layouts if item.accepts(frame)
                for n, suffix in ((2, ()), (3, (2,)), (3, ("给", 2)))
            )
            for left, polarity in self.pre(lo, start):
                for right, final, aspect in self.post(end, hi):
                    for spec in (*LAYOUTS, *source_layouts):
                        width = len(frame.roles)
                        if self.engine.disabled.intersection({"grammar", "grammar:" + spec.key}):
                            continue
                        if not spec.minimum_roles <= width <= spec.maximum_roles:
                            continue
                        for prefix in self.daughters(spec.before, lo, left):
                            for suffix in self.daughters(spec.after, right, final):
                                bindings = {**prefix, **suffix}
                                if spec.key in {"ellipsis", "ellipsis-recipient"}:
                                    bindings.update(self.implicit())
                                candidate = self.finish(frame, bindings, spec.key, aspect, polarity, (start, end))
                                if candidate:
                                    yield candidate
                    if left > lo and right == final and len(frame.roles) == 2:
                        # Keep an overt-subject fragment as a possible relative clause daughter.
                        for subject in self.nominal(lo, left):
                            partial = self.finish(frame, {0: subject}, "active", aspect, polarity, (start, end))
                            if partial:
                                yield partial
                    if self.exhausted:
                        return

    def entity_cover(self, lo, hi):
        """Candidate entity domains for a fixed predicate anchor."""
        if lo == hi:
            yield ()
            return
        for cut in range(lo + 1, hi + 1):
            if not self.tick("graph_span_split"):
                return
            for first in self.nominal(lo, cut):
                if cut == hi:
                    yield (first,)
                else:
                    tail = cut + 1 if self.text[cut] in {"，", "给"} else cut
                    for second in self.nominal(tail, hi):
                        yield (first, second)

    def constraint(self, lo, hi):
        for start, end, frame in self.frame_anchors(lo, hi):
            for left, polarity in self.pre(lo, start):
                signals = []
                source_markers = tuple((item.marker, "source-disposal", (0, 1))
                                       for item in self.engine.source_layouts if item.accepts(frame))
                for marker, construction, roles in (("把", "disposal", (0, 1)), ("被", "passive", (1, 0)),
                                                     ("，", "topic", (1, 0)), ("给", "dative", (0, 2)), *source_markers):
                    for pivot in range(lo + 1, left - len(marker)):
                        if self.text.startswith(marker, pivot):
                            signals.append((construction, roles,
                                            self.nominal(lo, pivot), self.nominal(pivot + len(marker), left)))
                for pivot in range(lo + 1, left):
                    if self.text[pivot:left] in QUESTION:
                        signals.append(("topic-question", (1, 0), self.nominal(lo, pivot), self.nominal(pivot, left)))
                for right, final, aspect in self.post(end, hi):
                    for argument_tail in self.entity_cover(right, final):
                        proposals = []
                        if left == lo:
                            prefixes = (dict(self.implicit()),)
                            if frame.key in {"rain", "snow"}:
                                prefixes = ({},)
                        else:
                            prefixes = tuple({0: n} for n in self.nominal(lo, left))
                        for prefix in prefixes:
                            orders = ((1, 2), (2, 1)) if len(argument_tail) == 2 else ((1,),) if argument_tail else ((),)
                            if left == lo and len(argument_tail) == 1 and len(frame.roles) >= 3:
                                if frame.roles[1].name == "theme" and frame.roles[2].name == "recipient":
                                    orders += ((2,),)
                            for order in orders:
                                layout = "double-object" if len(order) == 2 else "ellipsis" if left == lo else "active"
                                if len(order) == 2 and right < final:
                                    if any(self.text[p] == "给" and self.nominal(right, p)
                                           and self.nominal(p + 1, final) for p in range(right + 1, final - 1)):
                                        if order != (1, 2):
                                            continue
                                    elif order != (2, 1):
                                        continue
                                proposals.append((layout, {**prefix, **dict(zip(order, argument_tail))}))
                        for construction, role_indices, heads, others in signals:
                            if len(argument_tail) > 1:
                                continue
                            remaining = tuple(i for i in range(len(frame.roles)) if i not in role_indices and i < 3)
                            if len(argument_tail) > len(remaining):
                                continue
                            for first, second in product(heads, others):
                                proposals.append((construction, {**dict(zip(role_indices, (first, second))),
                                                                 **dict(zip(remaining, argument_tail))}))
                        for construction, bindings in proposals:
                            if self.engine.disabled.intersection({"grammar", "grammar:" + construction}):
                                continue
                            if len(bindings) != len(argument_tail) + sum(i not in {1, 2} for i in bindings) and construction in {"active", "double-object"}:
                                continue
                            if not all(index < len(frame.roles) for index in bindings):
                                self.rejections["arity"] += 1
                                continue
                            if len(bindings) < len(argument_tail):
                                continue
                            candidate = self.finish(frame, bindings, construction, aspect, polarity, (start, end))
                            if candidate:
                                yield candidate
                            if self.exhausted:
                                return

    def unquote(self, lo, hi):
        if self.text[lo:lo + 1] == "“" and self.text[hi - 1:hi] == "”":
            for item in self.clause(lo + 1, hi - 1):
                yield Candidate(operator("quote", item.graph), item.score + 2, (*item.evidence, "T:quote"),
                                "quote", item.complete, self.route, item.uncertain)

    def top_pivots(self, lo, hi, needle):
        depth = 0
        for i in range(lo, hi):
            char = self.text[i]
            if char in "“「（":
                depth += 1
            elif char in "”」）":
                depth = max(0, depth - 1)
            elif not depth and self.text.startswith(needle, i, hi):
                yield i

    def paired(self, lo, hi):
        if "scope-contracts" not in self.engine.disabled:
            from .scope import proposals
            drafts = proposals(self.text, lo, hi)
            if drafts:
                for draft in drafts:
                    if not self.tick("operator_proposal"):
                        return
                    self.note("operator_proposal", contract=draft.contract_id,
                              operator=draft.operator, spans=[draft.left, draft.right],
                              marker_spans=draft.marker_spans)
                    for left, right in product(self.clause(*draft.left), self.clause(*draft.right)):
                        if not self.tick("scope_composition"):
                            return
                        refs = self.engine.source_support("discourse", draft.source_key)
                        yield self.compose_pair(draft.operator, left, right, draft.strength,
                                                (draft.contract_id, *refs))
                return
        yield from self.legacy_paired(lo, hi)

    def compose_pair(self, name, left, right, bonus, evidence):
        right_graph, right_complete = right.graph, right.complete
        if name == "sequence" and left.complete and not right.complete and not right.uncertain:
            if "discourse-sharing" not in self.engine.disabled:
                sharing = share_sequence(left.graph, right.graph, self.accepts_embedded)
                if sharing:
                    right_graph, right_complete = sharing.graph, True
                    evidence = (*evidence, *sharing.evidence)
                    self.note("shared_roles", slots=[binding.role for binding in sharing.bindings],
                              evidence=sharing.evidence)
        graph = operator(name, left.graph, right_graph)
        return Candidate(graph, left.score + right.score + bonus + 2 * (right_complete and not right.complete),
                         (*left.evidence, *right.evidence, *evidence),
                         name, left.complete and right_complete, self.route, left.uncertain or right.uncertain)

    def legacy_paired(self, lo, hi):
        patterns = (
            ("如果", ("，那么", "，就", "，则", "那么", "就", "，"), "conditional", "condition"),
            ("只要", ("，就", "就", "，"), "conditional", "condition"),
            ("因为", ("，所以", "所以", "，"), "cause", "causal"),
            ("虽然", ("，但是", "，却", "但是", "，"), "contrast", "contrast"),
            ("", ("，然后", "然后", "；"), "sequence", "coordination"),
            ("", ("，但是", "但是", "却"), "contrast", "contrast"),
            ("", ("，并且", "并且", "而且", "同时"), "and", "coordination"),
            ("", ("或者", "或"), "or", "coordination"),
        )
        for prefix, pivots, operation, support in patterns:
            if not self.text.startswith(prefix, lo, hi):
                continue
            for pivot in pivots:
                for cut in self.top_pivots(lo + len(prefix) + 1, hi, pivot):
                    split = cut + len(pivot)
                    if split >= hi:
                        continue
                    for left, right in product(self.clause(lo + len(prefix), cut), self.clause(split, hi)):
                        if not self.tick("scope_composition"):
                            return
                        refs = self.engine.source_support("discourse", support)
                        yield self.compose_pair(operation, left, right, 3, ("T:scope:" + operation, *refs))

    def accepts_embedded(self, event, role, actor):
        contract = self.engine.frame_contract(event["predicate"])
        if contract is None:
            return False
        return any(slot.name == role and self.role_ok(slot, Nominal(actor, 0, ())) for slot in contract.roles)

    def complements(self, lo, hi):
        for start, end, frame in self.frame_anchors(lo, hi):
            index = content_index(frame)
            if index is None or not lo < start < end < hi:
                continue
            for left, polarity in self.pre(lo, start):
                for actor in self.nominal(lo, left):
                    if not self.role_ok(frame.roles[0], actor):
                        continue
                    if frame.key in {"cause-action", "invite-to"}:
                        for divider in range(end + 1, hi):
                            if not self.tick("pivotal_split"):
                                return
                            for recipient, body in product(self.nominal(end, divider), self.clause(divider, hi)):
                                if not self.role_ok(frame.roles[1], recipient):
                                    continue
                                embedded = control_subject(body.graph, recipient.graph, self.accepts_embedded)
                                if embedded is None:
                                    continue
                                value = Nominal(embedded, body.score, (*body.evidence, "T:pivotal-controller"),
                                                recipient.certain and not body.uncertain)
                                result = self.finish(frame, {0: actor, 1: recipient, index: value},
                                                     "pivotal", None, polarity, (start, end))
                                if result:
                                    yield result
                        continue
                    for body in self.clause(end, hi):
                        if body.graph["kind"] not in {"event", "operator"}:
                            continue
                        embedded = body.graph if body.complete else controlled_content(
                            frame.key, actor.graph, body.graph, self.accepts_embedded)
                        if embedded is None:
                            continue
                        value = Nominal(embedded, body.score, (*body.evidence, "T:typed-proposition-content"),
                                        not body.uncertain)
                        result = self.finish(frame, {0: actor, index: value}, "complement", None, polarity, (start, end))
                        if result:
                            yield result

    def clause(self, lo, hi):
        if lo >= hi or not self.tick("constituent_span" if self.route == "a" else "graph_fragment"):
            return ()
        stripped_lo, stripped_hi = lo, hi
        while stripped_lo < stripped_hi and self.text[stripped_lo] in "，；：":
            stripped_lo += 1
        while stripped_hi > stripped_lo and self.text[stripped_hi - 1] in "，。？！；":
            stripped_hi -= 1
        if stripped_lo != lo or stripped_hi != hi:
            return self.clause(stripped_lo, stripped_hi)
        scope = tuple(self.unquote(lo, hi))
        if not scope and "scope" not in self.engine.disabled:
            scope = tuple(self.paired(lo, hi))
            for form in ("说", "表示", "告诉", "声称", "听说"):
                for cut in self.top_pivots(lo + 1, hi, form):
                    boundary = cut + len(form)
                    if boundary >= hi:
                        continue
                    for speaker, content in product(self.nominal(lo, cut), self.clause(boundary, hi)):
                        if speaker.graph["type"] in {"person", "human", "organization"}:
                            scope += (Candidate(operator("reported", speaker.graph, content.graph),
                                                speaker.score + content.score + 2,
                                                (*speaker.evidence, *content.evidence, "T:reported-content"),
                                                "reported", speaker.certain and content.complete, self.route,
                                                not speaker.certain or content.uncertain),)
            if "typed-complements" not in self.engine.disabled:
                scope += tuple(self.complements(lo, hi))
            light_prefixes = (("请", "imperative"), ("其实", "correction"), ("据说", "reported"))
            if "state-correction" not in self.engine.disabled:
                correction = correction_prefix(self.text, lo, hi)
                if correction is not None:
                    for c in self.clause(correction, hi):
                        scope += (Candidate(operator("correction", c.graph), c.score + 3,
                                            (*c.evidence, "T:explicit-correction"), "correction",
                                            c.complete, self.route, c.uncertain),)
            if "typed-scope" not in self.engine.disabled:
                for draft in prefix_scopes(self.text, lo, hi):
                    for c in self.clause(draft.boundary, hi):
                        if not self.tick("unary_composition"):
                            break
                        graph = c.graph
                        for name in reversed(draft.operators):
                            graph = ({**graph, "adverbial": name.split(":", 1)[1]}
                                     if name.startswith("adverb:") else operator(name, graph))
                        scope += (Candidate(graph, c.score + 1, (*c.evidence, *draft.evidence),
                                            "unary", c.complete, self.route, c.uncertain),)
            else:
                light_prefixes += (*MODALS, *((x, "negation") for x in NEGATION))
            for prefix, wrapper in light_prefixes:
                if self.text.startswith(prefix, lo, hi):
                    scope += tuple(Candidate(operator(wrapper, c.graph) if wrapper != "imperative" else c.graph, c.score + 1,
                                             (*c.evidence, "T:prefix:" + wrapper), wrapper, c.complete, self.route,
                                             c.uncertain)
                                   for c in self.clause(lo + len(prefix), hi))
        basic = tuple(self.chart(lo, hi) if self.route == "a" else self.constraint(lo, hi))
        options = [*scope, *basic]
        if not options:
            for part in self.nominal(lo, hi):
                options.append(Candidate(part.graph, part.score, part.evidence, "nominal", False, self.route,
                                         not part.certain))
        if "quantifiers" not in self.engine.disabled:
            options = [replace(option, graph=graph, evidence=(*option.evidence, "T:typed-quantifier"))
                       if graph is not option.graph else option
                       for option in options for graph in quantified_graphs(option.graph)]
        options.sort(key=lambda c: (-c.complete, -c.score, canonical(c.graph)))
        distinct = {}
        for option in options:
            distinct.setdefault(canonical(option.graph), option)
        values = tuple(distinct.values())
        retained = values[:self.beam]
        self.candidate_counts.update(generated=len(values), retained=len(retained),
                                     discarded=len(values) - len(retained))
        if self.diagnostic and (lo, hi) == (0, len(self.text)):
            self.root_generations = [
                {"graph": option.graph, "score": option.score, "complete": option.complete,
                 "construction": option.construction, "retained": rank < self.beam,
                 "uncertain": option.uncertain}
                for rank, option in enumerate(values)
            ]
        return retained


def contains_variable(graph):
    if graph.get("kind") == "variable":
        return True
    return any(contains_variable(node) for node in (*graph.get("args", ()), *graph.get("roles", {}).values()))


class Session:
    """Conversation-level assertions, intentionally separate from any historical world."""
    def __init__(self, engine, route, budget):
        self.engine = engine
        self.route = route
        self.budget = budget
        self.assertions = {}
        self.context = {}
        self.revision = 0
        self.deriver = Deriver(FRAMES)
        self.relations = {}

    @staticmethod
    def subject(event):
        roles = event.get("roles", {})
        return next((roles[r] for r in ("agent", "experiencer", "holder", "theme", "container") if r in roles),
                    next(iter(roles.values()), None))

    def remember(self, event, replace=False):
        key = canonical(event)
        retracted = 0
        correction = None
        if replace:
            if "state-correction" in self.engine.disabled:
                return None
            correction = plan_location_correction(self.assertions, event, self.deriver.direct)
            if correction is None:
                return None
            for old in correction.superseded:
                del self.assertions[old]
                retracted += 1
        if key not in self.assertions:
            self.assertions[key] = event
            self.revision += 1
        elif retracted:
            self.revision += 1
        roles = event.get("roles", {})
        if retracted:
            self.relations.clear()
        effects = (self.deriver.direct(event) if not retracted else
                   tuple(effect for active in self.assertions.values() for effect in self.deriver.direct(active)))
        for effect in effects:
            self.relations[(effect.relation, effect.subject)] = effect
        entities = [item for item in roles.values() if item.get("kind") == "entity"]
        subject = self.subject(event)
        for group, mentions in (("subjects", [subject] if subject in entities else []),
                ("people", [item for item in entities if item.get("type") in ANIMATE]),
                ("things", [item for item in entities if item.get("type") not in ANIMATE])):
            distinct = {canonical(item): item for item in (*mentions, *self.context.get(group, ()))}
            self.context[group] = list(distinct.values())[:4]
        return correction

    def project(self, pattern):
        if pattern.get("kind") != "event":
            return None
        matches = {}
        for record in self.assertions.values():
            if record["predicate"] != pattern["predicate"]:
                continue
            answer = []
            for role, argument in pattern["roles"].items():
                ref = record["roles"].get(role)
                if ref is None:
                    break
                if argument["kind"] == "variable":
                    if ref.get("kind") == "entity":
                        answer.append(ref["name"])
                    else:
                        from .realization import realize
                        expressed = realize(ref)
                        if not expressed:
                            break
                        answer.append(expressed)
                elif (ref.get("name") != argument.get("name") if "name" in ref and "name" in argument
                      else canonical(ref) != canonical(argument)):
                    break
            else:
                if answer:
                    matches["、".join(answer)] = True
        return " / ".join(sorted(matches)) or None

    def turn(self, text, trace=False):
        prior = self.revision
        result = self.engine.parse(text, self.route, self.budget, self.context, trace)
        graph = result["graph"] or {}
        answer = None
        operation = graph.get("operator")
        args = graph.get("args", ())
        if result["status"] == "RESOLVED":
            for event in Presentation.asserted_events(graph):
                self.remember(event)
            if operation == "correction" and len(args) == 1 and args[0].get("kind") == "event":
                revision = self.remember(args[0], replace=True)
                if revision:
                    result["trace"]["correction"] = {
                        "target": revision.target, "previous_locations": revision.previous_locations,
                        "replacement_location": revision.replacement_location, "evidence": revision.evidence,
                    }
            elif operation == "question" and len(args) == 1:
                answer = self.project(args[0])
                pattern = args[0]
                roles = pattern.get("roles", {})
                if answer is None and pattern.get("predicate") == "located" and roles.get("location", {}).get("kind") == "variable":
                    chain, outcome = self.deriver.locate(self.relations.values(), roles.get("theme", {}).get("name"))
                    if chain and outcome == "complete":
                        answer = "，进而在".join(chain)
                        result["trace"]["inference"] = {"def": "T:bounded-location-traversal", "chain": chain}
        result["state"] = {"revision_before": prior, "revision_after": self.revision,
                           "commitment": "user_asserted" if prior != self.revision else "unchanged",
                           "verified_world_write": False, "external_action": False}
        result["answer"] = answer
        return result
