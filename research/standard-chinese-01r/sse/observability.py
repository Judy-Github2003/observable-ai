"""Codex, 2026-12-03. FDA03 ledger bindings for actual SSE execution."""
from .assets import digest

OPERATIONS = {
    "input": ("runtime", "_request", "raw text and arm", "teacher alignment", "input contract"),
    "segmentation": ("stcn.segment", "segment", "raw spans", "bounded ranked token paths", "inherited weight version"),
    "lexical": ("runtime", "token_view", "annotated token occurrence", "sense IDs and selected POS", "aligned spans"),
    "search": ("grammar", "analyze", "typed tokens or D reference syntax", "structural candidates and verdict", "span/budget"),
    "admission": ("runtime", "predict", "independent grammar verdict", "gate decision", "all required slots"),
    "reduction": ("reduction", "reduce_concepts", "validated core and modifiers", "licensed source-to-base", "sense constraints"),
    "downstream": ("runtime", "predict", "admission and installed callback", "call receipt", "accepted student arm only"),
}


def record(result, events, *, budget):
    from fda3.opportunities import BOUNDARIES, Boundary, Ledger, Scope, not_observed
    ledger = Ledger(result["trace_id"])
    evidence = dict(events, admission=result["admission"])
    if result["admission"]["status"] == "ACCEPT" or result["arm"] == "E":
        evidence["reduction"] = {"cores": result["cores"], "modifiers": result["modifiers"],
                                 "abstractions": result["abstractions"], "references": result["references"]}
    for key, (module, fn, inp, out, guard) in OPERATIONS.items():
        name = "sse_" + key
        boundary = Boundary(name, module, fn, inp, out, guard, "object_sha256")
        if BOUNDARIES.setdefault(name, boundary) != boundary:
            raise RuntimeError("conflicting SSE opportunity registry")
        value = evidence.get(key)
        limit = value.get("limit") if isinstance(value, dict) else None
        if isinstance(limit, bool):
            limit = "CHART_BUDGET" if limit else None
        scope = Scope(name, declared=True, capture_complete=True, budget=budget, limit_reason=limit)
        if key == "downstream":
            if result["def_invocations"]:
                value = evidence[key] = {"call_count": 1, "projection": result["def_projection"]}
            else:
                reason = "GATE_REJECTED" if result["admission"]["status"] != "ACCEPT" else "CALLBACK_NOT_CONFIGURED"
                value = evidence[key] = {"call_count": 0, "guard": reason}
                ledger.record(name, scope, "PRECONDITION_REJECTED", reason, (digest(value),))
                continue
        if value is None or value == {}:
            status, reason, refs = not_observed(scope)
            ledger.record(name, scope, status, reason, refs)
            continue
        witness = digest(value)
        ledger.record(name, scope, "EXECUTED", "WITNESSED_OBJECT", (witness,), subject=witness)
    return {"objects": evidence, "opportunities": ledger.records}
