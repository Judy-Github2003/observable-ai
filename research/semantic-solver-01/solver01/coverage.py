"""Codex, 2026-12-02. A deliberately bounded generation certificate.

A proof is scoped to explicit atomic layouts on an unmodified, closed lexical
inventory. Unknown or source-dependent segmentation remains open.
"""
from scvc02.engine import LAYOUTS, QUESTION
from scvc02.scope import proposals

from .decision import Coverage
from .recursive import additional_scopes

_CERTIFIED_LAYOUTS = {spec.key for spec in LAYOUTS} - {"ellipsis", "ellipsis-recipient", "topic-question"}


def certify(text, works, rows, exhaustive, context):
    roots = tuple(additional_scopes(text, 0, len(text)))
    if len(roots) == 1 and not context and rows and all(
        row["graph"].get("operator") == roots[0].operator
        and roots[0].contract_id in row["evidence"]
        and all(child.get("kind") == "event" for child in row["graph"].get("args", ()))
        for row in rows
    ):
        return Coverage("overt-correlative-atomic-operands/v1", True,
                        "LEXICALIZED_OPERATOR_AND_TWO_ATOMIC_OPERANDS", exhaustive)
    open_scope = set("。；？！“”") & set(text) or bool(proposals(text, 0, len(text)))
    if context or not text or open_scope or any(cue in text for cue in QUESTION):
        return Coverage(None, False, "OUTSIDE_ATOMIC_SURFACE_CONTRACT", exhaustive)
    if not rows or not all(
        row["construction"] in _CERTIFIED_LAYOUTS
        and row["graph"].get("kind") == "event"
        and all(value.get("kind") == "entity" and value.get("name") in text
                and value.get("type") not in {"unknown", "entity", None}
                and not any(value.get(key) for key in ("relative", "attributed_to", "sense"))
                for value in row["graph"]["roles"].values())
        and "T:surname-name-hypothesis" not in row["evidence"]
        for row in rows
    ):
        return Coverage(None, False, "OPEN_LEXICAL_OR_CONSTRUCTION_SPACE", exhaustive)
    if any(getattr(work, "nominal_saturation", ()) for work in works):
        return Coverage(None, False, "NOMINAL_ALTERNATIVE_BOUND_REACHED", exhaustive)
    signatures = {item.key for work in works for _, _, item in work.frame_anchors(0, len(text))}
    if not signatures or any(not work.engine.frames_by_key.get(frame) for work in works for frame in signatures):
        return Coverage(None, False, "UNREVIEWED_ATOMIC_FRAME_OR_SOURCE_COMPETITION", exhaustive)
    return Coverage("flat-atomic-event-layouts/v1", True, "OVERT_FRAME_AND_ROLE_LAYOUTS", exhaustive)
