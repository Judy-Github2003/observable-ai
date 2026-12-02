"""Codex, 2026-12-02. Code-point spans and conservative normalization correspondence."""
from difflib import SequenceMatcher


def correspondence(raw, normalized):
    """Describe the actual transformation without inventing 1:1 replacement positions."""
    edits = []
    for tag, start, end, norm_start, norm_end in SequenceMatcher(
        a=raw, b=normalized, autojunk=False
    ).get_opcodes():
        edits.append({"kind": tag, "raw": [start, end], "normalized": [norm_start, norm_end],
                      "pointwise": tag == "equal"})
    return {"coordinates": "code_point_half_open", "segments": edits,
            "raw_length": len(raw), "normalized_length": len(normalized),
            "limit": "non-equal blocks are many-to-many unless the owning transform provides exact alignment"}


def from_utf16(text, span):
    """Reject a half-surrogate boundary and convert only valid UTF-16 coordinates."""
    boundaries = {0: 0}
    code_units = 0
    for index, char in enumerate(text, 1):
        code_units += 2 if ord(char) > 0xFFFF else 1
        boundaries[code_units] = index
    start, end = span
    if start > end or start not in boundaries or end not in boundaries:
        raise ValueError("not a valid UTF-16 half-open span")
    return boundaries[start], boundaries[end]
