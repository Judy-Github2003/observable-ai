"""Sense-specific teacher Predicate Classes and layered GE03 inputs.

Codex, 2026-12-01. This overlays inherited lexical and grammar entrypoints;
original SF01 Predicate Classes, rules and behavior stay available.
"""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from sfo.runtime_lexicon import FrameClass, PROFILE

CONTENT = Path(__file__).resolve().parents[1] / "content"
SOURCE = "OA-SC01-CODEX"
VERSION = "1.0.0"
ROLE_NAMESPACE = "OA-SC01:TEACHER-VALENCY:1.0.0"
TYPES = frozenset({"person", "organization", "thing", "location", "abstract", "event"})


@dataclass(frozen=True, slots=True)
class Slot:
    name: str
    accepted: tuple
    position: str
    required: bool = True

    def record(self):
        return {"role": self.name, "position": self.position,
                "allowed_entity_types": list(self.accepted), "required": self.required}


@dataclass(frozen=True, slots=True)
class Contract:
    surface: str
    sense: str
    family: str
    slots: tuple
    definition: str
    batch: str

    @property
    def identity(self):
        return "OA:SC01:PRED:" + self.surface + ":" + self.sense

    @property
    def evidence_id(self):
        return "OA:SC01:TEACHER:PRED:" + self.surface + ":" + self.sense

    @property
    def category(self):
        if len(self.slots) == 1:
            return "VI"
        if len(self.slots) == 2:
            return "VT"
        return "VL" if self.slots[-1].accepted == ("location",) else "VD"

    def signature(self):
        alternations = {"VI": ("ACTIVE", "ASPECT", "CONTROLLED_SUBJECT_ELLIPSIS"),
                        "VT": ("ACTIVE", "ASPECT", "CONTROLLED_OBJECT_ELLIPSIS"),
                        "VL": ("PLACEMENT", "BA", "BEI"),
                        "VD": ("DOUBLE_OBJECT", "BA", "BEI")}[self.category]
        return {"category": self.category, "event_type": self.family,
                "role_namespace": ROLE_NAMESPACE, "slots": [slot.record() for slot in self.slots],
                "syntactic_alternations": list(alternations),
                "aspect": ["GRAMMATICAL_MARKER_ONLY"], "polarity": "EXTERNAL_SCOPE",
                "result_and_direction": "LEXICAL_CONTRACT_ONLY",
                "scope": "RESEARCH_IR_NO_WORLD_EFFECT", "unresolved_alternatives": "SOURCE_SENSE_NOT_EQUATED",
                "def_mapping": ["OA:SF01:DEF:event", "OA:SF01:DEF:bind"],
                "class_operation_paths": ["PredicateDefsMixin.event", "PredicateDefsMixin.with_subject"],
                "grammar_mapping": ["OA:SF01:G:clause-subject", {"VI": "OA:SF01:G:event-intransitive",
                    "VT": "OA:SF01:G:event-transitive", "VL": "OA:SF01:G:event-placement",
                    "VD": "OA:SF01:G:event-transfer"}[self.category]]}

    def record(self, status="VALIDATED", examples=()):
        return {"class_id": self.identity, "class_kind": "PREDICATE_SENSE", "version": VERSION,
                "language_profile": PROFILE, "canonical_form": self.surface, "pos": "VERB",
                "semantic_types": [self.family], "teacher_explanation": self.definition,
                "predicate_signature": self.signature(), "examples": list(examples),
                "ambiguity_group": "OA:SC01:PRED-FORM:" + self.surface,
                "content_origin": "TEACHER_CURATED", "status": status, "redistribution": "PUBLIC_ALLOWED",
                "source_identity": {"source_id": SOURCE, "version": VERSION, "record_id": self.identity},
                "source_lineage": [{"source_id": SOURCE, "version": VERSION, "record_id": self.identity,
                                    "rights_status": "PUBLIC_ALLOWED", "batch_id": self.batch}],
                "evidence_ids": [self.evidence_id]}


def read_contracts(directory=CONTENT):
    records = {}
    for path in sorted(directory.glob("predicates-*.psv")):
        batch = "BATCH-PRED-" + path.stem.rsplit("-", 1)[1].zfill(4)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line or line.startswith("#"):
                continue
            surface, sense, family, sbj, obj, extra, meaning = map(str.strip, line.split("|"))
            slots = []
            for position, value in zip(("subject", "object", "extra"), (sbj, obj, extra)):
                if value:
                    name, type_pattern = value.split(":", 1)
                    options = tuple(type_pattern.split(","))
                    if not name or len(set(options)) != len(options) or not set(options) <= TYPES:
                        raise ValueError(f"invalid type contract: {path.name}:{number}")
                    slots.append(Slot(name, options, position))
            if (not all((surface, sense, family, meaning)) or not slots or slots[0].position != "subject" or
                    (extra and not obj) or len({slot.name for slot in slots}) != len(slots)):
                raise ValueError(f"incomplete role contract: {path.name}:{number}")
            record = Contract(surface, sense, family, tuple(slots), meaning, batch)
            if record.identity in records:
                raise ValueError(f"duplicate predicate sense {record.identity}")
            records[record.identity] = record
    return tuple(records.values())


class PredicateSense(FrameClass):
    __slots__ = ()
    contract: Contract

    def value(self, start):
        record = self.contract
        return {**super().value(start), "class_id": record.identity,
                "evidence_ids": [record.evidence_id], "frame_contract": record.signature()}

    def accepts(self, role, nominal):
        return check_compat(nominal, role, self.contract.signature())


