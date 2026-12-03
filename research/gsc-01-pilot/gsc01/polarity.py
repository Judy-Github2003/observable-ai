"""Lexical-evidence and structural-rule polarity/scope detector for GSC-01.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: preserve word-internal negation (e.g. 不牢靠), split degree-negation
(e.g. 不够稳固), explicit negation (不/没/没有/未...), and volition/modal scopes
(e.g. 我想购买桂花) without adding a large hardcoded negation word table and
without mechanically negating lexicalized nouns like 不锈钢.
"""
from .adapter import stem_evidence

POLARITY_VERSION = "gsc01.polarity.v1"

# Small closed functional sets (NOT an open-class lexicon).
EXPLICIT_NEG_ADVS = frozenset({
    "不", "没", "没有", "未", "未曾", "并未", "并不", "并非",
    "别", "勿", "从未", "尚未", "毫不", "决不", "绝不", "不再",
})
INHERENT_NEG_VERBS = frozenset({"不是", "没有"})
DEGREE_BASES = frozenset({
    "够", "太", "大", "很", "十分", "非常", "怎么", "算", "那么", "多", "多么", "太够", "甚",
})
VOLITION_WORDS = frozenset({"想", "要", "愿意", "打算", "希望", "想要"})
MODAL_WORDS = frozenset({"会", "能", "能够", "可以", "应该", "应当", "必须", "可能", "将", "敢", "肯"})

# Common lexicalized non-negated function/adverbial words starting with 不 (tiny closed set).
NON_NEG_LEXICALIZED_ADVS = frozenset({"不断", "不停", "不止", "不只", "不仅", "不但", "不过", "不妨", "不料", "不然"})


def _has_pos(stem_info, wanted):
    return bool(set(stem_info.get("pos", ())) & set(wanted))


def analyze_negated_degree(surface, *, stem_lookup=None):
    """Detect split/contracted degree-negation adverbs like 不够, 不太, 不大, 不很.

    Returns a dict describing negation + degree evidence, or None if not a degree-negator.
    """
    if not surface.startswith("不") or len(surface) < 2:
        return None
    stem = surface[1:]
    if stem in DEGREE_BASES:
        info = stem_lookup(stem) if stem_lookup else {"attested": False, "pos": [], "sense_ids": []}
        return {
            "kind": "DEGREE_NEGATION",
            "surface": surface,
            "prefix": "不",
            "stem": stem,
            "scope": "NEGATION",
            "mod_kind": "DEGREE",
            "confirmed": True,
            "evidence": {"rule": "closed_degree_base", "stem_lexicon": info},
        }
    return None


def analyze_contracted_modal(surface):
    """Detect single-token negated modals/volitionals like 不想, 不能, 不会, 不愿."""
    if not surface.startswith("不") or len(surface) < 2:
        return None
    stem = surface[1:]
    if stem in VOLITION_WORDS or stem == "愿":
        return {"kind": "NEGATED_VOLITION", "surface": surface, "stem": stem,
                "scopes": ["NEGATION", "VOLITION"], "confirmed": True}
    if stem in MODAL_WORDS or stem in {"必", "用", "该"}:
        return {"kind": "NEGATED_MODAL", "surface": surface, "stem": stem,
                "scopes": ["NEGATION", "MODAL"], "confirmed": True}
    return None


def analyze_predicate_polarity(surface, pos, *, stem_lookup=None):
    """Analyze word-internal negation ONLY in predicate/adjectival/adverbial slots.

    CRITICAL SAFETY RULE:
    - Nominal slots (NOUN/PROPN/PRON, e.g. 不锈钢 in 不锈钢是材料) are NEVER negated here.
    - In ADJ/VERB predicate slots, if `surface` starts with 不 (len >= 2):
      1. Inherent negative verbs (不是, 没有) -> NEGATION (confirmed).
      2. If `stem = surface[1:]` is attested as ADJ or VERB in the frozen lexicon (or SSE-02
         reviewed polarity contract), emit confirmed NEGATION with explicit stem evidence!
         (This covers 不牢靠 via stem 牢靠:ADJ without any hardcoded word table.)
      3. If `surface` is in a predicate ADJ/VERB slot starting with 不 and `stem` is NOT
         reliably attested (and not in NON_NEG_LEXICALIZED_ADVS), mark SCOPE_UNKNOWN
         (non-asserted) rather than silently outputting an affirmative fact.
    """
    if pos in {"NOUN", "PROPN", "PRON"}:
        # Lexicalized nouns (e.g. 不锈钢) must NOT be mechanically negated.
        return None
    if surface in INHERENT_NEG_VERBS:
        return {
            "status": "NEGATED",
            "scope": "NEGATION",
            "surface": surface,
            "stem": surface[1:],
            "confirmed": True,
            "evidence": {"rule": "inherent_negative_predicate", "contract": POLARITY_VERSION},
        }
    if not surface.startswith("不") or len(surface) < 2:
        return None
    if surface in NON_NEG_LEXICALIZED_ADVS:
        return None

    stem = surface[1:]
    # Check frozen SSE-02 polarity contract first (read-only) if importable.
    sse02_hit = None
    try:
        from sse02.polarity import lexical_polarity as sse02_pol
        sse02_hit = sse02_pol(surface)
    except Exception:
        sse02_hit = None

    info = stem_lookup(stem) if stem_lookup else {"attested": False, "pos": [], "sense_ids": []}
    if sse02_hit is not None or _has_pos(info, {"ADJ", "VERB"}):
        return {
            "status": "NEGATED",
            "scope": "NEGATION",
            "surface": surface,
            "prefix": "不",
            "stem": stem,
            "confirmed": True,
            "evidence": {
                "rule": "morphological_neg_prefix_with_attested_stem",
                "contract": POLARITY_VERSION,
                "sse02_polarity": sse02_hit,
                "stem_pos": info.get("pos", []),
                "stem_sense_ids": info.get("sense_ids", []),
            },
        }

    # Cannot reliably confirm polarity of an unattested 不-prefixed predicate -> explicit SCOPE_UNKNOWN.
    return {
        "status": "SCOPE_UNKNOWN",
        "scope": "SCOPE_UNKNOWN",
        "surface": surface,
        "prefix": "不",
        "stem": stem,
        "confirmed": False,
        "evidence": {
            "rule": "unconfirmed_neg_prefix_predicate",
            "contract": POLARITY_VERSION,
            "stem_pos": info.get("pos", []),
        },
    }
