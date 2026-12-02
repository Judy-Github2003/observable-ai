"""Codex, 2026-12-02. Raw-span authority rules for SL02 session hypotheses.

The scanner proposes authority and correction scopes, never a world fact. The
runtime admission layer must still check a typed predicate, role evidence and
an unambiguous discourse slot.
"""
from dataclasses import dataclass
from enum import Enum


EPISTEMIC = (
    "未能证实", "没能证实", "尚未证实", "无法证实", "不能证实", "没有证实", "并未证实", "未获证实",
    "未能确认", "没能确认", "尚未确认", "无法确认", "不能确认", "没有确认", "并未确认", "未获确认",
    "无法证明", "未能证明", "没能证明", "没有证明", "不清楚", "尚不明确", "未获证明", "不能确定", "无法确定", "尚未确定",
    "未查实", "尚未核实", "无从核实", "未核实", "难以断定", "无法核实",
)
CORRECTION = (
    "我刚才说错了", "我说错了", "刚才说错了", "刚才记错了", "刚才报错了",
    "前面的地点记错了", "此前的位置有误", "更正一下", "纠正一下", "前面说错了", "说错了",
    "准确地说", "更正", "不对",
)
DELIMITERS = frozenset("，,；;。:：！？!?、")
REPRESENT = ("声称", "称说", "否认", "传闻", "据说", "听说", "转述", "有人说", "表示", "告知")
ATTITUDE = ("怀疑", "推测", "猜测", "未必", "可能", "大概", "也许", "或许", "不一定", "似乎",
            "有可能", "不晓得", "觉得", "估计", "不敢说", "没有把握", "未能认定")
CONDITIONAL = ("如果", "若是", "若", "倘若", "一旦", "假如", "假设", "假定", "要是", "万一",
               "只要", "只有", "除非", "即使", "哪怕", "设想")
PROSPECTIVE = ("将来", "明天", "准备", "打算", "计划", "希望", "恳请", "盼望", "以后会", "预计")
COMMAND = ("请把", "请将", "劳烦", "麻烦你", "请勿", "别把", "不要", "务必", "请勿")
DOUBLE_DENIAL = ("并非不", "不是不")
DIRECT_DENIAL = ("并非", "并没有", "并不", "没有", "未曾", "不曾", "不是", "不", "没", "未")
LOCATIVE_HEAD = ("位于", "坐落在", "存放在", "在", "留在", "放在", "置于", "放到", "移到")
REPAIR_LEADS = ("事实上", "其实", "实际上", "应该是", "正确的是", "是")
REFERENCE_TAILS = ("目前", "现在", "近日", "昨天", "今天", "昨晚", "原先", "以前", "先前", "之前",
                   "其实", "实际", "早已", "已经", "仍然", "现已", "仍", "还", "一直", "本来")
QUOTES = frozenset('“”‘’「」『』"')


class Authority(str, Enum):
    AFFIRMED = "AFFIRMED"
    DENIED = "DENIED"
    EPISTEMIC = "EPISTEMIC_NONASSERTION"
    REPORTED = "REPORTED_NONASSERTION"
    MODAL = "MODAL_OR_CONDITIONAL"
    FUTURE = "PROSPECTIVE_NONASSERTION"
    COMMAND = "COMMAND_NONASSERTION"
    QUOTED = "QUOTED_NONASSERTION"


@dataclass(frozen=True)
class Scope:
    authority: Authority
    span: tuple[int, int]
    marker: str = ""


@dataclass(frozen=True)
class Pending:
    turn: str
    targets: frozenset[str]
    # Precise (relation, subject identity, fact-time) slots from real hypotheses.
    slots: frozenset[tuple[str, str, str]] = frozenset()
    # True is retained for the original helper API. The live factory uses an
    # explicit set of last-relevant edges for unresolved references.
    broad: bool = True


def _find(text, words):
    return min(((text.find(word), -len(word), word) for word in words if word in text), default=None)


