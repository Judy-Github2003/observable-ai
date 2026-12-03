"""Generalized POS-category structural rules for GSC-01 (valency-free).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: construct NP, VP, and explicit clauses purely from POS categories and
small audited functional word classes, NEVER querying legacy FRAMES or
ValencyProvider.lookup during candidate generation.
"""
from collections import defaultdict
from dataclasses import dataclass

from .polarity import (
    EXPLICIT_NEG_ADVS,
    INHERENT_NEG_VERBS,
    MODAL_WORDS,
    VOLITION_WORDS,
    analyze_contracted_modal,
    analyze_negated_degree,
    analyze_predicate_polarity,
)

RULES_VERSION = "gsc01.rules.v1"

# Audited closed functional sets (no open-class verb templates!).
ASPECT_PARTICLES = frozenset({"了", "过", "着"})
DE_ADNOMINAL = frozenset({"的"})
DE_ADVERBIAL = frozenset({"地"})
COPULAS = frozenset({"是", "就是", "不是"})
EXIST_POSS = frozenset({"有", "没有"})
PASSIVE_MARKERS = frozenset({"被"})
DISPOSAL_MARKERS = frozenset({"把", "将"})
END_PUNCT = frozenset({"。", "！", "？", "!", "?"})
COORD_CONJ = frozenset({"和", "与", "及", "以及"})
OUT_OF_SCOPE_CONJ = frozenset({"如果", "假如", "若", "虽然", "尽管", "因为", "由于", "既然", "但是", "可是", "而且", "并且", "所以", "那么"})
QUOTE_MARKS = frozenset({"“", "”", "‘", "’", "「", "」", '"', "：", ":"})
CLAUSE_COMMAS = frozenset({"，", ",", "；", ";"})

LOC_PREPS = frozenset({"在", "于", "从", "到", "往", "朝", "沿", "沿着"})
OBL_PREPS = frozenset({"向", "对", "给", "为", "替", "用", "按", "按照", "通过", "根据", "跟", "同", "由"})
ALL_PREPS = LOC_PREPS | OBL_PREPS

LOCALIZERS = frozenset({
    "前", "后", "上", "下", "里", "内", "中", "外", "旁", "旁边", "侧", "边",
    "左", "右", "东", "西", "南", "北", "面前", "上面", "下面", "里面", "外面",
    "背后", "附近", "之间", "之上", "之下", "之中", "以内", "以外", "前边", "后边",
    "左边", "右边", "上方", "下方", "底", "顶",
})

DEMONSTRATIVES_CLF = frozenset({"这", "那", "此", "该", "每", "各", "某", "哪", "另"})
DEMONSTRATIVES_BARE = frozenset({"这些", "那些", "这个", "那个", "该", "每", "各", "某", "所有", "全部", "本", "此", "这些个"})
DEMONSTRATIVES_PRON = frozenset({"这", "那", "这些", "那些", "这里", "那里", "这儿", "那儿"})
LOCATION_PRONS = frozenset({"这里", "那里", "这儿", "那儿", "此处", "彼处"})

TIME_WORDS = frozenset({
    "曾", "曾经", "已", "已经", "刚", "刚刚", "正", "正在", "马上", "立刻", "立即",
    "随即", "即将", "将要", "一直", "一向", "向来", "始终", "早已", "早就",
    "昨日", "昨天", "今日", "今天", "明日", "明天", "前天", "后天", "刚才", "今早",
    "昨晚", "上午", "中午", "下午", "晚上", "早晨", "清晨", "清早", "傍晚", "黄昏",
    "正午", "深夜", "凌晨", "周末", "去年", "今年", "明年", "上月", "本月", "下月",
    "上周", "本周", "下周", "日前", "目前", "现在", "当时", "此前", "随后", "后来",
    "近日", "近期", "经常", "常常", "总是", "偶尔", "有时", "每天", "每年", "每月",
    "每周", "夜间", "白天", "午后", "年底", "月初", "月底", "清晨", "早年", "近来",
})

DEGREE_WORDS = frozenset({
    "很", "非常", "十分", "太", "特别", "极其", "极为", "相当", "比较", "较", "较为",
    "更", "更加", "最", "最为", "略", "略微", "稍微", "颇", "挺", "蛮", "尤其",
    "格外", "越发", "有点", "有些", "不够", "不太", "不大", "不很", "不怎么", "不十分", "不算",
})

