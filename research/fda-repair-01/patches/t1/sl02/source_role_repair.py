"""Codex, 2026-12-02. Repair source and theme distribution at the existing role binder.

This research-only layout uses the current clause boundaries, lexical chart,
role contract and scope operators. The source slot is optional in exactly
these versioned frame signatures. A bounded construction never supplies a
nominal value by itself.
"""
from dataclasses import dataclass, replace

from solver01.constraints import RoleChoice


PREFIX = 'OA:FR01:T1:'
OVERT = 'fr01-overt-source'
CONTRACTS = {'buy': ('从', '向'), 'take': ('从',)}
_BARRIERS = frozenset('，；：。！？“”「」')


@dataclass(frozen=True, slots=True)
class SourceLayout:
    slots: tuple[tuple[str, tuple[int, int]], ...]
    aspect: str | None
    polarity: tuple[str, ...]


def registered(frame):
    return (frame.key in CONTRACTS
            and tuple((role.name, role.optional) for role in frame.roles)
            == (('agent', False), ('theme', False), ('source', True)))


def _top_markers(work, frame, lo, hi):
    return sorted((pos, marker) for marker in CONTRACTS[frame.key]
                  for pos in work.top_pivots(lo, hi, marker) if lo < pos < hi-len(marker))


def _tight_suffix(spans):
    # Prefer the existing stripped scope alternative where a suffix operator
    # is recognized. The inherited parser still receives its original views.
    return min(spans, key=lambda candidate: candidate[0])


def source_layouts(work, lo, hi, start, stop, frame):
    """Use an overt preposition as a typed daughter of a licensed frame."""
    if (not registered(frame) or not lo < start < stop < hi or hi-lo > 100
            or any(char in _BARRIERS for char in work.text[lo:hi])):
        return
    source_stop, inner_polarity = _tight_suffix(work.pre(lo, start))
    for pivot, marker in _top_markers(work, frame, lo, source_stop)[:2]:
        agent_stop, outer_polarity = _tight_suffix(work.pre(lo, pivot))
        if agent_stop <= lo:
            continue
        post = max(work.post(stop, hi), key=lambda pair: (pair[0], -pair[1]))
        right, final, aspect = post
        if not right < final:
            continue
        slots = (('agent', (lo, agent_stop)), ('source', (pivot+len(marker), source_stop)),
                 ('theme', (right, final)))
        yield SourceLayout(slots, aspect, (*outer_polarity, *inner_polarity))


def _shared_overt_span(choices):
    spans = {choice.span for choice in choices}
    if len(spans) == 1:
        return spans.pop()
    return None


def trusted_entity(value):
    return (value.certain and value.graph.get('kind') == 'entity'
            and value.graph.get('type') not in (None, 'unknown', 'entity'))


def unsplit_theme(work, frame, domains, construction, anchor):
    """Return a source-free domain only when exact complete lexical evidence wins.

    In a marker-free contiguous postverbal split, neither a truncated head nor
    the final character of the same word independently licenses a Source. Keep
    all ordinary interpretations when the combined text is not an exact,
    certain, role-accepted entity.
    """
    if (construction not in {'active', 'double-object'} or not registered(frame)
            or tuple(sorted(domains)) != (0, 1, 2) or work.exhausted):
        return None
    agent = _shared_overt_span(domains[0])
    theme = _shared_overt_span(domains[1])
    source = _shared_overt_span(domains[2])
    if not (agent and theme and source):
        return None
    left, right = sorted((theme, source))
    if not (agent[1] <= anchor[0] < anchor[1] <= left[0] < left[1] == right[0] < right[1]
            and right[1]-left[0] <= 32):
        return None
    if _top_markers(work, frame, agent[0], anchor[0]):
        return None
    lo, hi = left[0], right[1]
    surface = work.text[lo:hi]
    candidates = tuple(RoleChoice(replace(value, evidence=(*value.evidence, PREFIX+'whole-theme')), (lo, hi))
                       for value in work.nominal(lo, hi)
                       if trusted_entity(value)
                       and value.graph.get('name') == surface
                       and frame.roles[1].accepts(value.graph))
    if candidates:
        return {0: domains[0], 1: candidates[:8]}
    return None
