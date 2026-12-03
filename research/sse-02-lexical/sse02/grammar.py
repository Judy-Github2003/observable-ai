"""Codex, 2026-12-03. SSE-01 chart port with corpus valency gates and checked polarity.

The chart recurrence, construction definitions, tree replay, and admission axes
are inherited from the pinned SSE-01 source. This research copy changes lexical
leaves, role permissions, and a small number of diagnosed guards.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json

from stcn.grammar import DIGITS, MARKER, POS_ALIAS

from sse.grammar import lexical_senses as inherited_lexical_senses
from sse.grammar_rules import LOCATIVE_PREFIX, QUOTE_PAIRS, RULES

from .polarity import lexical_polarity, polarity_senses
from .valency import ValencyProvider

VERSION = "sse02.syntax.v1"


RULE_BY_KEY = {rule.key: rule for rule in RULES}
BY_RHS = defaultdict(list)
for _rule in RULES:
    BY_RHS[_rule.rhs].append(_rule)

MARKER_CATEGORIES = {
    "DE": ("DE", "PART"), "DE_ADV": ("DEADV", "PART"), "BA": ("BA", "ADP"),
    "BEI": ("BEI", "ADP"), "PREP": ("PREP", "ADP"), "LOC": ("LOC", "NOUN"),
    "ASP": ("ASP", "PART"), "NEG": ("NEG", "ADV"), "AUX": ("MODAL", "AUX"),
    "ADV": ("ADV", "ADV"), "RESULT": ("RES", "VERB"), "JOIN": ("JOIN", "CCONJ"),
    "IF": ("IF", "SCONJ"), "THEN": ("THEN", "SCONJ"), "COMMA": ("COMMA", "PUNCT"),
    "END": ("END", "PUNCT"), "Q": ("Q", "PART"), "QWORD": ("WH", "PRON"),
    "CLF": ("CLF", "NOUN"), "DET": ("DET", "DET"),
}
MARKER_REVIEW = {
    "归属未知": ("ADJ", "unknown"), "未知": ("ADJ", "unknown"),
    "狠狠": ("ADV", "manner"), "狠狠地": ("ADV", "manner"), "仍然": ("ADV", None),
    "熟": ("ADJ", "property"), "明月": ("NOUN", "thing"), "光": ("NOUN", "thing"),
    "归属": ("VERB", "event"), "家": ("NOUN", "location"), "家里": ("NOUN", "location"),
    "床前": ("NOUN", "location"), "床": ("NOUN", "artifact"),
    "桂花": ("NOUN", "thing"), "明": ("ADJ", "property"), "月光": ("NOUN", "thing"),
}
MODALITY = {
    **dict.fromkeys(("想", "愿意", "打算", "希望", "欲"), "volition"),
    **dict.fromkeys(("可能", "大概", "也许", "或许"), "hypothesis"),
    **dict.fromkeys(("会", "应该", "应当", "能", "能够", "可以", "必须", "将", "要"), "modal"),
}
LOCALIZERS = frozenset(word for word, markers in MARKER.items() if "LOC" in markers)
TIMES = frozenset("清早 黎明 傍晚 黄昏 正午 昨天 今日 今天 明天 昨日 前天 后天 刚才 今早 上午 中午 下午 晚上 早晨 清晨 昨晚 周末".split())

REVIEWED_ATTRIBUTES = frozenset("红色 绿色 蓝色 黄色 白色 黑色 银色 金色 新 旧 窄 整洁 彩色 沉重 坚硬 木质 单薄 凉爽 松软 著名 喧闹 宽敞 暖和 干燥 明亮 敏捷 鲜艳".split())
COORD_ONLY = frozenset(("然后", "却", "但是", "并且", "而且", "可是"))
LEGACY_CUES = frozenset(("欲", "兮", "焉", "矣", "吾", "汝", "之乎", "同载", "同载酒"))
PERSON_POS = frozenset(("PROPN", "PRON"))
CLOSED_TOKEN_POS = {
    "的": {"PART"}, "地": {"PART"}, "得": {"PART"}, "了": {"PART"},
    "被": {"ADP", "AUX", "PART"}, "把": {"ADP", "NOUN"}, "向": {"ADP"}, "在": {"VERB", "ADP"},
    "如果": {"SCONJ"}, "那么": {"SCONJ", "ADV"},
    "吗": {"PART"}, "呢": {"PART"}, "哪里": {"PRON", "ADV"}, "哪儿": {"PRON", "ADV"},
    "这": {"PRON", "DET"}, "那": {"PRON", "DET"}, "光": {"NOUN", "ADV"}, "明月": {"NOUN"}, "我": {"PRON"}, "你": {"PRON"}, "他": {"PRON"}, "她": {"PRON"}, "它": {"PRON"},
}
FEATURE_LIMIT = 10_000


def lexical_senses(word):
    return (*inherited_lexical_senses(word), *polarity_senses(word))


class WordContext(tuple):
    """Surface coordinates and immutable permissions for one chart/replay."""
    def __new__(cls, tokens, provider):
        value = super().__new__(cls, (token["surface"] for token in tokens))
        value.provider = provider
        value.licenses = {surface: provider.lookup(surface) for surface in set(value)}
        value.token_permissions = []
        for token in tokens:
            evidence = token.get("sense_candidates", ())
            compatible = [x for x in evidence if isinstance(x,dict)]
            grounded = any(_normalized(x.get("pos")) == "VERB" and x.get("source")
                           and x.get("confidence") not in {"unknown", "provisional", "shape"}
                           and not x["source"].endswith(("-UNKNOWN", "-SHAPE")) for x in compatible)
            nominal = any(_normalized(x.get("pos")) in {"NOUN","PROPN"} and
                          x.get("confidence") not in {"unknown", "provisional", "shape"} for x in compatible)
            value.token_permissions.append(tuple(frame for frame in value.licenses[token["surface"]]
                                                  if not frame.composition or grounded and not nominal))
        return value


def _known_review_adjective(word, sources):
    independent = {
        source.get("source") for source in sources
        if _normalized(source.get("pos")) == "ADJ" and source.get("semantic_type") == "property"
        and source.get("source")
    }
    return len(independent) >= 2 or word in REVIEWED_ATTRIBUTES or lexical_polarity(word) is not None or any(
        _normalized(source.get("pos")) == "ADJ" and (
            source.get("source") in {"STCN01-REVIEWED", "SSE01-REVIEWED-SYNTAX"}
            or (source.get("source") == "UD-GSDSIMP" and (source.get("frequency") or 0) >= 2)
        )
        for source in sources
    )


def _normalized(pos):
    return POS_ALIAS.get(pos, pos)


def _surfaces(tokens, provider):
    return WordContext(tokens, provider)


def _leaf_options(token, words):
    word = token["surface"]
    if word in LEGACY_CUES:
        return []
    sources = [x for x in token.get("sense_candidates", ()) if isinstance(x, dict)]
    sources += list(lexical_senses(word))
    contracts = words.licenses[word]
    # A real lexical VERB can generate exploratory leaves even when every
    # construction is blocked by independent argument evidence.
    verb_reading = any(_normalized(item.get("pos")) == "VERB" for item in sources) or any(
        _normalized(p.get("pos") if isinstance(p,dict) else p) == "VERB"
        for p in token.get("pos_candidates", ())
    )
    known_adjective = _known_review_adjective(word, sources)
    choices = [_normalized(x.get("pos") if isinstance(x, dict) else x) for x in token.get("pos_candidates", ())]
    choices += [_normalized(x.get("pos")) for x in sources]
    forced = _normalized(token.get("pos_selected"))
    pos_allow = {forced} if forced else {x for x in choices if x}
    if word in CLOSED_TOKEN_POS:
        pos_allow &= CLOSED_TOKEN_POS[word]
    if word in QUOTE_PAIRS or word in QUOTE_PAIRS.values() or word in ("：", ":"):
        return [(cat, "PUNCT", 1.0, {}) for condition, cat in
                ((word in QUOTE_PAIRS, "LQUOTE"), (word in QUOTE_PAIRS.values(), "RQUOTE"),
                 (word in ("：", ":"), "COLON")) if condition and (not forced or forced == "PUNCT")]

    results = {}
    types = {x.get("semantic_type", x.get("type")) for x in sources if x.get("semantic_type", x.get("type"))}
    location = bool(types & {"location", "place", "geographical-location", "region"})
    flags = {"location": location}
    closed_cat = {
        "的": {"DE"}, "地": {"DEADV"}, "得": set(), "了": {"ASP"},
        "被": {"BEI"}, "把": {"BA", "CLF"}, "向": {"PREP"},
        "如果": {"IF"}, "那么": {"THEN"}, "吗": {"Q"}, "呢": {"Q"},
        "哪里": {"WH"}, "哪儿": {"WH"}, "哪里啊": set(),
    }
    if word in {"没", "不", "未", "未曾", "并未"}:
        closed_cat[word] = {"NEG"}
    if word == "没有":
        closed_cat[word] = {"NEG", "VERB"}
    if word == "不是":
        closed_cat[word] = {"VERB"}
    if word in MODALITY:
        # A known modal can preserve a nominal reading, e.g. 会, but it
        # cannot become a neutral adverb in an otherwise complete clause.
        closed_cat[word] = {"MODAL", "N", "BA"} if word == "将" else {"MODAL", "N"}
    if word in ("谁", "什么", "哪儿", "哪里"):
        flags["wh"] = True

    def propose(cat, pos, weight=1.0, extras=None, alternate=()):
        candidate_pos = [p for p in (pos, *alternate) if p in pos_allow]
        unconstrained_marker = not forced and not candidate_pos and word in MARKER and not (set(choices) - {"X", None})
        if cat in closed_cat.get(word, {cat}) and (candidate_pos or unconstrained_marker):
            selected = candidate_pos[0] if forced and candidate_pos else pos
            results[cat, selected] = (cat, selected, weight, flags | (extras or {}))

    for pos in sorted(pos_allow):
        if pos in {"NOUN", "PROPN", "PRON"} and word not in {"谁", "什么", "哪儿", "哪里"}:
            propose("N", pos, 1.05 if pos in PERSON_POS else 1.0)
        if pos == "ADJ":
            propose("ADJ", pos, extras={"reviewed_attribute": known_adjective,
                                        "category_competition": bool(contracts) or verb_reading
                                        or "NOUN" in choices or "PROPN" in choices})
        if pos == "ADV":
            propose("ADV", pos)
        if pos == "NUM":
            propose("NUM", pos, 1.08)
        if pos == "DET":
            propose("DET", pos)
        if pos == "ADP":
            propose("PREP", pos)
    for marker in MARKER.get(word, ()):
        if marker in MARKER_CATEGORIES:
            cat, pos = MARKER_CATEGORIES[marker]
            if cat == "CLF" and word and set(word) <= DIGITS:
                continue
            alternate = {"BA": ("PART", "AUX"), "BEI": ("PART", "AUX"), "LOC": ("ADP",),
                         "MODAL": ("VERB", "ADV"), "CLF": ("NUM",), "JOIN": ("SCONJ", "ADP"),
                         "THEN": ("ADV",), "WH": ("ADV", "DET")}.get(cat, ())
            propose(cat, pos, 1.14, alternate=alternate)
    if word == "归属":
        propose("OWNFIELD", "VERB", 1.15)
    if word == "未知":
        propose("UNKNOWNAD", "ADJ", 1.15)
    if word in {"没", "不", "未", "未曾", "并未"}:
        propose("NEG", "ADV", 1.14, alternate=("AUX", "PART", "VERB"))
    if word in ("这", "那"):
        propose("N", "PRON", 1.10)
    if word in ("这里", "那里", "哪儿", "哪里"):
        propose("WH" if word.startswith("哪") else "N", "PRON", 1.14, {"location": True}, ("ADV",))
    if word in LOCATIVE_PREFIX:
        propose("PREP", "ADP", 1.16, alternate=("VERB",))
    if contracts or words.provider.mode != "legacy" and (verb_reading or forced == "VERB"):
        propose("VERB", "VERB", 1.18 if contracts else .86,
                {"qualifying_valency": bool(contracts)},
                alternate=("AUX", "ADP") if word in ("是", "在") else ())
    if word in MODALITY:
        propose("MODAL", "AUX", 1.12, {"modal_class": MODALITY[word]}, ("VERB", "ADV"))
    if word in TIMES or ("time" in types and word not in (LOCALIZERS | MODALITY.keys())):
        propose("TIME", "NOUN", 1.12, {"is_time": True}, ("ADV",))
    if word and set(word) <= DIGITS:
        propose("NUM", "NUM", 1.15)
    if "classifier" in types and not (word and set(word) <= DIGITS):
        propose("CLF", "NOUN", 1.12, alternate=("NUM",))
    if word in ("完", "碎", "坏", "开", "破", "好"):
        propose("RES", "VERB", 1.10, alternate=("ADJ",))
    if "X" in pos_allow and not results:
        # An unknown lexeme never silently becomes a complete syntactic constituent.
        return []
    return sorted(results.values(), key=lambda option: (option[0], option[1]))


def _digest(parts):
    return sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf8")).hexdigest()[:24]


@dataclass
class Node:
    cat: str
    kind: str
    rule: str
    head: int
    bounds: tuple[int, int]
    children: tuple
    bindings: dict
    features: dict
    score: float

    @property
    def id(self):
        return self.identity

    def __post_init__(self):
        self.identity = _digest((self.cat, self.kind, self.rule, self.head, self.bounds,
                                 tuple(x.id for x in self.children), self.features))

    @property
    def head_token(self):
        if not self.children:
            return self
        return next(child.head_token for child in self.children if child.bounds[0] <= self.head < child.bounds[1])

    def export(self, tokens):
        left, right = self.bounds
        return {"id": self.id, "kind": self.kind, "category": self.cat, "rule": self.rule, "head": self.head,
                "token_range": [left, right], "children": [x.id for x in self.children],
                "bindings": {key: value.id for key, value in self.bindings.items()},
                "span": [tokens[left]["span"][0], tokens[right - 1]["span"][1]], "features": self.features}


def _leaf(index, option):
    category, pos, weight, flags = option
    return Node(category, "TOKEN", "token", index, (index, index+1), (), {}, flags | {"pos": pos}, weight)


def _node_frames(words, predicate):
    return words.token_permissions[predicate.head] if predicate.head_token.cat == "VERB" else ()


def _legal_frames(words, predicate, family=None, roles=None, *, missing=None):
    roles = set(roles or ())
    return [frame for frame in _node_frames(words, predicate)
            if (family is None or frame.family in family)
            and roles <= set(frame.required).union(frame.optional)
            and (set(frame.required) <= roles if missing is None else set(frame.required) - roles == {missing})]


def _pred_data(node):
    if node.kind == "PRED":
        return node, {}, node.features
    return node.bindings["predicate"], {
        k: v for k, v in node.bindings.items() if k in {"object", "recipient", "agent", "theme", "location"}
    }, node.features


def _scope_for(pred):
    if pred.features.get("negation") or pred.features.get("inherent_negation"):
        return "negated"
    return pred.features.get("modal_class") or "asserted"


def _has_feature(nodes, key):
    return any(node.features.get(key) for node in nodes)


def _apply(spec, kids, words, weights):
    """Apply reviewed rule guards, types and role bindings to exactly its daughters."""
    if tuple(x.cat for x in kids) != spec.rhs:
        return None, "CATEGORY_MISMATCH"
    op = spec.operation
    head = kids[spec.head]
    bindings = dict(zip(spec.bindings, kids))
    flags = dict(head.features)
    if op == "verbal":
        flags = {"voice": "active", "frame_candidates": [f.family for f in _node_frames(words, head)]}
        if words[head.head] in {"没有", "不是"}:
            flags["inherent_negation"] = True
    if op == "attribute":
        # A licensed verbal lexeme needs its own independent adjectival sense.
        # Characteristically verbal sources sometimes supply unsourced ADJ tags.
        if flags.get("category_competition") and not flags.get("reviewed_attribute"):
            return None, "POS_COMPETITION_BLOCKS_UNCONFIRMED_ATTRIBUTE"
        flags = {"voice": "active", "frame_candidates": ["attribute"]}
        if polarity := lexical_polarity(words[head.head]):
            flags["inherent_negation"] = True
            flags["lexical_polarity"] = polarity
    if spec.key == "owner-marker" and kids[0].bounds[1] - kids[0].bounds[0] == 1 and (
            words[kids[0].head] in REVIEWED_ATTRIBUTES):
        return None, "ATTRIBUTIVE_SENSE_CANNOT_BIND_OWNER"
    if op == "modify":
        if spec.key == "localizer":
            flags["location"] = True
        if spec.key == "relative-np":
            flags["relative_theme"] = head.id
    if op == "nominal-coordinate":
        bindings["left"] = kids[0].bindings["head"]
        flags["location"] = all(k.features.get("location") for k in bindings.values())
    if op == "prep":
        flags["marker_form"] = words[kids[0].head]
    if op == "prep-aspect" and words[head.head] != "在":
        return None, "PREPOSITION_CANNOT_TAKE_ASPECT"
    if op == "pred-aspect":
        if flags.get("has_aspect"):
            return None, "DUPLICATE_ASPECT"
        flags["has_aspect"] = True
    if op == "prefix":
        if spec.key == "predicate-negation":
            if flags.get("negation"):
                return None, "DUPLICATE_NEGATION_BOUNDARY"
            flags["negation"] = words[kids[0].head]
        if spec.key == "predicate-modal":
            flags["modal_class"] = kids[0].features.get("modal_class", "modal")
    if op in {"attach-location", "attach-before"}:
        other = kids[1 - spec.head]
        marker = other.features.get("marker_form")
        if op == "attach-location":
            if marker not in LOCATIVE_PREFIX or flags.get("selected_location"):
                return None, "INCOMPATIBLE_LOCATION_MARKER"
            flags["selected_location"] = other.bindings["head"].id
            if spec.key == "post-object-location":
                # VP extension preserves the independently constructed valency.
                # Its head remains a child and its argument IDs remain descendants.
                bindings.update(head.bindings)
                bindings["head"] = head
        elif marker in {"向", "对", "跟"} and not flags.get("selected_recipient"):
            flags["selected_recipient"] = other.bindings["head"].id
        elif marker in {"用", "借助", "凭借"}:
            # The source NP belongs to the governed instrument PP, not to
            # a new report/complement headed by the coverb.
            bindings.pop("oblique")
            bindings["instrument"] = other
    if op == "complement":
        if flags.get("result_complement"):
            return None, "DUPLICATE_RESULT"
        flags["result_complement"] = words[kids[1].head]
    if op in {"object", "transfer-prefix", "transfer-object"}:
        pred = kids[0] if op != "transfer-object" else kids[0].bindings["predicate"]
        possible = _node_frames(words, pred)
        required = "recipient" if op == "transfer-prefix" else "object"
        if not any(required in frame.required for frame in possible):
            if op != "object" or not any("location" in frame.required and frame.family == "locative"
                                         for frame in possible):
                return None, "VALENCY_CANNOT_CONSUME_" + required.upper()
            bindings["location"] = bindings.pop("object")
        if op == "transfer-object":
            bindings["predicate"] = pred
            bindings["recipient"] = kids[0].bindings["recipient"]
    if op in {"ba", "bei"}:
        possible = _node_frames(words, kids[1])
        if not any("object" in frame.required and frame.family in {"transitive", "placement"} for frame in possible):
            return None, "VOICE_NEEDS_TRANSITIVE_FRAME"
        flags["voice"] = "ba" if op == "ba" else "passive"
        bindings["theme" if op == "ba" else "agent"] = next(
            value for key, value in kids[0].bindings.items() if key in {"theme", "agent"})
    if op in {"clause", "gap", "report-gap"}:
        predicate, arguments, pred_flags = _pred_data(kids[1])
        subject = kids[0]
        voice = pred_flags.get("voice", "active")
        bindings.update(arguments, predicate=predicate)
        if pred_flags.get("selected_location"):
            bindings["location"] = _find_id(kids[1], pred_flags["selected_location"])
        if pred_flags.get("selected_recipient"):
            bindings["recipient"] = _find_id(kids[1], pred_flags["selected_recipient"])
        if voice == "passive":
            bindings["theme"] = subject
            bindings["object"] = subject
        if voice == "ba":
            bindings["object"] = bindings["theme"]
            bindings["agent"] = subject
        actual = set(bindings).intersection(("object", "recipient", "location"))
        if op == "gap":
            matches = _legal_frames(words, predicate, {"transitive", "placement"}, actual, missing="object")
        elif op == "report-gap":
            matches = _legal_frames(words, predicate,
                                    {"report", "report-recipient", "inquiry", "clausal-complement"}, actual,
                                    missing="content")
        else:
            matches = _legal_frames(words, predicate, None, actual)
            matches = [x for x in matches if voice == "active" or x.family in {"transitive", "placement"}]
        chosen = None
        if not matches and predicate.head_token.cat == "ADJ" and op == "clause" and not actual:
            family = "attribute"
        elif not matches:
            authority = _node_frames(words, predicate)
            missing_names = sorted({role for frame in authority if frame.proves_missing_slot
                                    and actual <= set(frame.required).union(frame.optional)
                                    for role in set(frame.required) - actual})
            return None, ("MISSING_SLOT:" + ",".join(missing_names) if missing_names else
                          "VALENCY_MISMATCH" if authority else "VERB_WITHOUT_INDEPENDENT_LICENSE")
        else:
            by_location = "existential" if subject.features.get("location") else "possessive"
            chosen = next((x for x in matches if x.family == by_location), matches[0])
            family = chosen.family
        # Existential location is the surface subject and remains separately visible.
        if family == "existential":
            bindings["location"] = subject
        if family in {"intransitive", "transitive", "transfer", "placement"}:
            if voice == "active":
                bindings["agent"] = subject
            if "object" in bindings:
                bindings["theme"] = bindings["object"]
        elif family == "existential":
            bindings["theme"] = bindings["object"]
        elif family == "possessive":
            bindings["holder"] = subject
            bindings["theme"] = bindings["object"]
        elif family in {"attribute", "locative", "copula"}:
            bindings["theme"] = subject
        flags = {"voice": voice, "scope": "question" if _has_feature(bindings.values(), "wh") else _scope_for(predicate),
                 "construction": spec.key, "frame": family}
        if chosen is not None:
            flags["frame_provenance"] = {"authority": chosen.authority, "source": chosen.source,
                                         "evidence": list(chosen.evidence),
                                         "role_qualification": "construction_hypothesis",
                                         "semantic_execution_licensed": False}
            if chosen.composition:
                stem, suffix, category = chosen.composition
                flags["predicate_composition"] = {"stem":stem, "result_morpheme":suffix,
                                                  "construction":category,
                                                  "governed_role":"object"}
        if "lexical_polarity" in predicate.features:
            flags["lexical_polarity"] = predicate.features["lexical_polarity"]
        if op == "gap":
            flags["open_role"] = "object"
        if op == "report-gap":
            flags["open_role"] = "content"
    if op == "question" or op == "sentence-end" and words[kids[1].head] in {"？", "?"}:
        flags["scope"] = "question"
    if op == "condition":
        marker = kids[0]
        while "antecedent" not in marker.bindings:
            marker = marker.bindings["head"]
        bindings["antecedent"] = marker.bindings["antecedent"]
        flags = {"scope": "conditional", "construction": spec.key}
    if op == "coordinate":
        marker = kids[0]
        while "left" not in marker.bindings:
            marker = marker.bindings["head"]
        bindings["left"] = marker.bindings["left"]
        flags = {"construction": spec.key}
    if op == "quote":
        if QUOTE_PAIRS.get(words[kids[0].bindings["marker"].head]) != words[kids[1].head]:
            return None, "UNBALANCED_QUOTATION"
        bindings["content"] = kids[0].bindings["content"]
        flags = {"scope": "quoted", "construction": spec.key}
    if op == "report":
        report = kids[0].bindings.get("head", kids[0])
        bindings["report"] = report
        flags = {"scope": "embedded_complement" if report.features.get("frame") == "clausal-complement"
                 else "reported", "construction": spec.key}
    score = sum(n.score for n in kids) + spec.quality + weights.get("rule:" + spec.key, 0.0)
    node = Node(spec.lhs, spec.kind, spec.key, head.head, (kids[0].bounds[0], kids[-1].bounds[1]),
                tuple(kids), bindings, flags, score)
    return node, None


def _find_id(node, identity):
    if node.id == identity:
        return node
    return next((match for child in node.children if (match := _find_id(child, identity)) is not None), None)


def rule_registry():
    return [{
        "id": row.key, "version": VERSION, "source": SOURCE,
        "output": row.lhs, "daughters": list(row.rhs), "head_daughter": row.head,
        "bindings": list(row.bindings), "operation": row.operation,
        "examples": {"positive": row.positive, "negative": row.negative}
    } for row in RULES]


def _walk(root):
    nodes = {}
    stack = [root]
    while stack:
        node = stack.pop()
        if node.id not in nodes:
            nodes[node.id] = node
            stack.extend(reversed(node.children))
    return nodes


def _syntax(root, tokens):
    if root is None:
        return {"version": VERSION, "root": None, "nodes": [], "edges": [], "rule_ids": [],
                "coverage": {"covered": [], "uncovered": list(range(len(tokens))), "complete": False}}
    derived = _walk(root)
    rows = [n.export(tokens) for n in derived.values()]
    indices = sorted(node.head for node in derived.values() if node.rule == "token")
    missing = sorted(set(range(len(tokens))) - set(indices))
    return {"version": VERSION, "root": root.id, "nodes": rows,
            "edges": [{"source": node.id, "target": child.id, "relation": relation}
                      for node in derived.values() for relation, child in node.bindings.items()],
            "rule_ids": sorted({node.rule for node in derived.values()} - {"token"}),
            "coverage": {"covered": indices, "uncovered": missing, "complete": not missing}}


def _pos(root, size):
    selection = [None] * size
    if root:
        for n in _walk(root).values():
            if n.rule == "token":
                selection[n.head] = n.features["pos"]
    return selection


def _semantic_signature(root):
    """Ignore punctuation wrappers and equivalent inner chart derivations."""
    actor = root
    while actor.rule in {"sentence-ending", "nested-ending", "interrogative"}:
        actor = actor.bindings["head"]
    if actor.kind in {"CONDITION", "QUOTE", "COORD"}:
        children = tuple((key, child.bounds, child.features.get("scope"))
                         for key, child in actor.bindings.items() if key in
                         {"left", "right", "antecedent", "consequent", "report", "content"})
        return (actor.kind, children, root.features.get("scope"))
    roles = tuple(sorted((key, value.bounds, value.head) for key, value in actor.bindings.items()
                         if key in {"object", "subject", "agent", "theme", "predicate",
                                    "recipient", "location"}))
    return (actor.kind, root.features.get("scope"), actor.features.get("frame"), roles)


def _candidate(node, tokens):
    return {"id": node.id, "score": round(node.score, 8), "rule": node.rule,
            "range": list(node.bounds), "signature": _semantic_signature(node),
            "rules": sorted({x.rule for x in _walk(node).values()} - {"token"}),
            "pos": _pos(node, len(tokens))}


def validate_syntax(tokens, syntax, *, disabled=(), provider=None):
    """Certify a supplied tree by node-level rule replay. No search gets called."""
    if not isinstance(syntax, dict) or not isinstance(syntax.get("nodes"), list) or not tokens:
        return False, "MALFORMED_OBJECT"
    if syntax.get("version") != VERSION or len(syntax["nodes"]) > max(1024, 8 * len(tokens)):
        return False, "SYNTAX_VERSION_OR_OBJECT_LIMIT"
    expected_tokens = list(tokens)
    try:
        rows = {row["id"]: row for row in syntax["nodes"]}
        root_id = syntax["root"]
        if len(rows) != len(syntax["nodes"]) or root_id not in rows:
            return False, "MISSING_OR_DUPLICATE_NODE"
        words = _surfaces(expected_tokens, provider or ValencyProvider())
        seen, used, recomputed = set(), set(), {}

        def replay(identity):
            if identity in seen or identity in used:
                raise ValueError("CYCLIC_OR_REUSED_CHILD")
            seen.add(identity)
            row = rows[identity]
            raw_bounds = row["token_range"]
            if (not isinstance(raw_bounds, list) or len(raw_bounds) != 2
                    or any(type(x) is not int for x in raw_bounds)):
                raise ValueError("INVALID_NODE_TOKEN_RANGE")
            start, stop = raw_bounds
            if not 0 <= start < stop <= len(words):
                raise ValueError("INVALID_NODE_TOKEN_RANGE")
            if row["span"] != [expected_tokens[start]["span"][0], expected_tokens[stop - 1]["span"][1]]:
                raise ValueError("SPAN_REPLAY_MISMATCH")
            children = tuple(replay(child_id) for child_id in row["children"])
            if not children:
                if row["rule"] != "token" or stop != start + 1:
                    raise ValueError("MALFORMED_LEAF")
                option = next((opt for opt in _leaf_options(expected_tokens[start], words)
                               if opt[:2] == (row["category"], row["features"]["pos"])), None)
                if option is None:
                    raise ValueError("UNLICENSED_TOKEN_CATEGORY")
                node = _leaf(start, option)
            else:
                if children[0].bounds[0] != start or children[-1].bounds[-1] != stop or any(
                        left.bounds[1] != right.bounds[0] for left, right in zip(children, children[1:])):
                    raise ValueError("CHILDREN_DO_NOT_PARTITION_NODE")
                rule = RULE_BY_KEY[row["rule"]]
                if rule.key in disabled:
                    raise ValueError("DISABLED_REVIEWED_RULE")
                node, reason = _apply(rule, children, words, {})
                if node is None:
                    raise ValueError(reason)
            candidate = node.export(expected_tokens)
            if any(row[field] != candidate[field] for field in ("kind", "category", "head", "features")):
                raise ValueError("STRUCTURAL_FIELDS_REPLAY_MISMATCH")
            if (set(row["bindings"]) != set(candidate["bindings"]) or any(
                    recomputed[supplied].id != derived for role, supplied in row["bindings"].items()
                    if (derived := candidate["bindings"][role]) is not None)):
                raise ValueError("BINDING_REPLAY_MISMATCH")
            seen.remove(identity)
            used.add(identity)
            recomputed[identity] = node
            return node

        # Token nodes have no binding. The use of descendants for secondary
        # roles is certified via the replayed child bindings above.
        root = replay(root_id)
        if len(used) != len(rows) or root.bounds != (0, len(words)):
            return False, "ROOT_MISSING_COVERAGE"
        if root.cat not in {"CLAUSE", "DOC"} or root.features.get("open_role"):
            return False, "ROOT_IS_NOT_COMPLETE_CLAUSE"
        canonical = _syntax(root, tokens)
        if syntax.get("coverage") != canonical["coverage"] or syntax.get("rule_ids") != canonical["rule_ids"]:
            return False, "DERIVATION_METADATA_REPLAY_MISMATCH"
        supplied_edges = Counter((recomputed[edge["source"]].id, recomputed[edge["target"]].id, edge["relation"])
                                 for edge in syntax.get("edges", ()))
        canonical_edges = Counter((edge["source"], edge["target"], edge["relation"]) for edge in canonical["edges"])
        if supplied_edges != canonical_edges:
            return False, "EDGE_REPLAY_MISMATCH"
        return True, None
    except RecursionError:
        return False, "REFERENCE_RECURSION_LIMIT"
    except ValueError as error:
        return False, str(error)
    except (KeyError, TypeError, IndexError, AttributeError):
        return False, "MALFORMED_OBJECT"


def make_reference(tokens, tree_spec, *, provider=None):
    """Compile an expert's explicit tree without enumerating lexical/grammar combinations."""
    words = _surfaces(tokens, provider or ValencyProvider())

    def visit(item):
        key, *rest = item
        if type(key) is int:
            cat, pos = rest
            option = next((opt for opt in _leaf_options(tokens[key], words) if opt[:2] == (cat, pos)), None)
            if option is None:
                raise ValueError(f"unlicensed reference leaf {key}: {cat}/{pos}")
            return _leaf(key, option)
        children = tuple(visit(child) for child in rest)
        if any(left.bounds[1] != right.bounds[0] for left, right in zip(children, children[1:])):
            raise ValueError("reference children do not partition their span")
        result, reason = _apply(RULE_BY_KEY[key], children, words, {})
        if result is None:
            raise ValueError(reason)
        return result

    return _syntax(visit(tree_spec), tokens)


