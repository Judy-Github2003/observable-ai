"""Codex, 2026-12-02. Compile occurrence topology into scoped SCVC02 frames.

The source supplies annotation identity and argument positions. Separate
teacher contracts declare semantic roles, types, and interpretation scopes.
Neither an occurrence nor a compiled frame is a world assertion.
"""
from dataclasses import dataclass
import json
from unicodedata import normalize

from scvc02.teacher import Frame, Role


SOURCE = "AS-SRL"
VERSION = "000c985a968580588176e383dd4767c2d7b2b2ab"
TRAIN_SHA256 = "9914f7bd5f00a1e1bb37ffed0278bf76585b2d28dfe6ebe99fa9b095affdfd8a"
NAMESPACE = "AS-SRL/Chinese PropBank 1.0"
CONTRACT_VERSION = "SS01-R05-v1"


@dataclass(frozen=True, slots=True)
class RoleProjection:
    label: str
    position: str
    semantic: Role


@dataclass(frozen=True, slots=True)
class PredicateProjection:
    form: str
    identity: str
    scope: str
    role_projection: tuple[RoleProjection, ...]
    minimum_documents: int = 2

    @property
    def teacher_id(self):
        return "OA:SS01:MAP:AS-SRL:" + self.identity


def _slot(label, position, name, *types):
    return RoleProjection(label, position, Role(name, types))


PREDICATE_PROJECTIONS = (
    PredicateProjection(
        "发生", "source-event-occur", "Occurrence in an overt domain or location",
        (_slot("ARG1", "left", "location", "location", "organization"),
         _slot("ARG0", "right", "theme", "event", "information", "work")),
    ),
    PredicateProjection(
        "来自", "source-origin", "Origin of an entity in an overt place or institution",
        (_slot("ARG0", "left", "theme", "entity"),
         _slot("ARG1", "right", "source", "location", "organization")),
    ),
    PredicateProjection(
        "宣布", "source-announce", "Public speech with an explicit informational or clausal message",
        (_slot("ARG0", "left", "speaker", "social"),
         _slot("ARG1", "right", "content", "information", "proposition")),
    ),
    PredicateProjection(
        "公布", "source-publish", "Publishing an informational object",
        (_slot("ARG0", "left", "speaker", "social"),
         _slot("ARG1", "right", "content", "information")),
    ),
    PredicateProjection(
        "召开", "source-convene", "Calling an overt meeting or other formal event",
        (_slot("ARG0", "left", "agent", "social"),
         _slot("ARG1", "right", "theme", "work", "event")),
    ),
    PredicateProjection(
        "参加", "source-attend", "Participation in an overt organized activity",
        (_slot("ARG0", "left", "agent", "social"),
         _slot("ARG1", "right", "theme", "work", "event")),
    ),
    PredicateProjection(
        "引起", "source-bring-about", "An overt event or entity gives rise to an outcome",
        (_slot("ARG0", "left", "cause", "entity", "proposition"),
         _slot("ARG1", "right", "result", "abstract", "event")),
    ),
    PredicateProjection(
        "鼓励", "source-encourage", "An overt speaker encourages another person to act",
        (_slot("ARG0", "left", "speaker", "social"),
         _slot("ARG1", "right", "recipient", "social"),
         _slot("ARG2", "right", "action", "proposition")),
        minimum_documents=1,
    ),
    PredicateProjection(
        "提醒", "source-remind", "An overt speaker reminds another person of a course of action",
        (_slot("ARG0", "left", "speaker", "social"),
         _slot("ARG1", "right", "recipient", "social"),
         _slot("ARG2", "right", "action", "proposition")),
        minimum_documents=1,
    ),
)
_BY_FORM = {contract.form: contract for contract in PREDICATE_PROJECTIONS}
NATIVE_FORMS = frozenset(_BY_FORM)
NATIVE_PIVOTAL = frozenset({"source-encourage", "source-remind"})


@dataclass(frozen=True, slots=True)
class Attestation:
    record_id: str
    evidence: tuple[str, ...]
    document_key: str


def _span(value):
    lo, hi = value.get("start"), value.get("end")
    if value.get("basis") != "unicode-codepoint-0-half-open":
        return None
    return (lo, hi) if type(lo) is int and type(hi) is int and 0 <= lo < hi else None


