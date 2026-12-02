"""Codex, 2026-12-02. Build computational opportunities from verified E3 operator ports."""
from collections import Counter
from dataclasses import replace
import math

from .opportunities import Ledger, Scope, digest, not_observed


OPERATIONS = {
    "lexical": "span_candidates", "predicate": "predicate_anchors", "sl02_layout": "layout_proposal",
    "constraints": "role_binding", "sl02_event": "event_candidate", "search": "search_retention",
    "root_pre_validation": "search_retention", "validation": "graph_validation", "scoring": "ranking",
    "composition": "scope_compose", "retrieval": "query_support", "selection": "acceptance",
}
KEY_OPERATIONS = tuple(dict.fromkeys(OPERATIONS.values()))


def opportunities(run_id, observation, functional, *, budget, beam, cap, mode, min_score):
    """Retain positive, negative and missed opportunities independently per execution trace."""
    ledger = Ledger(run_id)
    recorder = observation["recorder"]
    detail = observation["private_detail"]
    drops = recorder.get("dropped", {})
    calls = Counter()
    touched = set()
    counts = Counter()
    scope_ref = {}
    for event in recorder.get("events", ()):
        stage, code, ref = event["stage"], event["code"], event["event_id"]
        item = detail.get(ref, {})
        data = item.get("data")
        if stage == "work" and isinstance(data, dict):
            scope_ref.setdefault("work", []).append(ref)
        operation = OPERATIONS.get(stage)
        if operation is None:
            continue
        calls[operation] += 1
        touched.add(operation)
        scope = Scope(f"{stage}/{item.get('turn','?')}/{item.get('parse','?')}",
                      declared=True, capture_complete=stage not in drops, dropped=drops.get(stage, 0),
                      attempted=event.get("count", 1), budget=budget, beam=beam, cap=cap)
        details = {"hook": code, "span": item.get("span"), "mode": mode, "port_digest": digest(data)}
        if code == "SL02_LAYOUT_WORK_LIMIT":
            offered = data.get("omitted") if data else None
            limited = replace(scope, candidate_count=offered, limit_reason="BUDGET_OR_LAYOUT_CAP")
            ledger.record("layout_proposal", limited, "NOT_ENUMERATED", "DECLARED_OFFERED_LAYOUTS_NOT_VISITED", [ref],
                          details=details | {"omitted_offered_layouts": offered, "item_identifiers_captured": False})
        elif code == "SOURCE_SCOPE_UNLICENSED":
            ledger.record("event_candidate", scope, "PRECONDITION_REJECTED", "SOURCE_SCOPE_UNLICENSED", [ref],
                          subject=digest(data) if data else None, details=details)
        elif event.get("kind") == "PRUNE":
            ledger.record(operation, scope, "PRUNED", code, [ref],
                          details=details | {"scope_level": True, "count": event.get("count", 1)})
        else:
            ledger.record(operation, scope, "EXECUTED", code, [ref], details=details)
        if code == "ANCHOR_SLOTS" and isinstance(data, dict):
            domain = data["typed_counts"]
            if not domain or not all(domain.values()):
                blocked = replace(scope, candidate_count=math.prod(domain.values()) if domain else 0)
                ledger.record("role_binding", blocked, "PRECONDITION_REJECTED", "EMPTY_TYPED_SLOT", [ref],
                              subject=digest([data["anchor"], data["layout"], data["slots"]]),
                              details=details | {"typed_counts": domain,
                                                 "role_binding_skipped_for_this_exact_layout": True})
                counts["empty_typed_layouts"] += 1
    # A per-case absence summary is useful even when no complete scope is known.
    for operation in KEY_OPERATIONS:
        stages = [stage for stage, item in OPERATIONS.items() if item == operation]
        lost = sum(drops.get(stage, 0) for stage in stages)
        if operation in touched and not lost:
            continue
        scope = Scope(f"case/{operation}", declared=True,
                      capture_complete=mode in {"targeted", "full"} and not lost,
                      dropped=lost, budget=budget, beam=beam, cap=cap)
        status, reason, refs = not_observed(scope)
        ledger.record(operation, scope, status, reason, refs)
    scope = Scope("case/loss", declared=True, capture_complete=True)
    ledger.record("local_loss", scope, "OUT_OF_DECLARED_SCOPE", "NATURAL_RUN_HAS_NO_SUPERVISION",
                  [digest(["prompt_only_natural", run_id])])
    for turn_number, out in enumerate(functional["turns"]):
        decision = out.get("decision") or {}
        limits = bool(decision.get("search_limited"))
        rows = out["retained"]
        scope = Scope(f"decision/output/{turn_number}", declared=True, capture_complete=True,
                      candidate_count=len(rows), budget=budget, beam=beam, cap=cap,
                      limit_reason="SEARCH_LIMIT" if limits else None)
        decision_ref = digest({"turn": turn_number, "decision": decision, "shape": len(rows)})
        if limits:
            ledger.record("search_retention", scope, "NOT_ENUMERATED", "ENGINE_REPORTED_UNEXHAUSTED_FRONTIER",
                          [decision_ref], details={"bounded_search": True, "item_identities_unknown": True})
        for rank, (candidate, score) in enumerate(zip(rows, out.get("scores", ())), 1):
            candidate_ref = digest([turn_number, rank, candidate])
            graph_shaped = candidate.get("kind") in {"event", "operator"} and not candidate.get("missing_roles")
            # A lower-ranked row is demonstrably evaluated. Its eligibility
            # is stated for rank competition only, not for final admission.
            state = "EXECUTED" if rank == 1 else "ELIGIBLE_NOT_SELECTED"
            ledger.record("ranking", scope, state, "LEAD" if rank == 1 else "RANKED_ALTERNATIVE",
                          [decision_ref, candidate_ref], subject=candidate_ref, details={
                              "rank": rank, "score": score, "graph_shaped": graph_shaped,
                              "single_score_pass": score >= min_score,
                          })
    return {"records": ledger.records, "stage_calls": dict(calls), "counts": dict(counts),
            "engine_work_scope_refs": scope_ref, "capture_dropped": drops,
            "claim_boundary": "OBSERVED_OPPORTUNITY_NOT_GLOBAL_GENERATION_COMPLETENESS"}