class Chart:
    def __init__(self, tokens, budget, width, disabled, weights, retention, provider, context_strength):
        self.tokens = tokens
        self.words = _surfaces(tokens, provider)
        self.context_strength = context_strength
        self.budget = budget
        self.width = width
        self.disabled = frozenset(disabled)
        self.weights = weights
        self.retention = retention
        self.items = defaultdict(lambda: defaultdict(list))
        self.rule_rejections = Counter()
        self.generated_rules = Counter()
        self.samples = {}
        self.counters = Counter()
        self.prune_examples = []
        self.identities = set()

    @property
    def exhausted(self):
        return self.counters["budget_exhausted"] > 0

    def offer(self, node):
        if node.id in self.identities:
            return False
        self.identities.add(node.id)
        self.counters["generated"] += 1
        self.generated_rules[node.rule] += 1
        bucket = self.items[node.bounds][node.cat]
        if len(bucket) == self.width:
            self.counters["width_pruned"] += 1
            if self.retention == "first" or (-node.score, node.id) >= (-bucket[-1].score, bucket[-1].id):
                if len(self.prune_examples) < 16:
                    self.prune_examples.append([node.id, node.rule, list(node.bounds), round(node.score, 6), "candidate"])
                return False
            removed = bucket.pop()
            if len(self.prune_examples) < 16:
                self.prune_examples.append([removed.id, removed.rule, list(removed.bounds), round(removed.score, 6), "evicted"])
            self.counters["replaced"] += 1
        bucket.append(node)
        if self.retention == "ranked":
            bucket.sort(key=lambda entry: (-entry.score, entry.id), reverse=False)
        self.counters["ever_retained"] += 1
        return True

    def propose(self, rule, children):
        if self.counters["attempted"] >= self.budget:
            self.counters["budget_exhausted"] += 1
            return None
        self.counters["attempted"] += 1
        if rule.key in self.disabled:
            reason = "DISABLED_RULE"
            new = None
        else:
            new, reason = _apply(rule, children, self.words, self.weights)
        if new is None:
            key = rule.key + ":" + reason
            self.rule_rejections[key] += 1
            self.samples.setdefault(key, [list(child.bounds) for child in children])
        return new if new is not None and self.offer(new) else None

    def close_unary(self, span):
        agenda = [node for bucket in self.items.get(span, {}).values() for node in bucket]
        for node in agenda:
            if self.exhausted:
                return
            for rule in BY_RHS.get((node.cat,), ()):
                if addition := self.propose(rule, (node,)):
                    agenda.append(addition)

    def run(self):
        for index, token in enumerate(self.tokens):
            for option in _leaf_options(token, self.words):
                leaf = _leaf(index, option)
                leaf.score += self.weights.get("pos:" + option[1] + ":" + token["surface"], 0.)
                leaf.score += self.weights.get("pos:" + option[1], 0.)
                logit = token.get("pos_context_scores", {}).get(option[1], 0.)
                if isinstance(logit, (int, float)):
                    leaf.score += self.context_strength * max(-3., min(3., logit))
                self.offer(leaf)
            self.close_unary((index, index+1))
        count = len(self.tokens)
        for size in range(2, count+1):
            for left in range(count-size+1):
                if self.exhausted:
                    return
                right = left + size
                for mid in range(left+1, right):
                    options = product(self.items.get((left, mid), {}).items(),
                                      self.items.get((mid, right), {}).items())
                    for (lc, lx), (rc, rx) in options:
                        for rule in BY_RHS.get((lc, rc), ()):
                            for children in product(lx, rx):
                                self.propose(rule, children)
                                if self.exhausted:
                                    return
                self.close_unary((left, right))

    def candidates(self):
        return sorted((node for category in ("CLAUSE", "DOC")
                       for node in self.items.get((0, len(self.tokens)), {}).get(category, ())),
                      key=lambda node: (-node.score, node.id))

    def diagnostic(self, candidates):
        return {"parser": VERSION, "retention": self.retention, "budget": self.budget,
                "width": self.width, "attempts": self.counters["attempted"],
                "generated": self.counters["generated"], "retained": sum(
                    len(bucket) for cell in self.items.values() for bucket in cell.values()),
                "rejected": dict(sorted(self.rule_rejections.items())),
                "rejection_spans": {key: self.samples[key] for key in sorted(self.samples)},
                "generated_rules": dict(self.generated_rules), "prune_examples": self.prune_examples,
                "pruned": self.counters["width_pruned"], "replaced": self.counters["replaced"],
                "truncated": self.exhausted or bool(self.counters["width_pruned"]),
                "exhausted": self.exhausted,
                "candidates": [_candidate(candidate, self.tokens) for candidate in candidates[:12]],
                "valency": [self.words.provider.explain(word) for word in dict.fromkeys(self.words)
                            if self.words.licenses[word] or any(t["surface"] == word and
                                any(option[0] == "VERB" for option in _leaf_options(t, self.words))
                                for t in self.tokens)]}