# Standard Chinese single-char classifiers (used ONLY inside NUM+CLF / DET+CLF rules).
COMMON_CLASSIFIERS = frozenset(
    "个 台 本 条 张 件 份 批 套 辆 架 艘 栋 幢 座 间 棵 株 朵 颗 粒 块 片 根 支 枝 杆 把 "
    "瓶 杯 碗 盘 盒 箱 袋 包 桶 罐 堆 排 行 列 组 队 群 项 笔 宗 起 场 次 遍 趟 顿 阵 声 "
    "句 段 篇 章 页 字 位 名 员 户 家 所 处 站 点 期 届 轮 级 层 步 度 类 种 款 型 截 节 "
    "枚 副 双 对 匹 头 只 尾 羽 峰 尊 门 盏 扇 面 堵 顶 领 具 册 卷 封 串 束 簇 捆 管 "
    "筐 篮 碟 壶 股 缕 丝 滴 汪 番 回 道 路 线 班 幅".split()
)

DIGIT_CHARS = frozenset("零〇一二两三四五六七八九十百千万亿0123456789半几数")

# Strict closed-class tokens that should never hallucinate unrelated open POS readings.
STRICT_CLOSED = {
    "的": {"DE"},
    "地": {"DEADV"},
    "得": set(),  # resultative/degree complement marker outside current simple clause scope
    "了": {"ASP"},
    "过": {"ASP"},
    "着": {"ASP"},
    "被": {"BEI"},
    "把": {"BA", "CLF"},
    "向": {"PREP"},
    "从": {"PREP"},
    "按照": {"PREP"},
    "根据": {"PREP"},
    "通过": {"PREP", "VERB"},
    "在": {"PREP", "VERB"},
    "是": {"COP"},
    "就是": {"COP"},
    "不是": {"COP"},
    "有": {"EXV"},
    "没有": {"EXV", "NEG"},
    "不": {"NEG"},
    "没": {"NEG"},
    "未": {"NEG"},
    "未曾": {"NEG"},
    "并未": {"NEG"},
    "并不": {"NEG"},
    "并非": {"NEG"},
    "别": {"NEG"},
    "勿": {"NEG"},
    "从未": {"NEG"},
    "尚未": {"NEG"},
    "光": {"N", "ADV"},  # mirrors SSE-02 CLOSED_TOKEN_POS so 床前明月光 doesn't hallucinate ADJ/VERB
}

# Pure scope/discourse adverbs that are ADVERBIAL rather than MANNER even if dictionary has noisy ADJ.
PURE_ADVERBIALS = frozenset({
    "也", "都", "就", "才", "只", "仅", "仅仅", "又", "再", "还", "仍", "仍然", "依旧",
    "却", "竟", "竟然", "居然", "果然", "难道", "偏偏", "几乎", "简直", "至少", "至多",
    "大约", "大概", "或许", "也许", "必定", "必然", "一定", "肯定", "确实", "的确",
    "其实", "究竟", "到底", "终于", "总算", "恰好", "刚好", "正好", "顺便", "同样",
    "一起", "一同", "一齐", "相互", "互相", "彼此", "各自", "纷纷", "陆续", "逐渐",
})


@dataclass(frozen=True)
class Rule:
    key: str
    lhs: str
    rhs: tuple
    head: int
    roles: tuple
    kind: str
    weight: float = 0.0
    description: str = ""


def _r(key, lhs, rhs, head, roles, kind, weight=0.0, desc=""):
    return Rule(key, lhs, tuple(rhs.split()), head, tuple(roles.split()), kind, weight, desc)


