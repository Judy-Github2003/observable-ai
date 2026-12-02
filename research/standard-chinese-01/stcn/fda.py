"""Codex, 2026-12-03. Versioned STCN execution boundaries in the actual FDA-03 ledger."""
from .io import digest


OPERATIONS = {
    "stcn_boundaries": ("stcn.runtime", "predict", "raw spans", "consumed token path", "aligned spans", "selected tokens"),
    "stcn_lexicon": ("stcn.lexical", "Lexicon.annotate", "token", "class and possible POS", "source scope", "annotated senses"),
    "stcn_syntax": ("stcn.grammar", "parse", "typed tokens", "packed forest", "chart caps", "forest nodes"),
    "stcn_bridge": ("stcn.bridge", "integrate", "syntax and compact spans", "SL02 native calls", "role and span contracts", "native bridge summary"),
    "stcn_realization": ("scvc02.realization", "realize_detailed", "candidate graph", "surface and steps", "supported structure", "native Realization"),
}


def install():
    from fda3.opportunities import BOUNDARIES, Boundary
    for name, values in OPERATIONS.items():
        unit = Boundary(name, *values)
        if BOUNDARIES.setdefault(name,unit) != unit:
            raise ValueError("Conflicting FDA boundary registration")


def opportunities(run_id, result, ledger_source, *, mode, budget, beam, chart_cap):
    from fda3.opportunities import Ledger, Scope
    ledger = Ledger(run_id)
    tape = []
    steps = result.get("stages", {})
    prior = digest(result["input_id"])
    for name, data in steps.items():
        if name not in OPERATIONS:
            continue
        witness = digest(data)
        limit = data.get("limit") if isinstance(data,dict) else None
        scope = Scope(name, declared=True, capture_complete=True, budget=budget, beam=beam,
                      cap=chart_cap, limit_reason=limit)
        status = "EXECUTED" if data else "UNKNOWN"
        ledger.record(name, scope, status, "STCN_PORT_OBSERVED" if data else "NO_MATCHED_EXECUTION_RECEIPT",
                      (witness,) if data else (), subject=witness if data else None)
        tape.append({"operation":name,"record":witness,"predecessor_observation":prior,
                     "meaning":"linked stage observations; internal causal dependencies need actual object IDs"})
        prior = witness
    if ledger_source:
        for stage, count in ledger_source["recorder"].get("dropped", {}).items():
            if count:
                ledger.record("stcn_bridge", Scope("native/"+stage, declared=True, dropped=count, cap=chart_cap),
                              "TRACE_INCOMPLETE", "NATIVE_CAPTURE_LIMIT", details={"stage":stage})
    return {"mode":mode,"opportunities":ledger.records,"stage_links":tape,"native":ledger_source}