def _admission(syntax_status, result, support, reasons=(), missing=()):
    return {"syntax_status": syntax_status, "status": result, "support": support,
            "reason_codes": list(reasons), "missing_slots": list(missing)}


def _failed_admission(tokens, chart):
    words = chart.words
    if chart.exhausted:
        return _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["SEARCH_BUDGET"])
    if any(word in LEGACY_CUES for word in words):
        return _admission("INCOMPLETE", "REJECT", "UNSUPPORTED", ["LEGACY_INPUT_REQUIRES_TEACHER_NORMALIZATION"])
    if any(word in ("：", ":") for word in words) and any(word in {"呢", "吧"} for word in words):
        return _admission("INCOMPLETE", "REJECT", "UNSUPPORTED", ["INCOMPLETE_DIALOGUE_FRAGMENT"])
    if any(word in QUOTE_PAIRS or word in QUOTE_PAIRS.values() for word in words):
        # Pairing is checked here for an explicit refusal; syntactically
        # balanced but unsupported reports remain unresolved.
        stack = []
        valid = True
        for word in words:
            if stack and word == stack[-1]:
                stack.pop()
            elif word in QUOTE_PAIRS:
                stack.append(QUOTE_PAIRS[word])
            elif word in QUOTE_PAIRS.values():
                valid = False
        if stack or not valid:
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["UNBALANCED_QUOTATION"])
    stop = len(tokens)
    while stop and any(cat == "END" for cat, *_ in _leaf_options(tokens[stop-1], words)):
        stop -= 1
    full = chart.items.get((0, stop), {})
    if full.get("NP") or full.get("OWNER") or full.get("QP") or full.get("APD"):
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["NOMINAL_FRAGMENT"], ["predicate"])
    if full.get("V") or full.get("VP") or full.get("PASSVP") or full.get("VREC"):
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["NO_OVERT_SUBJECT"], ["subject"])
    if any(node.features.get("frame_provenance", {}).get("authority") in {"SSE01_REVIEWED", "TEACHER_REVIEW"}
           for node in full.get("GAP", ())):
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["REQUIRED_ARGUMENT_MISSING"], ["object"])
    if any(node.features.get("frame_provenance", {}).get("authority") in {"SSE01_REVIEWED", "TEACHER_REVIEW"}
           for category in ("REPORT","REPORTC") for node in full.get(category, ())):
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["REQUIRED_ARGUMENT_MISSING"], ["content"])
    for key, spans in chart.samples.items():
        if ":MISSING_SLOT:" in key and spans[0][0] == 0 and spans[-1][1] == stop:
            missing = key.split(":MISSING_SLOT:")[1]
            if missing:
                return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["REQUIRED_ARGUMENT_MISSING"], missing.split(","))
    if stop and not any(any(option[0] == "VERB" for option in _leaf_options(token, words))
                        for token in tokens[:stop]) and all(
            any(option[0] in {"ADJ", "N", "LOC"} for option in _leaf_options(token, words)) for token in tokens[:stop]):
        if any(option[0] == "N" for option in _leaf_options(tokens[stop-1], words)):
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["NO_OVERT_PREDICATE"], ["predicate"])
    if full.get("CONDS") or full.get("CONDSEP"):
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["REQUIRED_ARGUMENT_MISSING"], ["consequent"])
    # Reject malformed structures only when the relevant constituent boundary
    # can be demonstrated. Unsupported patterns retain UNRESOLVED.
    for index in range(1, stop):
        word = words[index]
        before = chart.items.get((0, index), {})
        after = chart.items.get((index+1, stop), {})
        if word == "把" and before.get("NP") and after.get("V"):
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["DISPOSAL_MISSING_THEME"], ["object"])
        if word == "了" and before.get("NP") and not after.get("CLAUSE") and any(
                bool(words.licenses[form]) for form in words[index+1:stop]):
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["MISPLACED_ASPECT"], ["predicate"])
        if word in COORD_ONLY and ((index == stop-1 and before.get("CLAUSE"))
                                   or (before.get("GAP") and after.get("NP"))):
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["COORDINATION_REQUIRES_CLAUSE"])
        if chart.items.get((index, stop), {}).get("APD") and before.get("GAP"):
            return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["NOMINAL_HEAD_REQUIRED"], ["object"])
    for index, word in enumerate(words[:stop-1]):
        if word == "呢" and words[index+1] in {"？", "?"} and chart.items.get((0,index), {}).get("NP"):
            reply = chart.items.get((index+2,stop), {})
            if (reply.get("VP") or reply.get("V")) and not reply.get("CLAUSE"):
                return _admission("INCOMPLETE", "REJECT", "UNSUPPORTED", ["INCOMPLETE_DIALOGUE_FRAGMENT"], ["subject"])
    if stop == 1 and words[0] in {"在哪", "在哪里", "在哪儿"}:
        return _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["NO_OVERT_SUBJECT"], ["subject"])
    no_categories = [i for i, token in enumerate(tokens) if not _leaf_options(token, words)]
    if no_categories:
        return _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["NO_REVIEWED_LEXICAL_CATEGORY"])
    if any(key.endswith(":VERB_WITHOUT_INDEPENDENT_LICENSE") for key in chart.rule_rejections):
        return _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["VERB_WITHOUT_INDEPENDENT_LICENSE"])
    if chart.counters["width_pruned"]:
        return _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["BEAM_TRUNCATED_WITHOUT_COMPLETE_STRUCTURE"])
    return _admission("UNRESOLVED", "UNRESOLVED", "UNSUPPORTED", ["NO_LICENSED_COMPLETE_STRUCTURE"])