RULES = (
    # --- Nominal phrase (NP) rules ---
    _r("gsc-np-atom", "NP", "N", 0, "head", "NP", 0.0, "atomic noun/pronoun/proper-noun"),
    _r("gsc-qp-num-clf", "QP", "NUM CLF", 0, "num clf", "MOD", 0.12, "numeral + classifier"),
    _r("gsc-dp-det-clf", "DP", "DET CLF", 0, "det clf", "MOD", 0.14, "demonstrative + classifier"),
    _r("gsc-dp-det-qp", "DP", "DET QP", 0, "det qp", "MOD", 0.16, "demonstrative + numeral + classifier"),
    _r("gsc-dp-det-bare", "DP", "DET_BARE", 0, "det", "MOD", 0.02, "standalone plural/universal determiner"),
    _r("gsc-np-det", "NP", "DP NP", 1, "demonstrative head", "NP", 0.10, "demonstrative-modified NP"),
    _r("gsc-np-qty", "NP", "QP NP", 1, "quantity head", "NP", 0.10, "quantity-modified NP"),
    _r("gsc-ap-deg-adj", "ADJ", "DEG ADJ", 1, "degree head", "ADJ", 0.05, "degree-modified adjective"),
    _r("gsc-ap-adj-de", "APD", "ADJ DE", 0, "adj marker", "MOD", 0.12, "adjective + 的"),
    _r("gsc-np-adj-de", "NP", "APD NP", 1, "attribute head", "NP", 0.12, "marked attributive adjective + NP"),
    _r("gsc-np-adj-bare", "NP", "ADJ NP", 1, "attribute head", "NP", -0.06, "bare attributive adjective + NP"),
    _r("gsc-owner-de", "OWN", "NP DE", 0, "possessor marker", "MOD", 0.10, "possessor NP + 的"),
    _r("gsc-np-owner", "NP", "OWN NP", 1, "possessor head", "NP", 0.14, "possessor-modified NP"),
    _r("gsc-np-noun-attr", "NP", "N NP", 1, "attribute head", "NP", -0.42, "bare common noun attribute + NP"),
    _r("gsc-np-loc", "NP", "NP LOC", 0, "head localizer", "NP", 0.12, "NP + localizer (location phrase)"),
    _r("gsc-np-join-l", "NP_J", "NP JOIN", 0, "left marker", "MOD", 0.0, "NP + coordinating conjunction"),
    _r("gsc-np-coord", "NP", "NP_J NP", 0, "left right", "NP", -0.08, "coordinated NP"),

    # --- Prepositional & adverbial phrase rules ---
    _r("gsc-pp-prep-np", "PP", "PREP NP", 1, "prep np", "PP", 0.12, "preposition + NP"),
    _r("gsc-adv-adj-de", "ADVP", "ADJ DEADV", 0, "head marker", "MOD", 0.14, "adjective + 地 (manner)"),
    _r("gsc-adv-adv-de", "ADVP", "ADV DEADV", 0, "head marker", "MOD", 0.12, "adverb + 地 (manner)"),

    # --- Predicate core (V, COP_P, EXV_P) rules (VALENCY-FREE) ---
    _r("gsc-v-verb", "V", "VERB", 0, "head", "PRED", 0.0, "verbal predicate head"),
    _r("gsc-v-adj", "V", "ADJ", 0, "head", "PRED", -0.10, "adjectival predicate head"),
    _r("gsc-v-aspect", "V", "V ASP", 0, "head aspect", "PRED", 0.14, "predicate + aspect particle 了/过/着"),
    _r("gsc-v-neg", "V", "NEG V", 1, "negation head", "PRED", 0.12, "negation + predicate"),
    _r("gsc-v-vol", "V", "VOL V", 1, "volition head", "PRED", 0.14, "volition auxiliary + verbal predicate"),
    _r("gsc-v-mod", "V", "MOD V", 1, "modal head", "PRED", 0.12, "modal auxiliary + predicate"),
    _r("gsc-v-negmod", "V", "NEGMOD V", 1, "negmod head", "PRED", 0.14, "contracted negated modal/volition + predicate"),
    _r("gsc-v-time", "V", "TIME V", 1, "time head", "PRED", 0.08, "time adverbial + predicate"),
    _r("gsc-v-deg", "V", "DEG V", 1, "degree head", "PRED", 0.10, "degree adverb + predicate"),
    _r("gsc-v-advp", "V", "ADVP V", 1, "manner head", "PRED", 0.12, "marked manner ADVP + predicate"),
    _r("gsc-v-manner-adj", "V", "ADJ_ADV V", 1, "manner head", "PRED", 0.02, "bare manner adjective/adverb + verb"),
    _r("gsc-v-adv", "V", "ADV V", 1, "adverbial head", "PRED", 0.04, "general adverb + predicate"),
    _r("gsc-v-pp-pre", "V", "PP V", 1, "pp head", "PRED", 0.10, "pre-verbal PP + verb"),
    _r("gsc-v-pp-post", "V", "V PP", 0, "head pp", "PRED", 0.06, "post-verbal locative PP"),

    # --- Copula & Existential/Possessive heads (allow negation/time/modal/adv prefixes) ---
    _r("gsc-cop-base", "COP_P", "COP", 0, "head", "PRED", 0.08, "copula predicate head"),
    _r("gsc-cop-neg", "COP_P", "NEG COP_P", 1, "negation head", "PRED", 0.10, "negated copula"),
    _r("gsc-cop-time", "COP_P", "TIME COP_P", 1, "time head", "PRED", 0.06, "time + copula"),
    _r("gsc-cop-adv", "COP_P", "ADV COP_P", 1, "adverbial head", "PRED", 0.04, "adverb + copula"),
    _r("gsc-cop-mod", "COP_P", "MOD COP_P", 1, "modal head", "PRED", 0.08, "modal + copula"),

    _r("gsc-exv-base", "EXV_P", "EXV", 0, "head", "PRED", 0.08, "existential/possessive predicate head"),
    _r("gsc-exv-neg", "EXV_P", "NEG EXV_P", 1, "negation head", "PRED", 0.08, "negated existential/possessive"),
    _r("gsc-exv-time", "EXV_P", "TIME EXV_P", 1, "time head", "PRED", 0.06, "time + existential/possessive"),
    _r("gsc-exv-adv", "EXV_P", "ADV EXV_P", 1, "adverbial head", "PRED", 0.04, "adverb + existential/possessive"),
    _r("gsc-exv-mod", "EXV_P", "MOD EXV_P", 1, "modal head", "PRED", 0.08, "modal + existential/possessive"),
    _r("gsc-exv-vol", "EXV_P", "VOL EXV_P", 1, "volition head", "PRED", 0.08, "volition + possessive"),

    # --- Verb Phrase (VP) rules (VALENCY-FREE) ---
    _r("gsc-vp-obj", "VP", "V NP", 0, "predicate object", "VP", 0.22, "verbal predicate + direct object"),
    _r("gsc-vp-cop", "VP", "COP_P NP", 0, "predicate object", "VP", 0.24, "copula + nominal complement"),
    _r("gsc-vp-exist", "VP", "EXV_P NP", 0, "predicate object", "VP", 0.24, "existential/possessive + object"),
    _r("gsc-vp-pp-post", "VP", "VP PP", 0, "vp pp", "VP", 0.08, "VP + post-object locative PP"),

    # --- Passive (被) and Disposal (把) voice constructions ---
    _r("gsc-ba-np", "BA_NP", "BA NP", 1, "marker theme", "MOD", 0.10, "把 + fronted object"),
    _r("gsc-vp-ba", "VP", "BA_NP V", 1, "theme_pp predicate", "VP", 0.24, "disposal 把 VP"),
    _r("gsc-bei-np", "BEI_NP", "BEI NP", 1, "marker agent", "MOD", 0.10, "被 + agent NP"),
    _r("gsc-vp-bei-agent", "VP", "BEI_NP V", 1, "agent_pp predicate", "VP", 0.24, "passive 被 + agent + V"),
    _r("gsc-vp-bei-bare", "VP", "BEI V", 1, "marker predicate", "VP", 0.18, "short passive 被 + V"),
    _r("gsc-vp-voice-neg", "VP", "NEG VP", 1, "negation vp", "VP", 0.10, "negation before 把/被 VP"),
    _r("gsc-vp-voice-time", "VP", "TIME VP", 1, "time vp", "VP", 0.08, "time before 把/被 VP"),
    _r("gsc-vp-voice-mod", "VP", "MOD VP", 1, "modal vp", "VP", 0.10, "modal before 把/被 VP"),
    _r("gsc-vp-voice-vol", "VP", "VOL VP", 1, "volition vp", "VP", 0.10, "volition before 把/被 VP"),
    _r("gsc-vp-voice-adv", "VP", "ADV VP", 1, "adverbial vp", "VP", 0.04, "adverb before 把/被 VP"),

    # --- Clause rules ---
    _r("gsc-clause-svo", "CLAUSE", "NP VP", 1, "subject vp", "CLAUSE", 0.26, "subject + VP (SVO/copula/exist/poss/ba/bei)"),
    _r("gsc-clause-sv", "CLAUSE", "NP V", 1, "subject predicate", "CLAUSE", 0.08, "subject + V (intransitive or property)"),
    _r("gsc-clause-time-front", "CLAUSE", "TIME CLAUSE", 1, "time clause", "CLAUSE", 0.05, "clause-initial time adverbial"),
    _r("gsc-clause-pp-front", "CLAUSE", "PP CLAUSE", 1, "pp clause", "CLAUSE", 0.03, "clause-initial locative PP"),
    _r("gsc-clause-end", "CLAUSE", "CLAUSE END", 0, "clause punct", "CLAUSE", 0.04, "clause + terminal punctuation"),
)

