"""Codex, 2026-12-02: executable Mandarin scope contracts for SCVC02 R01.

Spans are half-open offsets in the parser's normalized input. Proposals carry
the arguments in semantic order and leave commitment and child parsing to the
engine. Lexical markers alone never assert their operands.
"""
from collections import defaultdict
from dataclasses import dataclass


PREFIX = "OA:SCVC02:SCOPE:"
PROFILE = "modern-mandarin"
_TRIM = frozenset("，,。；;：:！？!? \t\r\n")
_OPEN = {"“": "”", "‘": "’", "「": "」", "『": "』", "（": "）", "(": ")",
         "【": "】", "[": "]", "《": "》", "〈": "〉", '"': '"'}
_CLOSED = frozenset(_OPEN.values())


@dataclass(frozen=True, slots=True)
class ScopeContract:
    key: str
    operator: str
    heads: tuple[str, ...]
    pivots: tuple[str, ...]
    source_key: str
    reverse: bool = False
    right_cues: tuple[str, ...] = ()
    strength: int = 1

    @property
    def identity(self):
        return PREFIX + self.key


@dataclass(frozen=True, slots=True)
class ScopeProposal:
    operator: str
    left: tuple[int, int]
    right: tuple[int, int]
    source_key: str
    contract_id: str
    reverse: bool
    strength: int
    marker_spans: tuple[tuple[int, int], ...]


CONTRACTS = (
    ScopeContract("condition-explicit", "conditional", ("如果", "假如", "倘若", "要是", "若", "假若", "倘使"),
                  ("那么", "就", "则", "便", "，", "；"), "condition"),
    ScopeContract("condition-possible", "conditional", ("万一",),
                  ("那么", "就", "则", "，"), "condition"),
    ScopeContract("condition-sufficient", "sufficient_condition", ("只要",),
                  ("就", "便", "即可", "则", "，", "；"), "condition", strength=2),
    ScopeContract("condition-necessary-direct", "necessary_condition", ("只有", "惟有", "唯有"),
                  ("才", "方可", "方能", "方得"), "condition", strength=2),
    ScopeContract("condition-necessary-resumptive", "necessary_condition", ("只有", "惟有", "唯有"),
                  ("，", "；"), "condition",
                  right_cues=("才", "方可", "方能", "方得"), strength=2),
    ScopeContract("conditional-exception", "unless", ("除非",),
                  ("否则", "不然", "要不然", "，"), "condition", strength=2),
    ScopeContract("counterfactual-negative", "counterfactual", ("要不是", "若不是", "如果不是"),
                  ("那就", "就", "本会", "，"), "condition", strength=2),
    ScopeContract("cause-preposed", "cause", ("因为", "由于", "鉴于"),
                  ("所以", "因此", "因而", "从而", "故", "，", "；"), "causal"),
    ScopeContract("cause-postposed", "cause", ("",),
                  ("这是因为", "这是由于", "是因为", "是由于", "原因在于", "原因是", "因为"),
                  "causal", reverse=True),
    ScopeContract("cause-explanatory-focus", "cause", ("之所以",),
                  ("是因为", "是由于", "在于", "因为"), "causal", reverse=True, strength=2),
    ScopeContract("cause-resumptive", "cause", ("",), ("所以", "因此", "因而", "由此"), "causal"),
    ScopeContract("goal-preposed", "purpose", ("为了", "为的是"),
                  ("因而", "便", "，", "；"), "purpose", reverse=True),
    ScopeContract("goal-postposed", "purpose", ("",), ("是为了", "以便", "以求", "旨在"), "purpose"),
    ScopeContract("concession-hypothetical", "concession", ("即使", "即便", "哪怕", "纵然", "就算"),
                  ("也", "仍然", "还是", "，", "；"), "contrast", strength=2),
    ScopeContract("contrast-concessive", "contrast", ("虽然", "尽管", "虽说"),
                  ("但是", "然而", "可是", "却", "但", "仍然", "，", "；"), "contrast"),
    ScopeContract("contrast-adversative", "contrast", ("",),
                  ("但是", "然而", "可是", "相比之下", "而不是", "却", "但"), "contrast"),
    ScopeContract("time-after", "temporal_order", ("",),
                  ("之后", "以后", "过后"), "temporal", strength=2),
    ScopeContract("time-before", "temporal_order", ("",),
                  ("之前", "以前"), "temporal", reverse=True, strength=2),
    ScopeContract("time-after-preposed", "temporal_order", ("在", "等", "等到"),
                  ("之后", "以后"), "temporal", strength=2),
    ScopeContract("time-before-preposed", "temporal_order", ("在",),
                  ("之前", "以前"), "temporal", reverse=True, strength=2),
    ScopeContract("time-overlap", "simultaneous", ("",),
                  ("的时候", "的同时", "之时", "期间", "同时"), "temporal"),
    ScopeContract("time-overlap-preposed", "simultaneous", ("当", "在"),
                  ("的时候", "的同时", "时", "期间"), "temporal", strength=2),
    ScopeContract("time-ordered-marks", "temporal_order", ("先", "首先"),
                  ("随后", "再", "然后", "接着"), "temporal", strength=2),
    ScopeContract("time-narrative", "sequence", ("",),
                  ("然后", "接着", "随后", "；"), "coordination"),
    ScopeContract("conjunction", "and", ("",),
                  ("并且", "而且", "并且还", "此外", "另外"), "coordination"),
    ScopeContract("additive-simultaneous", "and", ("",), ("，同时", "。同时", "；同时"),
                  "coordination", strength=0),
    ScopeContract("disjunction", "or", ("",), ("或者", "或", "抑或"), "coordination"),
    ScopeContract("disjunction-correlative", "or", ("要么",), ("要么", "或者"), "coordination", strength=2),
    ScopeContract("negative-alternative", "otherwise", ("",), ("否则", "不然", "要不然"), "condition"),
)

