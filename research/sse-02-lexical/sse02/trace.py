"""Codex, 2026-12-03. Bind SSE-02 opportunity data to the existing FDA-03 ledger."""
from .runtime import digest

PORTS = {
    "stage_input": ("runtime", "_request", "raw request", "validated boundaries"),
    "stage_seg": ("stcn.segment", "segment", "raw or supplied spans", "spanning selected tokens"),
    "stage_lexical": ("lexical", "LayeredLexicon.enrich", "selected token", "actual POS source rows"),
    "stage_pos": ("pos", "PosModel.analyze", "context and sourced POS", "chosen and denied labels"),
    "stage_pos_features": ("pos", "PosModel.analyze", "context features", "parameter and posterior trace"),
    "stage_chart": ("grammar", "analyze", "typed leaves and valency proofs", "bounded graph and proof"),
    "stage_gate": ("grammar", "validate_syntax", "graph", "three-axis admission decision"),
    "stage_result": ("sse.cores", "extract", "validated graph and scope", "core and concept reduction"),
}


def ledger(result,events,budget):
    from fda3.opportunities import BOUNDARIES,Boundary,Ledger,Scope,not_observed
    recording=Ledger(result["trace_id"])
    for name,(owner,fn,inp,out) in PORTS.items():
        op="sse02_"+name
        boundary=Boundary(op,owner,fn,inp,out,"typed and bounded execution","sha256 of witnessed output")
        if BOUNDARIES.setdefault(op,boundary)!=boundary:
            raise RuntimeError("incompatible FDA boundary registration")
        observed=events.get(name)
        chart=events.get("stage_chart",{})
        scope=Scope(op,declared=True,capture_complete=True,budget=budget,
            limit_reason="BOUND_OR_WIDTH" if op=="sse02_stage_chart" and chart.get("truncated") else None,
            attempted=chart.get("attempts") if op=="sse02_stage_chart" else None)
        if observed is not None:
            key=digest(observed)
            recording.record(op,scope,"EXECUTED","WITNESSED_OBJECT",(key,),subject=key)
        else:
            disallow=name=="stage_result" and result["admission"]["status"]!="ACCEPT"
            status,reason,refs=not_observed(scope,witnessed_guard=digest(result["admission"]) if disallow else None)
            recording.record(op,scope,status,reason,refs)
    return recording.records