RULE_BY_KEY = {r.key: r for r in RULES}
BY_RHS = defaultdict(list)
for _rule in RULES:
    BY_RHS[_rule.rhs].append(_rule)


def _pos_bonus(token, pos):
    """Score a POS choice smoothly using SSE-02 independent POS evidence (no legacy grammar)."""
    bonus = 0.0
    ctx = token.get("pos_contextual")
    lex = token.get("pos_lexical_top1")
    conf = float(token.get("pos_confidence") or 0.5)
    scores = token.get("pos_context_scores") or {}
    if token.get("pos_forced"):
        return 0.6 if pos == token["pos_forced"] else -5.0
    if pos == ctx:
        bonus += 0.28 + 0.22 * max(0.0, min(1.0, conf))
    if pos == lex:
        bonus += 0.14
    if pos in scores and isinstance(scores[pos], (int, float)):
        bonus += 0.08 * max(-3.0, min(3.0, float(scores[pos])))
    return bonus


def _is_classifier_token(token):
    w = token["surface"]
    if w in DIGIT_CHARS:
        return False
    if "classifier" in token.get("subclasses", ()) or "classifier" in token.get("semantic_types", ()):
        return True
    if w in COMMON_CLASSIFIERS:
        return True
    return False


def _is_manner_candidate(token):
    """Lexical criterion for manner adverbials (e.g. 实地, 认真, 仔细, 迅速)."""
    w = token["surface"]
    if w in PURE_ADVERBIALS or w in TIME_WORDS or w in DEGREE_WORDS or w in EXPLICIT_NEG_ADVS:
        return False
    if "manner" in token.get("semantic_types", ()):
        return True
    cands = set(token.get("pos_candidates", ()))
    # In Chinese, manner modifiers before verbs characteristically carry ADJ alongside ADV/NOUN.
    if "ADJ" in cands and len(w) >= 2:
        return True
    return False


