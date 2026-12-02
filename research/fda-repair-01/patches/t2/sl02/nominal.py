"""Codex, 2026-12-02. Typed, source-attested constituent expansion for SL02.

FDA-REPAIR-01, Codex, 2026-12-02. Admit bounded, overt scalar measure
constituents to the existing nominal and role path.

Shape plans and packed witnesses are shared for one parser request. The inherited
nominal memo still caches actual route-local candidates under that route's budget.
No constituency state creates a conversation referent.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product

from .registry import LEXICAL, MODIFIERS, PrefixRule, PREFIX
from .nominal_lexical import EXTRA_LEXICAL


_RULE = PREFIX + "NOMINAL:"
_BOUNDARIES = frozenset("。；，：！“”？!?,;:")
_JOIN_CUES = ("以及", "和", "与", "及", "、")
_RELATIVE_ADVERBS = ("最近", "刚刚", "刚", "新")
_LOCATIVE_SUFFIXES = ("周边", "附近", "一带", "多处", "境内", "范围内", "以北", "以南", "以东", "以西")
_INSTITUTION_HEADS = frozenset((
    "厂", "公司", "集团", "大学", "学校", "银行", "法院", "工厂", "研究院", "研究所",
    "分公司", "委员会", "团队", "机构", "学院", "中心", "医院", "分局", "办事处", "工作站",
))
_INSTITUTION_RELATIONS = frozenset((
    "董事长", "负责人", "职工", "员工", "发言人", "代表", "成员", "部门", "业务员", "管理层",
    "分公司", "办公室", "研究组", "研究中心", "研发中心", "车间", "门店", "职员",
    "校长", "法官", "局长", "副局长", "总理", "副总理", "院长", "副院长", "部长",
    "副部长", "主席", "董事长", "总经理", "组长", "教授", "教师", "工作会议", "常务会议",
    "毕业典礼", "发布会", "营业部", "销售部", "商务部", "体育局", "公安局", "安监局", "天文台",
))
_GEOGRAPHY_HEADS = frozenset(("站", "港", "山", "村", "镇", "市", "州", "县", "区", "新区", "省", "路", "街", "街道", "开发区"))
_HEADS = _INSTITUTION_HEADS | _INSTITUTION_RELATIONS | _GEOGRAPHY_HEADS
_TYPES_FOR_CLASSIFIER = {
    "家": ("organization", "venue"), "所": ("organization", "building", "accommodation"),
    "件": ("thing", "event"), "本": ("book", "document"), "张": ("paper", "document", "furniture"),
    "台": ("device", "artifact"), "只": ("animal","thing"), "辆": ("vehicle",),
    "座": ("building", "venue", "geography"), "栋": ("building",),
    "间": ("room",), "处": ("location",), "艘": ("vehicle",), "架": ("device", "vehicle"),
    "套": ("artifact", "information"), "名": ("person",), "位": ("person",),
    "把": ("tool", "furniture"), "袋": ("thing",), "盒": ("thing",),
    "组": ("thing", "information", "event"), "次": ("event",), "场": ("event",),
    "批": ("thing", "person", "information"), "部": ("device", "vehicle", "document"),
    "片": ("thing", "geography"), "例": ("event", "medical"),
}
_ADVANCED_DETS = ("这", "那", "每", "各", "另", "同一")
_RELATIVE_OMITTED_THEMES = frozenset((
    "theme", "patient", "product", "content", "location", "target", "recipient",
))
_SOURCE_NAMESPACES = frozenset(("HowNet KDML", "COW-1.1"))

# These productive spellings have local grammar constraints independent of any exam.
_ADDITIONAL_MODIFIERS = (
    PrefixRule("科研", ("organization", "artifact", "person", "document"), "functional-modifier"),
    PrefixRule("教学", ("organization", "artifact", "person", "venue", "document"), "functional-modifier"),
    PrefixRule("实验", ("artifact", "document", "venue"), "functional-modifier"),
    PrefixRule("勘测", ("artifact", "document", "person"), "functional-modifier"),
    PrefixRule("观测", ("artifact", "document", "venue"), "functional-modifier"),
    PrefixRule("应急", ("artifact", "document", "organization", "venue"), "functional-modifier"),
    PrefixRule("检修", ("artifact", "person", "venue"), "functional-modifier"),
    PrefixRule("清洁", ("artifact",), "functional-modifier"),
    PrefixRule("运输", ("artifact", "organization", "person", "venue"), "functional-modifier"),
    PrefixRule("保温", ("artifact", "container", "material"), "functional-modifier"),
    PrefixRule("第三方", ("social", "information", "document"), "origin-modifier"),
    PrefixRule("直属", ("organization",), "organizational-modifier"),
    PrefixRule("沿海", ("geography", "organization", "venue"), "geographic-modifier"),
    PrefixRule("当地", ("organization", "person", "venue"), "geographic-modifier"),
    PrefixRule("本地", ("organization", "person", "venue", "thing"), "geographic-modifier"),
    PrefixRule("国有", ("organization",), "ownership-modifier"),
    PrefixRule("私营", ("organization",), "ownership-modifier"),
    PrefixRule("官方", ("organization", "person", "information", "document"), "origin-modifier"),
    PrefixRule("雪亮", ("artifact",), "descriptive-modifier"),
    PrefixRule("小巧", ("artifact",), "descriptive-modifier"),
    PrefixRule("轻便", ("artifact",), "descriptive-modifier"),
    PrefixRule("坚硬", ("thing",), "descriptive-modifier"),
    PrefixRule("鲜亮", ("artifact", "plant", "food"), "descriptive-modifier"),
    PrefixRule("粗糙", ("thing",), "descriptive-modifier"),
    PrefixRule("无盖", ("container",), "functional-modifier"),
    PrefixRule("局部", ("venue", "organization", "thing"), "scope-modifier"),
    PrefixRule("便携", ("artifact",), "functional-modifier"),
    PrefixRule("未公开", ("document", "information"), "disclosure-state-modifier"),
    PrefixRule("安全", ("artifact", "information"), "descriptive-modifier"),
)


_EVENT_NOMINAL_MODIFIERS = (
    PrefixRule("学生", ("event",), "participant-modifier"),
    PrefixRule("新闻", ("event", "document"), "functional-modifier"),
    PrefixRule("常务", ("event", "organization"), "functional-modifier"),
    PrefixRule("小型", ("event",), "extent-modifier"),
    PrefixRule("大型", ("event",), "extent-modifier"),
    PrefixRule("明显", ("event",), "descriptive-modifier"),
    PrefixRule("全面", ("event", "information"), "extent-modifier"),
    PrefixRule("局部", ("event",), "scope-modifier"),
    PrefixRule("大面积", ("event",), "extent-modifier"),
    PrefixRule("技术", ("geography",), "functional-modifier"),
    PrefixRule("科技", ("geography", "organization", "artifact"), "functional-modifier"),
    PrefixRule("新型", ("venue",), "descriptive-modifier"),
)
_TITLES = frozenset((
    "校长", "副校长", "院长", "副院长", "老师", "教授", "医生", "总理", "副总理",
    "部长", "副部长", "局长", "副局长", "总经理", "董事长", "主席", "发言人", "大使",
))
_SURNAMES = frozenset(
    "赵钱孙李周吴郑王冯陈蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻韦苗"
    "任袁柳史唐费薛贺倪汤滕罗毕郝邬安常傅齐康伍丁邓单洪包左石崔吉程邢裴戴宋庞"
    "高卢徐钟林熊殷邱邵汪夏鲍方阮陆贾江童颜郭杨何温欧葛胡万樊潘邝倪刘"
)
_DOUBLE_SURNAMES = ("欧阳", "诸葛", "司马", "上官", "东方")


def _china_cardinal(raw):
    from scvc02.engine import NUMBER, number

    simple = number(raw)
    if simple is not None:
        return simple
    if not 3 <= len(raw) <= 8 or any(ch not in NUMBER and ch not in "百千" for ch in raw):
        return None
    total, pivot, last, zero_gap, previous_zero = 0, None, 10000, False, False
    for ch in raw:
        unit = {"千":1000,"百":100,"十":10}.get(ch)
        if unit is None:
            digit = NUMBER[ch]
            if pivot is not None or digit == 0 and (total == 0 or previous_zero):
                return None
            pivot = digit
            previous_zero = digit == 0
            if previous_zero:
                pivot = None
                zero_gap = True
        elif not pivot or unit >= last:
            return None
        else:
            total, pivot, last = total + pivot * unit, None, unit
            zero_gap = previous_zero = False
    # A trailing lone digit after 千/百 without 零 may denote colloquial
    # abbreviated hundreds/tens. Keep that reading unassigned.
    if not total or previous_zero or pivot and last > 10 and not zero_gap:
        return None
    return total + (pivot or 0)


_FR01_DIGITS = dict(zip("零〇一二两三四五六七八九", "001223456789"))
_FR01_SCALAR_UNITS = (
    ("元人民币", "CNY", "amount"), ("美元", "USD", "amount"),
    ("港元", "HKD", "amount"), ("元", "yuan", "amount"),
    ("个百分点", "percentage-point", "quantity"), ("倍", "fold", "quantity"),
    ("个月", "month", "quantity"), ("小时", "hour", "quantity"),
    ("分钟", "minute", "quantity"), ("天", "day", "quantity"),
    ("秒", "second", "quantity"), ("公里", "kilometer", "quantity"),
    ("公顷", "hectare", "quantity"), ("平方米", "square-meter", "quantity"),
    ("千克", "kilogram", "quantity"), ("公斤", "kilogram", "quantity"),
    ("吨", "tonne", "quantity"), ("米", "meter", "quantity"),
    ("个", "count", "quantity"), ("人", "person-count", "quantity"),
    ("套", "set-count", "quantity"), ("件", "item-count", "quantity"),
    ("项", "item-count", "quantity"), ("场", "event-count", "quantity"),
    ("次", "occurrence-count", "quantity"), ("份", "copy-count", "quantity"),
)


def _fr01_small_number(surface):
    """Reuse base cardinals and cover the explicit single-digit 百/千 forms."""
    whole, sep, decimal = surface.replace(".", "点").partition("点")
    natural = _china_cardinal(whole)
    if natural is None and len(whole) == 2 and whole[1] in "百千":
        digit = _FR01_DIGITS.get(whole[0])
        if digit is not None and digit != "0":
            natural = int(digit) * (100 if whole[1] == "百" else 1000)
    if natural is None:
        return None
    value = Fraction(natural)
    if sep:
        digits = "".join(_FR01_DIGITS.get(ch, ch) for ch in decimal)
        if not 1 <= len(digits) <= 6 or not digits.isascii() or not digits.isdigit():
            return None
        value += Fraction(int(digits), 10 ** len(digits))
    return value


def _fr01_scale(surface, marker, multiplier, parse_remainder):
    before, sep, after = surface.partition(marker)
    if not sep:
        return parse_remainder(surface)
    magnitude = _fr01_small_number(before)
    if not magnitude or marker in after:
        return None
    if not after:
        return magnitude * multiplier
    remainder = parse_remainder(after.removeprefix("零"))
    if magnitude.denominator != 1 or remainder is None or not 0 < remainder < multiplier:
        return None
    return magnitude * multiplier + remainder


def _fr01_ten_thousands(surface):
    return _fr01_scale(surface, "万", 10_000, _fr01_small_number)


def _fr01_number(surface):
    """A bounded scalar with overt descending scales and no inferred digits."""
    if not surface or len(surface) > 14:
        return None
    return _fr01_scale(surface, "亿", 100_000_000, _fr01_ten_thousands)


def _fr01_measure(surface):
    """Supply a quantity reading only if the entire role surface licenses one."""
    original = surface
    bound = None
    if surface.endswith(("以上", "以下")):
        bound = "at-least" if surface.endswith("以上") else "at-most"
        surface = surface[:-2]
    if surface.startswith("百分之"):
        magnitude = _fr01_number(surface[3:])
        unit, typ = "percent", "quantity"
    elif surface.endswith(("%", "％")):
        magnitude = _fr01_number(surface[:-1])
        unit, typ = "percent", "quantity"
    else:
        for suffix, unit, typ in _FR01_SCALAR_UNITS:
            if surface.endswith(suffix):
                magnitude = _fr01_number(surface[:-len(suffix)])
                break
        else:
            # Unitless values remain on the inherited number path. A bound
            # marker is required to distinguish this construction.
            if not bound:
                return None
            magnitude, unit, typ = _fr01_number(surface), "count", "quantity"
    if magnitude is None:
        return None
    return original, typ, unit, (magnitude.numerator, magnitude.denominator), bound


def _looks_like_titled_name(value):
    return 2 <= len(value) <= 4 and all(0x4E00 <= ord(ch) <= 0x9FFF for ch in value) and (
        value.startswith(_DOUBLE_SURNAMES) or len(value) <= 3 and value[0] in _SURNAMES
    )


def _index_modifiers():
    index = defaultdict(list)
    contracts = {}
    for rule in (*MODIFIERS, *_ADDITIONAL_MODIFIERS, *_EVENT_NOMINAL_MODIFIERS):
        inherited=contracts.get(rule.identity)
        types=tuple(dict.fromkeys((*inherited.types,*rule.types))) if inherited else rule.types
        contracts[rule.identity]=PrefixRule(rule.surface,types,rule.relation)
    for rule in contracts.values():
        index[rule.surface[0]].append(rule)
    return {key: tuple(sorted(values, key=lambda rule: (-len(rule.surface), rule.identity)))
            for key, values in index.items()}


_MODIFIER_START = _index_modifiers()


@dataclass(frozen=True, slots=True)
class NominalPlan:
    """A grammar transition whose operands have strictly smaller input spans."""

    rule: str
    children: tuple[tuple[int, int], ...]
    cue: tuple[int, int]
    rule_spec: object = None


@dataclass(slots=True)
class NominalChart:
    """Request-owned, bounded graph of structural plans and actual derivations."""

    plans: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)
    hit: int = 0
    plan_misses: int = 0
    omitted_edges: int = 0
    max_nodes: int = 1800

    def intern(self, text, span, graph_id, trace):
        key = text, span, graph_id
        edges = self.nodes.get(key)
        if edges is not None:
            if trace not in edges and len(edges) < 8:
                edges.append(trace)
            elif trace not in edges:
                self.omitted_edges += 1
            return
        if len(self.nodes) >= self.max_nodes:
            self.omitted_edges += 1
            return
        self.nodes[key] = [trace]


def install_nominals(engine, *, cap=12):
    """Attach taskpack seeds and independently reviewed A-only nominal atoms."""
    from scvc02.teacher import Lexeme

    if not 8 <= cap <= 32:
        raise ValueError("nominal cap must be between 8 and 32")
    engine.sl02_nominal_cap = cap
    added = []
    existing = set()
    for row in (*LEXICAL, *EXTRA_LEXICAL):
        key = (row.surface, row.typ, row.category)
        if key in existing:
            continue
        existing.add(key)
        if any((x.semantic_type, x.category) == (row.typ, row.category) for x in engine.lexicon[row.surface]):
            continue
        engine.lexicon[row.surface].append(
            Lexeme(row.surface, row.identity, row.category, row.typ, (row.identity,)))
        added.append(row.identity)
    engine.max_lexeme = max(engine.max_lexeme, max(map(len, engine.lexicon), default=1))
    return tuple(added)


def _plan(text, lo, hi):
    if not 1 < hi - lo <= 64:
        return ()
    value = text[lo:hi]
    if any(marker in _BOUNDARIES for marker in value):
        return ()
    plans = []
    measure = _fr01_measure(value) if any(
        ch in value for ch in "零一二两三四五六七八九十0123456789"
    ) else None
    if measure is not None:
        plans.append(NominalPlan("fr01-overt-measure", (), (lo, hi), measure))
    for rule in _MODIFIER_START.get(text[lo], ()):
        before = lo + len(rule.surface)
        if before >= hi or not text.startswith(rule.surface, lo, hi):
            continue
        cut = before + int(text[before] == "的")
        if cut < hi:
            plans.append(NominalPlan("modifier", ((cut, hi),), (lo, before), rule))
    for marker in _LOCATIVE_SUFFIXES:
        cut = hi - len(marker)
        if cut > lo and text.startswith(marker, cut, hi):
            plans.append(NominalPlan("localizer", ((lo, cut),), (cut, hi), marker))
            break
    for marker in _JOIN_CUES:
        cut = text.find(marker, lo + 1, hi - 1)
        if cut > lo and cut + len(marker) < hi:
            plans.append(NominalPlan("coordination", ((lo, cut), (cut+len(marker), hi)),
                                     (cut, cut + len(marker)), marker))
    # Classifier prefixes have finite lexical length. Unheaded quantities remain
    # quantities rather than being reinterpreted as entities.
    for cut in range(lo + 2, min(hi, lo + 10)):
        left = text[lo:cut]
        unit = left[-1]
        if unit not in _TYPES_FOR_CLASSIFIER:
            continue
        determiner = next((d for d in _ADVANCED_DETS if left.startswith(d)), "")
        raw = left[len(determiner):-1]
        qty = _china_cardinal(raw) if raw else None
        if qty is not None or determiner and not raw:
            plans.append(NominalPlan("classifier", ((cut, hi),), (lo, cut),
                                     (unit, qty, determiner)))
    for prefix in ("该", "某"):
        if value.startswith(prefix):
            plans.append(NominalPlan("reference-determiner", ((lo+len(prefix),hi),),
                                     (lo,lo+len(prefix)),prefix))
            break
    if value.startswith("一") and hi-lo > 2 and not any(p.rule == "classifier" for p in plans):
        plans.append(NominalPlan("news-singular", ((lo+1,hi),), (lo,lo+1),1))
    if "的" not in value and not any(mark in value for mark in _JOIN_CUES):
        for cut in range(max(lo+2,hi-4),hi):
            if any(text[lo:cut].endswith(t) for t in _TITLES) and _looks_like_titled_name(text[cut:hi]):
                plans.append(NominalPlan("titled-name", ((lo,cut),), (cut,hi),text[cut:hi]))
    if "的" in value and "、" not in value:
        # Voice, polarity and modal scopes here are inherited via clause and
        # confirmed by the final validator. Only a recognized local adverb gap
        # is newly proposed below.
        for position in range(lo + 2, hi - 1):
            if text[position] == "的" and any(
                marker in text[lo:position] for marker in _RELATIVE_ADVERBS
            ):
                plans.append(NominalPlan("relative-time", ((lo, position), (position+1, hi)),
                                         (position, position+1)))
    if "的" not in value and not any(marker in value for marker in _JOIN_CUES):
        for cut in range(max(lo+1, hi-4), hi):
            if text[cut:hi] in _HEADS:
                plans.append(NominalPlan("typed-head", ((lo, cut), (cut, hi)), (cut, hi), text[cut:hi]))
    return tuple(plans)


def _source(namespace_item):
    support = getattr(namespace_item, "value", None)
    namespace = getattr(support, "namespace", None)
    return namespace if namespace in _SOURCE_NAMESPACES else (
        "COW-1.1" if namespace_item.key.startswith("OA:SCV2:SENSE:COW-1.1:") else None)


def _entity(noun):
    return noun.graph.get("kind") == "entity" and noun.graph.get("type") not in (None, "unknown", "entity")


def _common_type(left, right):
    from scvc02.teacher import TYPE_PARENTS, is_a

    tops = {kind for kind in TYPE_PARENTS if kind != "entity"
            and is_a(left, kind) and is_a(right, kind)}
    specific = sorted(kind for kind in tops if not any(other != kind and is_a(other, kind) for other in tops))
    return specific[0] if len(specific) == 1 else None


class NominalWork:
    """Keep inherited APIs and add budget-visible typed constituent transitions."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.engine._request.get(None)
        chart = request.get("sl02_nominal_chart") if request is not None else None
        if chart is None:
            chart = NominalChart()
            if request is not None:
                request["sl02_nominal_chart"] = chart
        self.sl02_nominal_chart = chart
        self.sl02_nominal_steps = 0
        self.sl02_nominal_step_limit = max(6, min(144, self.budget // 10))

    def report(self):
        report = super().report()
        chart = self.sl02_nominal_chart
        report["sl02_nominal_chart"] = {
            "shared_plans": len(chart.plans), "plan_hits": chart.hit,
            "plan_misses": chart.plan_misses, "packed_nodes": len(chart.nodes),
            "omitted_witness_edges": chart.omitted_edges, "lane_steps": self.sl02_nominal_steps,
            "lane_step_cap": self.sl02_nominal_step_limit,
        }
        return report

    def _nominal_event(self, kind, code, span, detail=None, *, count=1, limited=False):
        observer = getattr(self, "fda", None)
        if observer:
            if limited:
                observer.recorder.mark_limit("sl02_nominal")
            observer.event("sl02_nominal", kind, code, detail if observer.full else None,
                           self, span, count=count)

    def _nominal_charge(self, span, stage):
        if self.sl02_nominal_steps >= self.sl02_nominal_step_limit:
            self._nominal_event("PRUNE", "CONSTITUENT_WORK_CAP", span,
                                {"cap": self.sl02_nominal_step_limit}, limited=True)
            return False
        if not self.tick(stage):
            self._nominal_event("PRUNE", "PARSE_WORK_CAP", span, limited=True)
            return False
        self.sl02_nominal_steps += 1
        return True

    def _sl02_plans(self, lo, hi):
        chart = self.sl02_nominal_chart
        key = self.text, lo, hi
        if key in chart.plans:
            chart.hit += 1
            return chart.plans[key]
        chart.plan_misses += 1
        result = _plan(self.text, lo, hi)
        if len(chart.plans) < 4096:
            chart.plans[key] = result
        return result

    def nominal(self, lo, hi):
        from scvc02.engine import canonical

        prior = super().nominal(lo, hi)
        if hi-lo < 2 or hi-lo > 64 or self.exhausted:
            return prior
        plans = self._sl02_plans(lo, hi)
        if not plans:
            return prior
        proposed = {}
        span = lo, hi
        for plan in plans:
            if self.exhausted or not self._nominal_charge(span, "sl02_nominal_plan"):
                break
            self._nominal_event("PROPOSE", plan.rule, span,
                                {"children": plan.children, "cue": plan.cue})
            for candidate, evidence_arcs in self._materialize(plan, lo, hi):
                if not self._nominal_charge(span, "sl02_nominal_compose"):
                    break
                key = canonical(candidate.graph)
                provenance = plan.rule, plan.children, plan.cue, evidence_arcs
                self.sl02_nominal_chart.intern(self.text, span, key, provenance)
                old = proposed.get(key)
                if old is None or (candidate.certain, candidate.score) > (old.certain, old.score):
                    proposed[key] = candidate
                self._nominal_event("COMPOSE", plan.rule, span,
                                    {"graph": candidate.graph, "rule_arcs": provenance,
                                     "evidence": candidate.evidence, "certain": candidate.certain})
        if not proposed:
            return prior
        by_graph = {canonical(row.graph): row for row in prior}
        fresh = sorted(((key,row) for key,row in proposed.items() if key not in by_graph),
                       key=lambda entry: (-entry[1].certain, -entry[1].score, entry[0]))
        capacity = max(0, self.engine.sl02_nominal_cap - len(by_graph))
        for key, row in fresh[:capacity]:
            by_graph[key] = row
            self._nominal_event("RETAIN", "CONSTITUENT_CANDIDATE", span, {"graph": row.graph})
        if len(fresh) > capacity:
            self._nominal_event("PRUNE", "CONSTITUENT_RETENTION_CAP", span,
                                {"capacity":capacity, "omitted":len(fresh)-capacity},
                                count=len(fresh)-capacity,limited=True)
        return tuple(by_graph.values())

    def _materialize(self, plan, lo, hi):
        from scvc02.engine import Nominal, entity
        from scvc02.teacher import is_a

        if plan.rule == "fr01-overt-measure":
            name, typ, unit, value, bound = plan.rule_spec
            graph = entity(name, typ)
            graph["measurement"] = {"unit": unit, "ratio": list(value), "bound": bound}
            identity = "OA:FR01:NOMINAL:overt-measure:v1"
            # Values provide no individual, scope, or external fact. The
            # unchanged role checker must license the resulting type.
            yield Nominal(graph, 3, (identity,), True), (identity, unit)
            return

        if plan.rule == "relative-time":
            yield from self._temporal_relative(plan)
            return
        if plan.rule == "modifier":
            rule = plan.rule_spec
            surface = rule.surface
            source_refs = tuple(ref for sense in self.engine.source_lexemes(surface)
                                if sense.category == "ADJ" and _source(sense)
                                for ref in (*sense.evidence,sense.key))[:12]
            for noun in self.nominal(*plan.children[0])[:6]:
                if not _entity(noun) or not any(is_a(noun.graph["type"], kind) for kind in rule.types):
                    self._nominal_event("REJECT", "MODIFIER_TYPE_CONFLICT", (lo,hi),
                                        {"rule":rule.identity,"head":noun.graph})
                    continue
                graph = {**noun.graph, "modifiers":[surface,*noun.graph.get("modifiers", ())]}
                if surface in noun.graph.get("modifiers", ()):
                    continue
                if source_refs:
                    self._nominal_event("LOOKUP", "SOURCE_MODIFIER_ATTESTED", plan.cue,
                                        {"rule":rule.identity,"source_ids":source_refs})
                yield Nominal(graph,noun.score+1,(*noun.evidence,rule.identity,*source_refs),noun.certain), (rule.identity,)
            return
        if plan.rule == "classifier":
            classifier, qty, determiner = plan.rule_spec
            for noun in self.nominal(*plan.children[0])[:6]:
                if not _entity(noun) or noun.graph.get("quantity") is not None:
                    continue
                if any(is_a(noun.graph["type"], kind) for kind in _TYPES_FOR_CLASSIFIER[classifier]):
                    graph = dict(noun.graph, classifier=classifier)
                    if qty is not None:
                        graph["quantity"] = qty
                    if determiner:
                        graph["determiner"] = determiner
                    yield Nominal(graph,noun.score+1,(*noun.evidence,_RULE+"typed-classifier"),noun.certain), ()
            return
        if plan.rule in {"reference-determiner", "news-singular"}:
            for noun in self.nominal(*plan.children[0])[:6]:
                if not _entity(noun) or noun.graph.get("determiner") or noun.graph.get("quantity") is not None:
                    continue
                if plan.rule == "news-singular":
                    # News can omit a classifier before a singular venue or
                    # event name. Other numeral/bare noun combinations stay open.
                    if not any(is_a(noun.graph["type"],t) for t in ("venue","event","person")):
                        continue
                    graph=dict(noun.graph,quantity=1)
                else:
                    graph=dict(noun.graph,determiner=plan.rule_spec)
                yield Nominal(graph,noun.score,(*noun.evidence,_RULE+plan.rule),noun.certain), ()
            return
        if plan.rule == "titled-name":
            title=plan.children[0]
            for descriptor in self.nominal(*title)[:6]:
                if _entity(descriptor) and is_a(descriptor.graph["type"],"person") and descriptor.certain:
                    graph=entity(plan.rule_spec,"person")
                    graph["entity_profile"]=descriptor.graph
                    yield Nominal(graph,descriptor.score+2,(*descriptor.evidence,_RULE+"title-name"),True), (
                        descriptor.graph.get("name"),)
            return
        if plan.rule == "localizer":
            for head in self.nominal(*plan.children[0])[:6]:
                if not _entity(head) or not is_a(head.graph["type"], "location"):
                    continue
                graph = entity(head.graph["name"] + plan.rule_spec, "location", head.graph.get("modifiers", ()))
                # This is a region description, not a unique anchor for a memory relation.
                graph["uncertain"] = True
                yield Nominal(graph,head.score,(*head.evidence,_RULE+"region-localizer"),False), ()
            return
        left, right = (self.nominal(*span)[:4] for span in plan.children)
        for a, b in product(left, right):
            if not _entity(a) or not _entity(b):
                continue
            if plan.rule == "coordination":
                typ = _common_type(a.graph["type"], b.graph["type"])
                if typ is None:
                    continue
                members = [*a.graph.get("members", (a.graph,)), *b.graph.get("members", (b.graph,))]
                if len(members) > 4:
                    continue
                graph = entity(self.text[lo:hi],typ,quantity=len(members))
                graph.update(members=members, uncertain=True)
                yield Nominal(graph,max(a.score,b.score),(*a.evidence,*b.evidence,_RULE+"nominal-coordinate"),False), ()
            elif plan.rule == "typed-head":
                yield from self._typed_head(a,b,plan.rule_spec)

    def _typed_head(self, left, right, surface):
        from scvc02.engine import Nominal
        from scvc02.teacher import is_a

        a, b = left.graph, right.graph
        evidence = (*left.evidence,*right.evidence)
        if is_a(a["type"],"geography") and (
            surface in _GEOGRAPHY_HEADS and is_a(b["type"],"location")
            or surface in (_INSTITUTION_HEADS | _INSTITUTION_RELATIONS) and (is_a(b["type"],"organization") or is_a(b["type"],"venue"))
        ):
            prefix = "".join(a.get("modifiers", ())) + a["name"]
            if prefix and prefix not in b.get("modifiers", ()):
                graph = {**b,"modifiers":[prefix,*b.get("modifiers",())]}
                yield Nominal(graph,right.score+1,(*evidence,_RULE+"typed-geographic-daughter"),
                              left.certain and right.certain), ("geographic-context",)
        if surface in _INSTITUTION_RELATIONS and is_a(a["type"],"organization"):
            graph = {**b,"attributed_to":a}
            yield Nominal(graph,right.score+1,(*evidence,_RULE+"institutional-association"),
                          left.certain and right.certain), ("institutional-association",)

    def _temporal_relative(self, plan):
        from scvc02.engine import Nominal

        (lo,stop),(noun_start,hi) = plan.children
        for a,b,frame in self.frame_anchors(lo,stop):
            # Restrict to an overt two-role, postverbal-gap relative construction
            # whose event is attributable to the nominal inside the noun phrase.
            if len(frame.roles) != 2 or frame.roles[1].name not in _RELATIVE_OMITTED_THEMES:
                continue
            if self.text[b:stop] not in ("", "了", "过"):
                continue
            adv = next((term for term in _RELATIVE_ADVERBS if self.text[lo:a].endswith(term)), None)
            if not adv or a-len(adv) <= lo:
                continue
            left = self.nominal(lo,a-len(adv))[:3]
            heads = self.nominal(noun_start,hi)[:4]
            for actor, head in product(left,heads):
                if not _entity(actor) or not _entity(head) or head.graph.get("relative"):
                    continue
                if not frame.roles[0].accepts(actor.graph) or not frame.roles[1].accepts(head.graph):
                    self._nominal_event("REJECT","RELATIVE_ROLE_CONFLICT",(lo,hi),{"predicate":frame.key})
                    continue
                aspect = self.text[b:stop] or None
                option = self.finish(frame,{0:actor},"active",aspect,(),(a,b))
                if option is None:
                    continue
                relative = {"predicate":frame.key,"head_role":frame.roles[1].name,
                            "roles":option.graph["roles"],"aspect":aspect,"adverbial":adv}
                graph = {**head.graph,"relative":relative}
                refs = (*head.evidence,*option.evidence,"T:relative",_RULE+"licensed-time-relative")
                yield Nominal(graph,head.score+2,refs,actor.certain and head.certain), (
                    frame.key,(a,b),frame.roles[1].name,(lo,a-len(adv)))
