"""Codex, 2026-12-02. Compile scoped AS-SRL frame proposals for the existing A/B search."""
from dataclasses import dataclass
from unicodedata import normalize

from .teacher import Frame, Role


SOURCE = "AS-SRL"
NAMESPACE = "AS-SRL/Chinese PropBank 1.0"
ORIGIN = "TEACHER_RULE_DERIVED"


@dataclass(frozen=True, slots=True)
class FrameMap:
    cue: str
    key: str
    role_map: tuple[tuple[str, Role], ...]
    required_shapes: tuple[tuple[str, ...], ...]
    scope: str
    positive: str
    contrast: str

    @property
    def identity(self):
        return "OA:SCVC02:MAP:AS-SRL:" + self.key

    @property
    def roles(self):
        return tuple(role for _, role in self.role_map)


# Each mapping is a teacher contract for one interpretation of one surface.
# Native ARG labels are local to that predicate and only establish attestation.
FRAME_MAPS = (
    FrameMap("出现", "emerge",
             (("ARG0", Role("location", ("location", "organization"))),
              ("ARG1", Role("theme", ("entity", "event")))),
             (("ARG0", "ARG1"),),
             "Existential occurrence with an overt domain or location",
             "教室出现了问题", "石头出现了想法"),
    FrameMap("带给", "bring-to",
             (("ARG0", Role("agent", ("social",))),
              ("ARG1", Role("theme", ("thing", "information", "property"))),
              ("ARG2", Role("recipient", ("social",)))),
             (("ARG0", "ARG1", "ARG2"),),
             "Transfer or communication with an explicit recipient",
             "老师带给学生消息", "老师带给石头消息"),
    FrameMap("提供", "provide",
             (("ARG0", Role("agent", ("social",))),
              ("ARG1", Role("theme", ("thing", "information"))),
              ("ARG2", Role("recipient", ("social",), optional=True))),
             (("ARG0", "ARG1"), ("ARG1", "ARG2")),
             "Provider and payload; optional beneficiary in a governed dative",
             "护士给学生提供资料", "书给学生提供护士"),
    FrameMap("担心", "worry",
             (("ARG0", Role("experiencer", ("social",))),
              ("ARG1", Role("content", ("proposition", "information")))),
             (("ARG0", "ARG1"),),
             "Experiencer with a proposition or informational concern",
             "老师担心学生买书", "石头担心学生买书"),
    FrameMap("预计", "forecast",
             (("ARG0", Role("speaker", ("social",))),
              ("ARG1", Role("content", ("proposition",)))),
             (("ARG0", "ARG1"),),
             "A speaker's explicit prediction, without commitment to its content",
             "记者预计学生会买书", "杯子预计学生会买书"),
    FrameMap("报道", "report-news",
             (("ARG0", Role("speaker", ("social",))),
              ("ARG1", Role("content", ("proposition", "information")))),
             (("ARG0", "ARG1"),),
             "Attributed media or speaker report",
             "记者报道学生买书", "石头报道学生买书"),
    FrameMap("否认", "deny-content",
             (("ARG0", Role("speaker", ("social",))),
              ("ARG1", Role("content", ("proposition", "information")))),
             (("ARG0", "ARG1"),),
             "Attribution of a denial; no truth or negation of the complement is derived",
             "老师否认学生买书", "书否认学生买书"),
    FrameMap("承认", "acknowledge-content",
             (("ARG0", Role("speaker", ("social",))),
              ("ARG1", Role("content", ("proposition", "information")))),
             (("ARG0", "ARG1"),),
             "Attribution of an acknowledgement; complement retains its own scope",
             "老师承认学生买书", "桌子承认学生买书"),
)
_BY_CUE = {mapping.cue: mapping for mapping in FRAME_MAPS}
FRAME_FORMS = frozenset(_BY_CUE)


def _attestation(source_contracts, mapping):
    # Restrict by source and annotation scope before inspecting native labels.
    rows = tuple(row for row in source_contracts.contracts("valency", mapping.cue)
                 if row.get("source") == SOURCE
                 and row.get("pattern", {}).get("namespace") == NAMESPACE
                 and row.get("observation_count", 0) > 0
                 and row.get("evidence"))
    matches = []
    for shape in mapping.required_shapes:
        supported = tuple(row for row in rows if set(shape).issubset(
            row["pattern"].get("native_attested_roles", ())))
        if not supported:
            return ()
        matches.extend(supported)
    return tuple(dict.fromkeys(witness for row in matches for witness in row["evidence"]))


def infer_frames(source_contracts, surface):
    """Emit a real frame for raw search only when the named native shape is attested."""
    mapping = _BY_CUE.get(normalize("NFC", surface.strip()))
    if source_contracts is None or mapping is None:
        return ()
    witnesses = _attestation(source_contracts, mapping)
    if not witnesses:
        return ()
    return (Frame(mapping.key, (mapping.cue,), mapping.roles,
                  evidence=(mapping.identity, *witnesses[:8])),)


def activation_manifest(source_contracts):
    """Describe effective contracts without loading or disclosing source examples."""
    results = []
    for mapping in FRAME_MAPS:
        frame = infer_frames(source_contracts, mapping.cue)
        results.append({
            "contract_id": mapping.identity,
            "origin": ORIGIN,
            "version": "R01",
            "profile": "zh-Hans-Mandarin-Modern",
            "scope": mapping.scope,
            "pattern": mapping.cue,
            "roles": [{"native_label": label, "internal_role": role.name,
                       "types": role.types, "optional": role.optional}
                      for label, role in mapping.role_map],
            "required_native_shapes": mapping.required_shapes,
            "output_type": "Frame[Event]",
            "operation_ref": "scvc02.source_frames.infer_frames",
            "source_namespace": NAMESPACE,
            "source_native_ids": frame[0].evidence[1:] if frame else (),
            "uncertainty": "positive training attestation and teacher-scoped candidate",
            "rights": "LOCAL_ONLY source observation; publish contract metadata only",
            "positive_example": mapping.positive,
            "contrast_example": mapping.contrast,
            "activated": bool(frame),
        })
    return results