def epistemic_block(surface):
    return _find(surface, EPISTEMIC) is not None


def scope_authority(surface, offset=0):
    """Classify the supplied clause; positions are relative to the full input."""
    classifiers = ((EPISTEMIC, Authority.EPISTEMIC), (ATTITUDE, Authority.MODAL),
                   (REPRESENT, Authority.REPORTED), (PROSPECTIVE, Authority.FUTURE))
    candidates = [(*found, state) for terms, state in classifiers if (found := _find(surface, terms))]
    candidates.extend((0,-len(word),word,state) for words,state in (
        (CONDITIONAL,Authority.MODAL), (COMMAND,Authority.COMMAND)
    ) for word in words if surface.startswith(word))
    candidates.extend((i,-1,char,Authority.QUOTED) for i,char in enumerate(surface) if char in QUOTES)
    if candidates:
        i, negative_size, cue, state = min(candidates)
        return Scope(state, (offset+i, offset+i-negative_size), cue)
    for i in range(len(surface)):
        for cue in DOUBLE_DENIAL:
            if surface.startswith(cue, i) and surface.startswith(("在","位于","坐落在"), i+len(cue)):
                return Scope(Authority.AFFIRMED,(offset+i,offset+i+len(cue)),cue)
        for cue in DIRECT_DENIAL:
            if surface.startswith(cue, i) and surface.startswith(LOCATIVE_HEAD, i+len(cue)):
                return Scope(Authority.DENIED, (offset+i, offset+i+len(cue)), cue)
    return Scope(Authority.AFFIRMED, (offset,offset+len(surface)))


def repair_offset(surface):
    """Return a typed repair payload boundary. Nested reported repairs do not match."""
    for marker in CORRECTION:
        end = len(marker)
        if surface.startswith(marker) and (end == len(surface) or surface[end] in DELIMITERS):
            while end < len(surface) and surface[end] in DELIMITERS:
                end += 1
            return end
    return None


def repair_intent(surface):
    return repair_offset(surface) is not None


def strip_cues(surface, begin, end, words):
    while begin < end:
        word = next((word for word in words if surface.startswith(word, begin, end)), None)
        if word is None:
            break
        begin += len(word)
    return begin


def affected(worlds, surface):
    """Identify overt referents at the clause's subject boundary, never substrings."""
    lo = repair_offset(surface) or 0
    lo = strip_cues(surface, lo, len(surface), REPAIR_LEADS)
    hits = []
    suffixes = (*REFERENCE_TAILS, *LOCATIVE_HEAD, *DIRECT_DENIAL,
                "原来", "正确", "的位置", "的地点", "位置", "地点", "被", "搬", "改")
    for world in worlds:
        for mention in world.mentions:
            end = lo+len(mention.name)
            if surface.startswith(mention.name, lo) and (
                    end == len(surface) or surface[end] in DELIMITERS or surface.startswith(suffixes, end)):
                hits.append((len(mention.name), mention.identity))
    longest = max((length for length,_ in hits), default=0)
    return frozenset(identity for length,identity in hits if length==longest)


def blocks(pending, supports):
    """Return whether a projected answer's evidence reads a suspended slot."""
    for entry in pending:
        if not supports and (entry.broad or entry.slots or entry.targets):
            return True
        if entry.slots:
            for support in supports:
                key = (support.get("relation"), support.get("subject"), support.get("time", ""))
                if key in entry.slots:
                    return True
                # An event assertion can support timed or non-location queries.
                roles = dict(support.get("roles", ()))
                subject = roles.get("theme") or roles.get("item")
                if (support.get("predicate") in {"located","place","contain"}
                        and ("location",subject,support.get("time","")) in entry.slots):
                    return True
            continue
        if not entry.targets:
            if entry.broad:
                return True
            continue
        for support in supports:
            ids={support.get("subject"),support.get("value")}
            ids.update(value for _,value in support.get("roles",()))
            if ids & entry.targets:
                return True
    return False