_PIVOT_INDEX = defaultdict(set)
for _contract in CONTRACTS:
    for _pivot in _contract.pivots:
        _PIVOT_INDEX[_pivot[0]].add(_pivot)
_PIVOT_INDEX = {char: tuple(sorted(keys, key=lambda k: (-len(k), k)))
                for char, keys in _PIVOT_INDEX.items()}
_EXPLICIT = frozenset(pivot for c in CONTRACTS for pivot in c.pivots if pivot[0] not in _TRIM)


def top_offsets(text, lo, hi):
    """Yield positions outside balanced quotation, parentheses and title delimiters."""
    stack = []
    for index in range(lo, hi):
        char = text[index]
        if stack and char == stack[-1]:
            stack.pop()
        elif char in _OPEN:
            stack.append(_OPEN[char])
        elif not stack and char not in _CLOSED:
            yield index


def _operand(text, lo, hi):
    while lo < hi and text[lo] in _TRIM:
        lo += 1
    while hi > lo and text[hi - 1] in _TRIM:
        hi -= 1
    return lo, hi


def _lexical_collision(text, start, end, lo, hi):
    # Keep common lexical usages from splitting into false connective heads.
    marker = text[start:end]
    if marker == "或" and text.startswith("或许", start, hi):
        return True
    if marker == "但" and (text.startswith(("但愿", "但凡"), start, hi)
                           or start > lo and text[start - 1] == "不"):
        return True
    if (marker == "才" and start > lo and text[start - 1] in "人资材"
            and not text.startswith(("可以", "能", "会", "得以"), end, hi)):
        return True
    return False


def _starts_explicit_pivot(text, start, stop, pivots):
    return any(pivot in _EXPLICIT and text.startswith(pivot, start, stop) for pivot in pivots)


def proposals(text, lo, hi):
    """Propose reusable binary scope applications without inspecting child gold/answers."""
    if not 0 <= lo <= hi <= len(text):
        raise ValueError("scope bounds must be inside normalized input")
    if hi - lo < 3:
        return ()
    offsets = tuple(top_offsets(text, lo, hi))
    ending = set(offsets)
    found = defaultdict(list)
    for index in offsets:
        for marker in _PIVOT_INDEX.get(text[index], ()):
            if text.startswith(marker, index, hi) and all(
                pos in ending for pos in range(index, index + len(marker))
            ) and not _lexical_collision(text, index, index + len(marker), lo, hi):
                found[marker].append(index)

    choices = {}
    for contract in CONTRACTS:
        for head in contract.heads:
            if not text.startswith(head, lo, hi):
                continue
            content = lo + len(head)
            for pivot in contract.pivots:
                for position in found.get(pivot, ()):
                    if position <= content:
                        continue
                    boundary = position + len(pivot)
                    left = _operand(text, content, position)
                    right = _operand(text, boundary, hi)
                    if left[0] == left[1] or right[0] == right[1]:
                        continue
                    if pivot[0] in _TRIM and len(pivot) == 1 and _starts_explicit_pivot(
                        text, *right, contract.pivots
                    ):
                        continue
                    if any(text.startswith(longer, position, hi) for longer in contract.pivots
                           if len(longer) > len(pivot) and longer.startswith(pivot)):
                        continue
                    if contract.right_cues and not any(
                        index >= right[0] and text.startswith(cue, index, right[1])
                        and not _lexical_collision(text, index, index + len(cue), *right)
                        for index in offsets for cue in contract.right_cues
                    ):
                        continue
                    markers = ((lo, content),) if head else ()
                    markers += ((position, boundary),)
                    if contract.reverse:
                        left, right = right, left
                    item = ScopeProposal(contract.operator, left, right, contract.source_key, contract.identity,
                                         contract.reverse, contract.strength + int(pivot[0] not in _TRIM), markers)
                    key = (item.operator, item.left, item.right)
                    prior = choices.get(key)
                    if prior is None or prior.strength < item.strength:
                        choices[key] = item
    return tuple(sorted(choices.values(), key=lambda item: (
        -item.strength, item.marker_spans[-1], item.contract_id, item.left, item.right
    )))