def analyze(tokens, *, provider=None, disabled=(), budget=18000, width=7, weights=None,
            syntax_object=None, retention="ranked", context_strength=0.0):
    provider = provider or ValencyProvider()
    if not 0 <= context_strength <= 1:
        raise ValueError("context_strength must be between 0 and 1")
    if (type(budget) is not int or not 1 <= budget <= 1_000_000 or type(width) is not int
            or not 1 <= width <= 64 or retention not in {"first", "ranked"}):
        raise ValueError("Invalid chart budget, breadth or retention mode")
    tokens = tuple(tokens)
    empty = _syntax(None, tokens)
    if not tokens:
        return {"syntax": empty, "admission": _admission("INCOMPLETE", "REJECT", "SUPPORTED", ["EMPTY_INPUT"]),
                "pos_selected": [], "diagnostic": {"attempts": 0, "candidates": [], "truncated": False}}
    if syntax_object is not None:
        valid, reason = validate_syntax(tokens, syntax_object, disabled=disabled, provider=provider)
        rejected = _admission("UNRESOLVED", "REJECT", "UNKNOWN", [reason or "INVALID_REFERENCE"])
        accepted = _admission("COMPLETE", "ACCEPT", "SUPPORTED", ["VALIDATED_REFERENCE_OBJECT"])
        picks = [None] * len(tokens)
        if valid:
            for row in syntax_object["nodes"]:
                if row["rule"] == "token":
                    picks[row["head"]] = row["features"]["pos"]
        return {"syntax": syntax_object if valid else empty, "admission": accepted if valid else rejected,
                "pos_selected": picks, "diagnostic": {"attempts": 0, "candidates": [], "truncated": False,
                                 "bypassed_search": True, "admission_replay": reason or "CERTIFIED"}}
    if len(tokens) > 72:
        return {"syntax": empty, "pos_selected": [None] * len(tokens),
                "admission": _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["TOKEN_BUDGET"]),
                "diagnostic": {"attempts": 0, "candidates": [], "truncated": True, "exhausted": True}}
    chart = Chart(tokens, budget, width, disabled, weights or {}, retention, provider, context_strength)
    chart.run()
    candidates = chart.candidates()
    diagnostic = chart.diagnostic(candidates)
    root = None
    syntax = empty
    if chart.exhausted:
        admission = _failed_admission(tokens, chart)
    elif candidates:
        root = candidates[0]
        syntax = _syntax(root, tokens)
        valid, reason = validate_syntax(tokens, syntax, disabled=disabled, provider=provider)
        diagnostic["admission_replay"] = reason or "CERTIFIED"
        distinct = [other for other in candidates[1:] if root.score - other.score < 0.04
                    and _semantic_signature(root) != _semantic_signature(other)]
        if not valid:
            admission = _admission("UNRESOLVED", "UNRESOLVED", "UNKNOWN", ["INDEPENDENT_CERTIFICATION_FAILED", reason])
        elif distinct:
            admission = _admission("UNRESOLVED", "UNRESOLVED", "SUPPORTED", ["COMPETING_STRUCTURES"])
        else:
            admission = _admission("COMPLETE", "ACCEPT", "SUPPORTED", ["FULL_COVERAGE_AND_OVERT_VALENCY"])
            diagnostic["selected"] = root.id
    else:
        admission = _failed_admission(tokens, chart)
        end = len(tokens)
        if any(row[0] == "END" for row in _leaf_options(tokens[-1], chart.words)):
            end -= 1
        partials = [candidate for bucket in chart.items.get((0, end), {}).values() for candidate in bucket
                    if candidate.kind in {"NP", "PRED", "VP"}]
        if partials:
            root = max(partials, key=lambda node: node.score)
            syntax = _syntax(root, tokens)
    return {"syntax": syntax, "admission": admission, "pos_selected": _pos(root, len(tokens)),
            "diagnostic": diagnostic}
