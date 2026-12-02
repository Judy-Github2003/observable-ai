"""Codex, 2026-12-02. Validate bounded evidence against a pre-export witness."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("utf8")).hexdigest()


def edge_key(edge):
    return (edge["from"], edge["to"], edge["event_id"], edge["relation"])


def shape_scope(scope):
    return {
        key: scope.get(key)
        for key in ("definition", "completed", "exhausted", "limited", "captured", "comparable", "drops", "counters")
    }


@dataclass(frozen=True)
class CaptureWitness:
    """Trusted pre-export facts retained separately from the mutable observation graph.

    Only a protected owner can issue a witness. The seals detect differences after
    capture and do not establish that the capture saw every engine operation.
    """

    context: str
    objects: tuple
    operations: tuple
    ports: tuple
    scopes: tuple
    drops: int
    truncated: bool

    @classmethod
    def issue(cls, graph, *, drops=0, truncated=False):
        return cls(
            digest(graph["context"]),
            tuple((node["id"], digest(node)) for node in graph["nodes"]),
            tuple((event["id"], digest(event)) for event in graph["events"]),
            tuple(edge_key(edge) for edge in graph["edges"]),
            tuple((scope["id"], digest(shape_scope(scope))) for scope in graph["scopes"]),
            drops,
            truncated,
        )


def audit_capture(graph, witness=None, *, functional_off=None, functional_observed=None):
    """Check transport fidelity and classify incompleteness without inferring absence."""
    actual = CaptureWitness.issue(graph)
    flags = []
    if witness is None:
        flags.append("INDEPENDENT_WITNESS_UNAVAILABLE")
    else:
        checks = (
            (witness.context != actual.context, "CONTEXT_PIN_CHANGED"),
            (witness.objects != actual.objects, "OBJECT_COMMITMENT_CHANGED"),
            (witness.operations != actual.operations, "OPERATION_COMMITMENT_CHANGED"),
            (Counter(witness.ports) != Counter(actual.ports), "PORT_COMMITMENT_CHANGED"),
            (witness.scopes != actual.scopes, "SCOPE_DECLARATION_CHANGED"),
        )
        flags.extend(reason for differs, reason in checks if differs)
    for label, items in (
        ("object", graph["nodes"]), ("operation", graph["events"]), ("scope", graph["scopes"])
    ):
        if len({row["id"] for row in items}) != len(items):
            flags.append("REPEATED_" + label.upper())
    nodes = {row["id"] for row in graph["nodes"]}
    producers = {}
    expected = Counter()
    dependencies = []
    for position, event in enumerate(graph["events"], 1):
        if event.get("sequence") != position:
            flags.append("ORDER_INCONSISTENT")
        for key, outgoing in (("inputs", False), ("outputs", True)):
            for node in event[key]:
                if node not in nodes:
                    flags.append("DANGLING_PORT")
                if outgoing:
                    if node in producers:
                        flags.append("REPEATED_PRODUCER")
                    producers[node] = position
                    expected[(event["id"], node, event["id"])] += 1
                else:
                    expected[(node, event["id"], event["id"])] += 1
                    dependencies.append((node, position))
    if any(producers.get(node, 0) >= position for node, position in dependencies):
        flags.append("DEPENDENCY_OUT_OF_ORDER")
    if Counter(key[:3] for key in actual.ports) != expected:
        flags.append("PORTS_INCONSISTENT")
    if graph.get("sha256") != digest({key: val for key, val in graph.items() if key != "sha256"}):
        flags.append("ENVELOPE_HASH_MISMATCH")
    observer_changed = functional_off is not None and functional_observed is not None and (
        functional_off != functional_observed
    )
    if observer_changed:
        flags.append("OBSERVER_EFFECT")
    dropped = sum(scope.get("drops", 0) for scope in graph["scopes"])
    partial = bool(dropped or any(scope.get("captured") is False for scope in graph["scopes"]))
    if witness is not None:
        partial |= bool(witness.drops or witness.truncated)
    if partial:
        flags.append("BOUNDED_OR_DROPPED")
    flags = tuple(dict.fromkeys(flags))
    status = "TRACE_INCOMPLETE" if flags else "CAPTURE_WITNESS_MATCHED"
    return {
        "status": status,
        "flags": flags,
        "observer_effect": observer_changed,
        "confirmed": digest({"context": actual.context, "objects": actual.objects, "operations": actual.operations,
                             "ports": actual.ports, "scopes": actual.scopes}),
    }


BOUNDARIES = (
    "catalog", "mapping", "release", "cache", "sql", "precondition", "registration", "constraints",
    "search", "capture", "ranking", "acceptance", "validation", "state", "alignment", "gradient",
    "update", "observer", "mechanism",
)


def _violations(probes):
    """Apply observed invariants. No fixture fault labels or mutation metadata are accepted."""
    faults = {}
    warnings = []

    def assert_boundary(name, predicate):
        record = probes.get(name)
        if record is None:
            warnings.append(f"{name}:UNOBSERVED")
        elif record.get("executed", True) and predicate(record):
            faults[name] = name

    assert_boundary("catalog", lambda r: r["required"] and r["row"] is None)
    assert_boundary("mapping", lambda r: r["required_signature"] != r["actual_signature"])
    assert_boundary("release", lambda r: r["activated_release"] != r["effective_release"])
    assert_boundary("cache", lambda r: r["hit"] and (
        not r["origin"] or r["origin_release"] != r["effective_release"]
    ))
    assert_boundary("sql", lambda r: r["required"] and not (
        r["expected_return"] in r["returned"] and r["expected_return"] in r["consumed"]
    ))
    assert_boundary("precondition", lambda r: r["contract_eligible"] != r["guard_value"])
    assert_boundary("registration", lambda r: r["documented"] not in r["implemented"])
    assert_boundary("constraints", lambda r: r["typed_compatible"] != r["allowed"])
    assert_boundary("search", lambda r: r["witness"] in r["enumerated"] and r["witness"] in r["pruned"])
    assert_boundary("capture", lambda r: r["emitted"] != r["captured"] or r["lost"])
    assert_boundary("ranking", lambda r: r["aligned"] in r["ordered"] and r["ordered"][0] != r["aligned"])
    assert_boundary("acceptance", lambda r: r["expected"] != r["accepted"])
    assert_boundary("validation", lambda r: r["contract_valid"] != r["validator_result"])
    assert_boundary("state", lambda r: r["expected_revision"] != r["current_revision"])
    assert_boundary("alignment", lambda r: r["referent"] != r["extracted"])
    assert_boundary("gradient", lambda r: (
        r["nonfinite"] or r["counterfactual_raw_norm"] > 0 and
        not isfinite(r["supplied_norm"] if r["supplied_norm"] is not None else float("inf"))
        or r["counterfactual_raw_norm"] > 0 and r["supplied_norm"] == 0
    ))
    assert_boundary("update", lambda r: r["parameter_before"] != r["parameter_after"] and
                    r["expected_behavior_change"] and r["decision_before"] == r["decision_after"])
    assert_boundary("observer", lambda r: r["digest_with"] != r["digest_without"] or not r["ports_match"])
    assert_boundary("mechanism", lambda r: r["matches_target"] and r["requires_support"] and not r["supports"])
    return faults, warnings


def diagnose(probes, audit):
    """Return an ordered set of observations, keeping causal qualification separate."""
    faults, warnings = _violations(probes)
    ordered = tuple(name for name in BOUNDARIES if name in faults)
    incomplete = audit["status"] == "TRACE_INCOMPLETE" or bool({"capture", "observer"} & faults.keys())
    return {
        "findings": ordered,
        "first_failing_boundary": ordered[0] if ordered else None,
        "evidence_status": "TRACE_INCOMPLETE" if incomplete else ("OBSERVED" if ordered else "NO_FAULT_OBSERVED"),
        "confidence": "UNKNOWN" if incomplete or warnings else "OBSERVATIONAL",
        "warnings": warnings,
        "causal_grade": "NOT_EVALUATED",
    }


def qualify(diagnoses, *, conditions_match, restores, sham_equivalent, negative_equivalent, observed_integrity):
    """Attest a controlled local effect in a five-arm fixture, or downgrade it."""
    baseline, treatment, sham, restore, negative = diagnoses
    pairs_clean = all(not row["findings"] and row["evidence_status"] != "TRACE_INCOMPLETE"
                      for row in (baseline, sham, restore, negative))
    if (
        treatment["findings"] and pairs_clean and all((conditions_match, restores, sham_equivalent,
                                                     negative_equivalent, observed_integrity))
        and treatment["confidence"] == "OBSERVATIONAL"
    ):
        return "CAUSAL_LOCAL_CONTROLLED_FIXTURE"
    return "TRACE_INCOMPLETE" if treatment["evidence_status"] == "TRACE_INCOMPLETE" else "UNLOCALIZED"
