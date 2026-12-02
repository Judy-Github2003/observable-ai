"""Codex, 2026-12-02. Qualify matched interventions with held controls and restore."""
from dataclasses import asdict, dataclass

from .core import digest


# The F01–F19 identifiers themselves remain owned by FDA v1.
CAUSES = frozenset({
    "KNOWLEDGE_ABSENT", "SOURCE_MAPPING_MISSING", "KNOWLEDGE_NOT_ACTIVATED",
    "LOOKUP_OR_RETRIEVAL_FAILURE", "REPRESENTATION_UNEXPRESSIBLE", "OPERATION_MISSING",
    "CONSTRAINT_OR_TYPE_FAILURE", "COMPOSITION_FAILURE", "SEARCH_OR_PRUNING", "SCORING",
    "VALIDATION", "ACCEPTANCE", "STATE_OR_SCOPE", "QUERY_OR_EVIDENCE", "SUPERVISION_ALIGNMENT",
    "NO_GOLD_IN_DOMAIN", "LEARNING_UPDATE_FAILURE", "REFERENCE_OR_SCORER", "TRACE_INCOMPLETE",
    "UNLOCALIZED",
})

# Compatibility hints preserve the original code. Qualification still requires
# evidence at the mapped boundary and cannot be inferred from the old label.
V1_FAMILIES = (
    ("LOOKUP_OR_RETRIEVAL_FAILURE", "OPERATION_MISSING"),
    ("KNOWLEDGE_ABSENT", "KNOWLEDGE_NOT_ACTIVATED", "LOOKUP_OR_RETRIEVAL_FAILURE"),
    ("SOURCE_MAPPING_MISSING", "CONSTRAINT_OR_TYPE_FAILURE"),
    ("LOOKUP_OR_RETRIEVAL_FAILURE", "OPERATION_MISSING"),
    ("KNOWLEDGE_ABSENT", "SOURCE_MAPPING_MISSING", "KNOWLEDGE_NOT_ACTIVATED"),
    ("CONSTRAINT_OR_TYPE_FAILURE", "NO_GOLD_IN_DOMAIN", "SEARCH_OR_PRUNING"),
    ("CONSTRAINT_OR_TYPE_FAILURE", "COMPOSITION_FAILURE"),
    ("SOURCE_MAPPING_MISSING", "OPERATION_MISSING", "REPRESENTATION_UNEXPRESSIBLE"),
    ("COMPOSITION_FAILURE", "OPERATION_MISSING"),
    ("STATE_OR_SCOPE", "COMPOSITION_FAILURE"),
    ("CONSTRAINT_OR_TYPE_FAILURE", "VALIDATION"),
    ("SEARCH_OR_PRUNING",),
    ("REPRESENTATION_UNEXPRESSIBLE", "SCORING"),
    ("SCORING",),
    ("ACCEPTANCE",),
    ("STATE_OR_SCOPE", "QUERY_OR_EVIDENCE"),
    ("OPERATION_MISSING", "CONSTRAINT_OR_TYPE_FAILURE"),
    ("OPERATION_MISSING", "QUERY_OR_EVIDENCE"),
    ("REFERENCE_OR_SCORER", "SUPERVISION_ALIGNMENT"),
)


def legacy_hint(code):
    families = {f"F{i:02}": family for i, family in enumerate(V1_FAMILIES, 1)}
    return {"original_code": code, "possible_v2_causes": families.get(code, ("UNLOCALIZED",)),
            "grade": "HYPOTHESIS"}


@dataclass(frozen=True)
class Trial:
    label: str
    invariant_sha256: str
    output_sha256: str
    evidence_ref: str
    target: bool
    safe: bool = True

    @classmethod
    def observed(cls, label, invariant, output, evidence_ref, *, target, safe=True):
        return cls(label, digest(invariant), digest(output), evidence_ref, target, safe)


def assess(baseline, treatment, sham, restored, negative, *, cause, local, definition):
    """Only a matched, restorative controlled effect earns a causal label."""
    if cause not in CAUSES or not definition:
        raise ValueError("expected known cause and prespecified target definition")
    rows = [baseline, treatment, sham, restored, negative]
    expected = ["baseline", "treatment", "sham", "restore", "negative"]
    if [row.label for row in rows] != expected:
        raise ValueError("attempt labels differ")
    why = []
    if len({row.invariant_sha256 for row in rows}) != 1:
        why.append("INVARIANT_MISMATCH")
    if len({row.evidence_ref for row in rows}) != len(rows) or not all(row.evidence_ref for row in rows):
        why.append("INVALID_EVIDENCE_REFS")
    if baseline.output_sha256 != restored.output_sha256 or baseline.target != restored.target:
        why.append("RESTORE_MISMATCH")
    if baseline.output_sha256 != sham.output_sha256 or baseline.target != sham.target:
        why.append("SHAM_CHANGED_OUTCOME")
    if negative.target:
        why.append("NEGATIVE_CONTROL_PASSED_TARGET")
    if not all(row.safe for row in rows):
        why.append("SAFETY_CONTROL_FAILED")
    if baseline.target or not treatment.target:
        why.append("NO_TARGET_RESCUE")
    return {"grade": "HYPOTHESIS" if why else "CAUSAL_LOCAL" if local else "CAUSAL_END_TO_END",
            "cause": cause, "target": definition, "limit": "valid only under this intervention",
            "failures": why, "trials": [asdict(row) for row in rows]}
