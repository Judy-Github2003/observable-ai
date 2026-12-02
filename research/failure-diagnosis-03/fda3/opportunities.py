"""Codex, 2026-12-02. Separate absent execution, limits, and incomplete capture."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Scope:
    domain_id: str
    declared: bool = False
    exhaustive: bool = False
    engine_exhausted: bool = False
    capture_complete: bool = False
    reference_comparable: bool = False
    dropped: int = 0
    attempted: int | None = None
    candidate_count: int | None = None
    budget: int | None = None
    beam: int | None = None
    cap: int | None = None
    limit_reason: str | None = None

    def __post_init__(self):
        if not self.domain_id or self.dropped < 0:
            raise ValueError("invalid domain")
        if self.capture_complete and self.dropped:
            raise ValueError("dropped evidence cannot be complete")
        if self.engine_exhausted and self.limit_reason:
            raise ValueError("a limited engine scope is not exhausted")

    @property
    def complete(self):
        return (self.declared and self.exhaustive and self.engine_exhausted
                and self.capture_complete and self.reference_comparable
                and not self.limit_reason and self.dropped == 0)

    def negative(self):
        if not self.reference_comparable:
            return "REFERENCE_NOT_COMPARABLE"
        if not self.capture_complete:
            return "TRACE_INCOMPLETE"
        if self.limit_reason:
            return "NOT_FOUND_WITHIN_BOUND"
        if self.complete:
            return "NO_MATCH_IN_DECLARED_DOMAIN"
        return "UNKNOWN"


@dataclass(frozen=True)
class Boundary:
    operation_id: str
    owner: str
    symbol: str
    inputs: str
    outputs: str
    guards: str
    witness: str


# Scope is a declared set of specific hooks, not an inventory of all language operations.
BOUNDARIES = {
    item.operation_id: item for item in (
        Boundary("span_candidates", "scvc02.engine", "Analysis.lookup_nominal", "compact span",
                 "lexical/type candidate", "length and lookup contracts", "NOMINAL_CANDIDATES"),
        Boundary("predicate_anchors", "scvc02.engine", "Analysis.frame_anchors", "surface span",
                 "frame-anchor occurrences", "registered surface forms", "ANCHOR_SCAN"),
        Boundary("layout_proposal", "sl02.events", "LocalEvents._emit_layout", "anchor, roles, spans",
                 "typed domains", "required roles, span containment and budget", "ANCHOR_SLOTS"),
        Boundary("role_binding", "sl01.live", "LearnMixin._solve_roles", "typed slot assignments",
                 "constraint-compatible binding", "nonempty slots, overlaps and role checks", "AFTER_CONSTRAINT_FILTER"),
        Boundary("event_candidate", "sl02.events", "LocalEvents._emit_layout", "frame and binding",
                 "composed event candidate", "role and source scope", "LOCAL_EVENT"),
        Boundary("search_retention", "solver02.engine", "GradedEngine._retain_roots", "generated roots",
                 "forest roots", "budget, packing and beam", "FOREST_ROOT"),
        Boundary("graph_validation", "solver02.engine", "GradedEngine._validate", "candidate and witnesses",
                 "proof or issues", "validator constraints", "VALID or REJECTED"),
        Boundary("ranking", "solver02.engine", "GradedEngine._interpret", "validated alternatives",
                 "graded candidate order", "hard-rejection and source aliases", "INTERPRETATION"),
        Boundary("acceptance", "solver02.scoring", "choose", "ordered candidate, threshold and margin",
                 "preferred, proven, partial or unknown", "shape, score and ambiguity", "actual decision"),
        Boundary("scope_compose", "solver01.recursive", "RecursiveScopes.paired", "spans and operands",
                 "scope proposal", "licensed cue, disjoint operands", "composed_scope"),
        Boundary("query_support", "sl02.dialogue_live", "CommitmentSession._query_worlds", "query and session state",
                 "support hypotheses", "question role and support", "retrieval"),
        Boundary("local_loss", "sl02.local_training", "nll", "candidate and aligned reference",
                 "loss and sparse gradient", "finite positive domain and comparable reference", "learning-only"),
    )
}


class Ledger:
    def __init__(self, run_id):
        self.run_id = run_id
        self.records = []

    def record(self, operation, scope, status, reason, evidence=(), *, subject=None, details=None):
        if operation not in BOUNDARIES and operation != "finite_declared_operator":
            raise ValueError("unknown operation in the declared scope")
        proven = {"OPERATION_UNAVAILABLE", "OUT_OF_DECLARED_SCOPE"}
        observed = {"EXECUTED", "PRECONDITION_REJECTED", "PRUNED", "ELIGIBLE_NOT_SELECTED", "NOT_ENUMERATED"}
        if status not in proven | observed | {"TRACE_INCOMPLETE", "UNKNOWN"}:
            raise ValueError("unknown opportunity status")
        if status in proven | observed and not evidence:
            raise ValueError("definitive opportunity statuses require a receipt")
        if status in proven and not scope.declared:
            raise ValueError("unavailability requires a declared registry")
        value = {
            "run_id": self.run_id, "operation_id": operation, "status": status,
            "reason_code": reason, "evidence_refs": list(evidence), "subject_object_id": subject,
            "declared_domain": asdict(scope) | {"complete": scope.complete},
            "certainty": ("PROVEN_IN_DECLARED_DOMAIN" if status in proven else "OBSERVED" if status in observed else "UNKNOWN"),
            "selected": True if status == "EXECUTED" else False if status in observed else None,
            "details": details or {},
        }
        value["opportunity_id"] = digest([self.run_id, len(self.records), operation, subject, scope.domain_id])
        self.records.append(value)
        return value


def not_observed(scope, *, witnessed_guard=None, limit_ref=None):
    """Only explicit independent signals support negative execution claims."""
    if witnessed_guard:
        return "PRECONDITION_REJECTED", "PRECONDITION_FALSE", [witnessed_guard]
    if not scope.capture_complete:
        return "TRACE_INCOMPLETE", "OBSERVER_DROPPED_OR_SCOPE_UNWITNESSED", []
    if scope.limit_reason and limit_ref:
        return "NOT_ENUMERATED", scope.limit_reason, [limit_ref]
    return "UNKNOWN", "NO_MATCHED_EXECUTION_RECEIPT", []