def _materialize(record):
    """Compile a real specialized type while sharing validation and lattice behavior."""
    token = sha256(record.identity.encode("utf-8")).hexdigest()[:20]
    predicate_type = type(f"PredicateSense_{token}", (PredicateSense,),
                          {"__slots__": (), "__module__": __name__, "contract": record})
    names = tuple(slot.name for slot in record.slots) + (None, None)
    return predicate_type(record.surface, record.category, record.surface, *names[:3])


class PredicateIndex:
    def __init__(self, contracts=None, active_ids=None):
        contracts = read_contracts() if contracts is None else tuple(contracts)
        available = {record.identity: record for record in contracts}
        if len(available) != len(contracts):
            raise ValueError("duplicate predicate identity in import batch")
        cohort = set(available) if active_ids is None else set(active_ids)
        if not cohort <= available.keys():
            raise ValueError("release references unavailable predicate identity")
        self.by_id = {key: _materialize(available[key]) for key in sorted(cohort)}
        grouped = defaultdict(list)
        for frame in self.by_id.values():
            grouped[frame.spelling[0]].append(frame)
        self.by_initial = {initial: tuple(sorted(items, key=lambda frame: (-len(frame.spelling),
                            frame.contract.identity))) for initial, items in grouped.items()}

    def lattice(self, chart, text):
        for i, char in enumerate(text):
            for frame in self.by_initial.get(char, ()):
                if text.startswith(frame.spelling, i):
                    body = frame.value(i)
                    yield chart.Edge(i, i + len(frame.spelling), frame.category, chart.Value(frame.category, body),
                                     lexeme_id="OA:SC01:PRED-FORM:" + frame.spelling,
                                     predicate_id=frame.contract.identity, sense_id=frame.contract.identity)


def check_compat(nominal, role, frame_contract, *, allow_missing=False):
    """Validate both explicit and recovered bindings in a predicate-specific namespace."""
    slot = next((slot for slot in frame_contract["slots"] if slot["role"] == role), None)
    if slot is None:
        return False
    if nominal is None:
        return allow_missing or not slot["required"]
    if not isinstance(nominal, dict):
        return False
    if nominal.get("members"):
        return all(check_compat(item, role, frame_contract) for item in nominal["members"])
    return nominal.get("entity_type") in slot["allowed_entity_types"]


class PredicateDefsMixin:
    """Execute the source-independent teacher signature via GE03 composition."""

    def _typed_binding(self, value, role, contract, *, allow_missing=False):
        self.require(check_compat(value, role, contract, allow_missing=allow_missing),
                     f"predicate_type:{role}:{value.get('entity_type') if isinstance(value, dict) else None}")

    def event(self, parts, predicate, obj=None, subject=None, extra=None, asp=None,
              omitted=False, suppressed=False, transitive=True):
        frame = parts[predicate]
        contract = frame.get("frame_contract")
        if contract is None:
            return super().event(parts, predicate, obj=obj, subject=subject, extra=extra, asp=asp,
                                 omitted=omitted, suppressed=suppressed, transitive=transitive)
        sr, object_role, extra_role = frame["subject_role"], frame["object_role"], frame["extra_role"]
        self.require(transitive == bool(object_role), "predicate_surface_arity_mismatch")
        self.require((extra_role is not None) == (extra is not None), "predicate_extra_slot_mismatch")
        roles = {sr: None if subject is None else parts[subject]}
        self._typed_binding(roles[sr], sr, contract, allow_missing=subject is None)
        if object_role is not None:
            roles[object_role] = None if obj is None else parts[obj]
            self._typed_binding(roles[object_role], object_role, contract, allow_missing=omitted and obj is None)
        if extra_role is not None:
            roles[extra_role] = parts[extra]
            self._typed_binding(roles[extra_role], extra_role, contract)
        return {"kind": "EVENT", "predicate": frame["predicate"], "roles": roles,
                "subject_role": sr, "object_role": object_role, "aspect": parts[asp]["aspect"] if asp is not None else None,
                "predicate_class_id": frame["class_id"], "predicate_span": frame["span"],
                "event_type": contract["event_type"], "frame_contract": contract,
                "evidence_ids": frame["evidence_ids"], "predicate_evidence_ids": frame["evidence_ids"],
                "predicate_operations": ["PredicateDefsMixin.event"],
                "suppressed_roles": [sr] if suppressed else []}

    def with_subject(self, body, actor):
        contract = body.get("frame_contract")
        if body["kind"] != "EVENT" or not contract:
            return super().with_subject(body, actor)
        role = body["subject_role"]
        self.require(body["roles"][role] is None, "subject_already_bound")
        self._typed_binding(actor, role, contract)
        return {**body, "roles": {**body["roles"], role: deepcopy(actor)},
                "predicate_operations": [*body["predicate_operations"], "PredicateDefsMixin.with_subject"]}

    def topic(self, parts):
        item, _, actor, vp = parts
        contract = vp.get("frame_contract")
        if not contract:
            return super().topic(parts)
        event = self.with_subject(vp, actor)
        role = event.get("object_role")
        self.require(role and event["roles"][role] is None, "topic_object_already_bound")
        self._typed_binding(item, role, contract)
        return {**event, "roles": {**event["roles"], role: item}}