def leaf_options(token, *, stem_lookup=None):
    """Generate bounded, auditable syntactic leaf categories for one adapted SSE-02 token.

    Never looks up legacy FRAMES or ValencyProvider!
    """
    w = token["surface"]
    forced = token.get("pos_forced")
    cands = set(token.get("pos_candidates", ())) - {"X", None}
    ctx = token.get("pos_contextual")
    if ctx and ctx != "X":
        cands.add(ctx)
    if forced:
        cands = {forced}

    sem_types = set(token.get("semantic_types", ()))
    is_loc_noun = bool(sem_types & {"location", "place", "geographical-location", "region"}) or w in LOCATION_PRONS
    allowed_closed = STRICT_CLOSED.get(w)

    out = {}

    def add(cat, pos, weight=1.0, features=None):
        if allowed_closed is not None and cat not in allowed_closed:
            return
        if forced is not None and pos != forced:
            # Allow closed functional category if its standard UD tag matches forced tag
            # (e.g., COP=VERB/AUX, CLF=NOUN/NUM, LOC=NOUN/ADP/PART, TIME=ADV/NOUN).
            compat = {
                "COP": {"VERB", "AUX"},
                "EXV": {"VERB"},
                "VOL": {"AUX", "VERB"},
                "MOD": {"AUX", "VERB", "ADV"},
                "NEG": {"ADV", "VERB", "AUX"},
                "NEGMOD": {"ADV", "AUX", "VERB"},
                "DEG": {"ADV", "ADJ"},
                "TIME": {"NOUN", "ADV"},
                "CLF": {"NOUN", "NUM", "PART"},
                "LOC": {"NOUN", "ADP", "PART"},
                "BEI": {"ADP", "AUX", "PART"},
                "BA": {"ADP", "PART"},
                "PREP": {"ADP", "VERB"},
                "ASP": {"PART", "AUX"},
                "DE": {"PART", "SCONJ"},
                "DEADV": {"PART"},
                "DET": {"DET", "PRON"},
                "DET_BARE": {"DET", "PRON"},
                "JOIN": {"CCONJ", "ADP"},
                "ADJ_ADV": {"ADJ", "ADV"},
                "END": {"PUNCT"},
            }
            if forced not in compat.get(cat, {pos}):
                return
            pos = forced
        key = (cat, pos)
        score = round(weight + _pos_bonus(token, pos), 6)
        feat = {"pos": pos, "location": is_loc_noun, "surface": w}
        if features:
            feat.update(features)
        prev = out.get(key)
        if prev is None or score > prev[2]:
            out[key] = (cat, pos, score, feat)

    # 1. Punctuation
    if w in END_PUNCT:
        add("END", "PUNCT", 1.1)
        return sorted(out.values(), key=lambda x: (-x[2], x[0], x[1]))
    if w in QUOTE_MARKS or w in CLAUSE_COMMAS or (forced == "PUNCT" and w not in END_PUNCT):
        return []

    # 2. Closed functional markers (priority)
    if w in DE_ADNOMINAL:
        add("DE", "PART", 1.2)
    if w in DE_ADVERBIAL:
        add("DEADV", "PART", 1.2)
    if w in ASPECT_PARTICLES:
        add("ASP", "PART", 1.2)
    if w in COPULAS:
        pol = analyze_predicate_polarity(w, "VERB", stem_lookup=stem_lookup)
        add("COP", "VERB", 1.25, {"inherent_negation": bool(pol and pol["status"] == "NEGATED"), "polarity": pol})
    if w in EXIST_POSS:
        pol = analyze_predicate_polarity(w, "VERB", stem_lookup=stem_lookup)
        add("EXV", "VERB", 1.22, {"inherent_negation": bool(pol and pol["status"] == "NEGATED"), "polarity": pol})
    if w in EXPLICIT_NEG_ADVS:
        add("NEG", "ADV", 1.22, {"negator": w})
    if w in PASSIVE_MARKERS:
        add("BEI", "ADP", 1.22)
    if w in DISPOSAL_MARKERS:
        add("BA", "ADP", 1.22)
    if w in COORD_CONJ:
        add("JOIN", "CCONJ", 1.15)
    if w in ALL_PREPS:
        add("PREP", "ADP", 1.18, {"prep_surface": w, "is_loc_prep": w in LOC_PREPS})
    if w in LOCALIZERS and (forced is None or forced in {"NOUN", "ADP", "PART"}):
        add("LOC", "NOUN", 1.16, {"location": True})

    # 3. Negated degree adverbs (不够, 不太, 不大...) & contracted negated modals (不想, 不能...)
    deg_neg = analyze_negated_degree(w, stem_lookup=stem_lookup)
    if deg_neg is not None:
        add("DEG", "ADV", 1.28, {"negated_degree": deg_neg, "mod_kind": "DEGREE"})
    neg_mod = analyze_contracted_modal(w)
    if neg_mod is not None:
        add("NEGMOD", "AUX", 1.24, {"negated_modal": neg_mod})

    # 4. Volition & modal auxiliaries
    if w in VOLITION_WORDS:
        add("VOL", "AUX", 1.24, {"scope_kind": "VOLITION"})
    if w in MODAL_WORDS:
        add("MOD", "AUX", 1.20, {"scope_kind": "MODAL"})

    # 5. Demonstratives, numerals, classifiers
    if w in DEMONSTRATIVES_CLF:
        add("DET", "DET", 1.18)
    if w in DEMONSTRATIVES_BARE:
        add("DET_BARE", "DET", 1.15)
    if w in DEMONSTRATIVES_PRON:
        add("N", "PRON", 1.08, {"is_pron": True})
    if ("NUM" in cands) or (w and set(w) <= DIGIT_CHARS and w not in {"多"}):
        add("NUM", "NUM", 1.16)
    if _is_classifier_token(token):
        add("CLF", "NOUN", 1.14)

    # 6. Time & degree adverbials
    if w in TIME_WORDS or ("time" in sem_types and w not in LOCALIZERS and w not in MODAL_WORDS):
        add("TIME", "ADV" if "ADV" in cands else "NOUN", 1.18, {"mod_kind": "TIME"})
    if w in DEGREE_WORDS and deg_neg is None:
        add("DEG", "ADV", 1.18, {"mod_kind": "DEGREE"})

    # 7. Open lexical categories from SSE-02 independent POS candidates (VALENCY-FREE!)
    # FDA-04A Repair R3: preserve PROPN/person identity on secondary NOUN leaves so proper nouns
    # (e.g. 小王 with ['PROPN','NOUN']) cannot sneak into bare common-noun modification (苹果小王).
    # Also penalize secondary VERB from contextual NOUN (e.g. classical '书=write') and secondary
    # NOUN from contextual ADJ (e.g. '旧') so spanning PHRASE_ONLY NPs beat bogus secondary clauses.
    is_contextual_propn = (ctx == "PROPN") or ("PROPN" in cands and "person" in sem_types)
    is_person_entity = "person" in sem_types

    if "PRON" in cands:
        add("N", "PRON", 1.12, {"is_pron": True, "is_person": True})
    if "PROPN" in cands:
        add("N", "PROPN", 1.10, {"is_propn": True, "is_person": is_person_entity})
    if "NOUN" in cands and w not in STRICT_CLOSED:
        noun_w = 0.58 if (ctx == "ADJ" and forced != "NOUN") else 1.04
        add("N", "NOUN", noun_w, {
            "is_common_noun": not is_contextual_propn,
            "is_propn": is_contextual_propn,
            "is_person": is_person_entity,
        })
    elif w == "光":
        add("N", "NOUN", 1.08, {"is_common_noun": True})

    if "VERB" in cands and w not in COPULAS and w not in EXIST_POSS:
        pol = analyze_predicate_polarity(w, "VERB", stem_lookup=stem_lookup)
        # Keep pure auxiliaries slightly disfavored as bare main verbs unless taking an object;
        # symmetrically penalize noisy secondary VERB/ADJ tags on strongly contextual NOUNs.
        if w in (VOLITION_WORDS | MODAL_WORDS):
            base_w = 0.88
        elif ctx == "NOUN" and forced != "VERB":
            base_w = 0.58
        else:
            base_w = 1.08
        add("VERB", "VERB", base_w, {"polarity": pol, "is_aux_verb": w in (VOLITION_WORDS | MODAL_WORDS)})

    if "ADJ" in cands and deg_neg is None:
        pol = analyze_predicate_polarity(w, "ADJ", stem_lookup=stem_lookup)
        adj_w = 0.54 if (ctx == "NOUN" and forced != "ADJ") else 1.02
        add("ADJ", "ADJ", adj_w, {"polarity": pol, "verb_competing": "VERB" in cands})
        # Manner reading for ADJ before a verb (e.g. 仔细 校对, 实地 查验, 认真 审核)
        if _is_manner_candidate(token):
            add("ADJ_ADV", "ADV" if "ADV" in cands else "ADJ", 1.04, {"mod_kind": "MANNER"})

    if "ADV" in cands and w not in EXPLICIT_NEG_ADVS and deg_neg is None and w not in DEGREE_WORDS and w not in TIME_WORDS:
        if _is_manner_candidate(token):
            add("ADJ_ADV", "ADV", 1.06, {"mod_kind": "MANNER"})
        else:
            add("ADV", "ADV", 1.02, {"mod_kind": "ADVERBIAL"})

    # 8. Provisional / truly unknown token (X) handling: never silently hallucinate certified structure
    if not out and (not cands or cands == {"X"}):
        return []

    return sorted(out.values(), key=lambda x: (-x[2], x[0], x[1]))