def native_attestation(contract, occurrence):
    """Check the exact corpus release, split, predicate, and native role positions."""
    if (occurrence.get("content_origin") != "SOURCE_NORMALIZED"
            or occurrence.get("record_kind") != "PREDICATE_OCCURRENCE"):
        return None
    lineage = [
        member for member in occurrence.get("source_lineage", ())
        if member.get("source_id") == SOURCE
        and member.get("source_version") == VERSION
        and member.get("source_split") == "train"
        and member.get("source_file_sha256") == TRAIN_SHA256
        and member.get("native_record_id")
    ]
    if len(lineage) != 1:
        return None
    payload = occurrence.get("semantic_payload", {})
    if payload.get("annotation_scheme") != NAMESPACE or payload.get("predicate") != contract.form:
        return None
    anchor = _span(payload.get("predicate_span", {}))
    if anchor is None:
        return None
    core = [
        (value.get("native_role"), _span(value.get("span", {})))
        for value in payload.get("roles", ())
        if value.get("native_role", "").startswith("ARG")
        and value["native_role"][3:].isdigit()
    ]
    labels = {role.label for role in contract.role_projection}
    # With a duplicate or unexpected core role the native occurrence cannot
    # distinguish the reviewed construction from an alternative reading.
    if len(core) != len(labels) or {label for label, _ in core} != labels:
        return None
    bounds = dict(core)
    before, after = anchor
    previous = {side: 0 for side in ("left", "right")}
    for slot in contract.role_projection:
        span = bounds[slot.label]
        if span is None:
            return None
        lo, hi = span
        if lo < previous[slot.position]:
            return None
        if not (hi <= before if slot.position == "left" else lo >= after):
            return None
        previous[slot.position] = hi
    refs = tuple(ref for ref in occurrence.get("evidence_ids", ())
                 if isinstance(ref, str) and ref.startswith("OA:SC02:EVIDENCE:"))
    record_id = occurrence.get("record_id")
    document_key = payload.get("text_sha256")
    if not refs or not record_id or not document_key:
        return None
    return Attestation(record_id, refs, document_key)


class SourceFrameContracts:
    """Read-only extension of SCVC02 source contracts for native frame proposals."""

    def __init__(self, existing_sources, *, enabled=True):
        self.existing = existing_sources
        self.enabled = (enabled and existing_sources is not None
                        and existing_sources.parent is not None
                        and SOURCE not in existing_sources.disabled)
        self._witnesses = {}

    def witnesses(self, surface):
        contract = _BY_FORM.get(surface)
        if not self.enabled or not contract:
            return ()
        if surface in self._witnesses:
            return self._witnesses[surface]
        distinct_documents = {}
        rows = self.existing.parent.execute(
            "SELECT body FROM knowledge WHERE query=? AND source=? "
            "AND kind='PREDICATE_OCCURRENCE' AND origin='SOURCE_NORMALIZED' ORDER BY id",
            (surface, SOURCE),
        )
        for (serialized,) in rows:
            attestation = native_attestation(contract, json.loads(serialized))
            if attestation is not None:
                distinct_documents.setdefault(attestation.document_key, attestation)
        result = tuple(distinct_documents.values())
        self._witnesses[surface] = result
        return result

    def frames(self, surface):
        surface = normalize("NFC", surface.strip())
        contract = _BY_FORM.get(surface)
        if contract is None:
            return ()
        matching = self.witnesses(surface)
        if len(matching) < contract.minimum_documents:
            return ()
        return (Frame(contract.identity, (contract.form,),
                      tuple(slot.semantic for slot in contract.role_projection),
                      evidence=(contract.teacher_id, *(ref for match in matching[:6]
                                                       for ref in match.evidence))),)

    def manifest(self, *, include_witness_ids=False):
        """List activation metadata; private witnesses can be included locally."""
        result = []
        for contract in PREDICATE_PROJECTIONS:
            witnesses = self.witnesses(contract.form)
            frame = self.frames(contract.form)
            item = {
                "form": contract.form,
                "predicate": contract.identity,
                "teacher_contract": contract.teacher_id,
                "contract_version": CONTRACT_VERSION,
                "contract_origin": "TEACHER_RULE_DERIVED",
                "scope": contract.scope,
                "source_origin": "SOURCE_NORMALIZED",
                "source": SOURCE,
                "source_version": VERSION,
                "source_namespace": NAMESPACE,
                "split": "train",
                "file_sha256": TRAIN_SHA256,
                "witness_documents": len(witnesses),
                "minimum_documents": contract.minimum_documents,
                "roles": [{"native": slot.label, "anchor_side": slot.position,
                           "name": slot.semantic.name, "types": slot.semantic.types}
                          for slot in contract.role_projection],
                "activated": bool(frame),
            }
            if include_witness_ids:
                item["native_refs"] = [entry.record_id for entry in witnesses]
                item["compiled_evidence_ids"] = list(frame[0].evidence[1:]) if frame else []
            result.append(item)
        return result


class SourceFrameMixin:
    """Supply compiled frames to the frozen engine's normal A/B anchor search."""

    def __init__(self, *args, native_frames=True, **kwargs):
        super().__init__(*args, **kwargs)
        enabled = (native_frames and self.source_mode == "proposal"
                   and "native-typed-frames" not in self.disabled)
        self.native_sources = SourceFrameContracts(self.sources, enabled=enabled)
        if self.native_sources.enabled:
            self.frame_source_forms = self.frame_source_forms | NATIVE_FORMS

    def source_frames(self, surface):
        prior = super().source_frames(surface)
        return (*prior, *self.native_sources.frames(surface))
