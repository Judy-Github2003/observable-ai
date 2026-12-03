"""7-stage Structural Opportunity Ledger for FDA-04A.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: record real witnessed execution across:
  1. boundary_pos (词界/POS)
  2. rule_applicability (规则适用)
  3. composition (组合生成)
  4. retention_pruning (保留/剪枝)
  5. selection (选择)
  6. structural_validation (结构验证)
  7. legacy_valency_compat (旧配价兼容)
Every event carries request_id, rule/node/candidate IDs, parent dependencies,
input spans, budget, reason_code, candidate completeness, and post-hoc license
status. Absence of observation is NEVER treated as proof of absence.
"""
from hashlib import sha256
import json

LEDGER_VERSION = "fda04a.ledger.v1"

STAGES = (
    ("gsc01_boundary_pos", "词界/POS", "gsc01.adapter", "adapt_request"),
    ("gsc01_rule_applicability", "规则适用", "gsc01.constructor", "_apply_rule"),
    ("gsc01_composition", "组合生成", "gsc01.constructor", "construct"),
    ("gsc01_retention_pruning", "保留/剪枝", "gsc01.constructor", "offer"),
    ("gsc01_selection", "选择", "gsc01.runtime", "predict"),
    ("gsc01_structural_validation", "结构验证", "gsc01.validator", "validate_structure"),
    ("gsc01_legacy_valency_compat", "旧配价兼容", "gsc01.compatibility", "check_compatibility"),
)


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()[:24]


def build_ledger(result, raw_events=None):
    """Build the 7-stage FDA-04A structural opportunity ledger from actual execution events.

    Never reads gold answers and never back-fills unexecuted stages.
    """
    req_id = result.get("request_id")
    trace_id = result.get("trace_id")
    tokens = result.get("tokens") or []
    spans = result.get("spans") or [t["span"] for t in tokens]
    forest = result.get("candidate_forest") or []
    selected = result.get("selected_structure")
    coverage = result.get("coverage") or {}
    val = result.get("structural_validation") or {}
    lic = result.get("license_status") or {}
    ev_info = result.get("evidence") or {}

    raw_events = raw_events or {}
    c_trace = raw_events.get("constructor_trace")
    stage_meta = raw_events.get("stage_meta")
    bypassed = bool(ev_info.get("bypassed_search"))
    post_lic_status = lic.get("status", "UNKNOWN")
    cand_completeness = coverage.get("completeness", "NONE")
    budget_info = {
        "budget": coverage.get("budget"),
        "width": coverage.get("width"),
        "top_k": coverage.get("top_k"),
        "attempts": coverage.get("attempts"),
        "truncated": bool(coverage.get("truncated")),
        "truncation_reasons": coverage.get("truncation_reasons", []),
    }

    records = []

    def emit(stage_id, label, status, reason_code, *, rule_ids=(), node_ids=(), candidate_ids=(),
             parent_deps=(), details=None, capture_complete=True):
        event_payload = {
            "request_id": req_id,
            "stage": stage_id,
            "label": label,
            "status": status,
            "reason_code": reason_code,
            "rule_ids": list(rule_ids),
            "node_ids": list(node_ids),
            "candidate_ids": list(candidate_ids),
            "parent_dependencies": list(parent_deps),
            "input_spans": spans,
            "budget": budget_info,
            "candidate_completeness": cand_completeness,
            "post_license_status": post_lic_status,
            "capture_complete": capture_complete,
            "details": details or {},
        }
        event_id = f"fda04a:ev:{_digest([trace_id, len(records), stage_id, status, reason_code])}"
        event_payload["event_id"] = event_id
        event_payload["evidence_refs"] = [f"sha256:{_digest(event_payload['details'])}"]
        records.append(event_payload)
        return event_id

    # Stage 1: boundary / POS
    pos_gaps = [t["id"] for t in tokens if not (set(t.get("pos_candidates", ())) - {"X"})]
    e1 = emit(
        "gsc01_boundary_pos", "词界/POS",
        "EXECUTED" if tokens else "NOT_OBSERVED",
        "POS_DOMAIN_GAP_PRESENT" if pos_gaps else "BOUNDARIES_AND_POS_WITNESSED",
        node_ids=[t["id"] for t in tokens],
        details={
            "token_count": len(tokens),
            "pos_gap_tokens": pos_gaps,
            "pos_routes": [t.get("pos_route") for t in tokens],
            "forced_pos_used": any(t.get("pos_forced") is not None for t in tokens),
            "segmentation": (stage_meta or {}).get("segmentation"),
        },
        capture_complete=stage_meta is not None,
    )

    # Stage 2: rule applicability
    if bypassed:
        e2 = emit(
            "gsc01_rule_applicability", "规则适用",
            "BYPASSED_SEARCH", "TEACHER_INJECTION_NO_SEARCH",
            parent_deps=[e1],
            details={"bypassed_search": True, "search_attempts": 0},
        )
    elif c_trace is None:
        e2 = emit(
            "gsc01_rule_applicability", "规则适用",
            "RECORD_MISSING", "CONSTRUCTOR_TRACE_ABSENT",
            parent_deps=[e1],
            details={},
            capture_complete=False,
        )
    else:
        applied = sorted((c_trace.get("rule_applied_counts") or {}).keys())
        disabled_hits = c_trace.get("disabled_hits") or {}
        rejections = c_trace.get("rule_rejections") or {}
        r_code = "DISABLED_RULES_HIT" if disabled_hits else ("RULES_APPLIED" if applied else "NO_RULE_APPLIED")
        e2 = emit(
            "gsc01_rule_applicability", "规则适用",
            "EXECUTED", r_code,
            rule_ids=applied,
            parent_deps=[e1],
            details={
                "disabled_rules": c_trace.get("disabled_rules", []),
                "disabled_hits": disabled_hits,
                "rule_applied_counts": c_trace.get("rule_applied_counts", {}),
                "top_rule_rejections": dict(list(rejections.items())[:15]),
                "leaf_option_counts": [len(x.get("projected_leaves", ())) for x in c_trace.get("leaves", ())],
            },
        )

    # Stage 3: composition
    if bypassed:
        e3 = emit(
            "gsc01_composition", "组合生成",
            "BYPASSED_SEARCH", "TEACHER_INJECTION_NO_SEARCH",
            parent_deps=[e2],
            details={"bypassed_search": True, "search_attempts": 0, "nodes_generated": 0},
        )
    elif c_trace is None:
        e3 = emit(
            "gsc01_composition", "组合生成",
            "RECORD_MISSING", "CONSTRUCTOR_TRACE_ABSENT",
            parent_deps=[e2],
            details={},
            capture_complete=False,
        )
    else:
        spanning_ids = c_trace.get("spanning_clause_ids", [])
        if spanning_ids:
            comp_reason = "COMPLETE_CLAUSE_GENERATED"
        elif forest:
            comp_reason = "PARTIAL_STRUCTURE_ONLY"
        else:
            comp_reason = "NO_CANDIDATE_GENERATED"
        e3 = emit(
            "gsc01_composition", "组合生成",
            "EXECUTED", comp_reason,
            rule_ids=sorted((c_trace.get("rule_applied_counts") or {}).keys()),
            node_ids=spanning_ids[:10],
            candidate_ids=[c["candidate_id"] for c in forest],
            parent_deps=[e2],
            details={
                "attempts": coverage.get("attempts", 0),
                "nodes_generated": coverage.get("nodes_generated", 0),
                "complete_clause_candidates_total": coverage.get("complete_clause_candidates_total", 0),
                "out_of_scope_cues": coverage.get("out_of_scope_cues", []),
            },
        )

    # Stage 4: retention / pruning
    if bypassed:
        e4 = emit(
            "gsc01_retention_pruning", "保留/剪枝",
            "BYPASSED_SEARCH", "TEACHER_INJECTION_NO_SEARCH",
            parent_deps=[e3],
            details={"bypassed_search": True},
        )
    elif c_trace is None:
        e4 = emit(
            "gsc01_retention_pruning", "保留/剪枝",
            "RECORD_MISSING", "CONSTRUCTOR_TRACE_ABSENT",
            parent_deps=[e3],
            details={},
            capture_complete=False,
        )
    else:
        pruned_ex = c_trace.get("pruned_examples", [])
        if coverage.get("truncated"):
            rp_reason = "+".join(coverage.get("truncation_reasons") or ["TRUNCATED"])
        elif coverage.get("duplicates_merged", 0) > 0:
            rp_reason = "RETAINED_WITH_DEDUP"
        else:
            rp_reason = "RETAINED_WITHOUT_TRUNCATION"
        e4 = emit(
            "gsc01_retention_pruning", "保留/剪枝",
            "EXECUTED", rp_reason,
            node_ids=[p["node_id"] for p in pruned_ex],
            candidate_ids=[c["candidate_id"] for c in forest],
            parent_deps=[e3],
            details={
                "retained": coverage.get("candidate_count_retained", 0),
                "width_pruned": coverage.get("width_pruned", 0),
                "width_replaced": coverage.get("width_replaced", 0),
                "duplicates_merged": coverage.get("duplicates_merged", 0),
                "truncated": bool(coverage.get("truncated")),
                "truncation_reasons": coverage.get("truncation_reasons", []),
                "pruned_examples_count": len(pruned_ex),
            },
        )

    # Stage 5: selection
    sel_id = [selected["candidate_id"]] if selected else []
    sel_rules = (
        selected["syntax_candidate"].get("rule_ids", [])
        if (selected and isinstance(selected.get("syntax_candidate"), dict))
        else []
    )
    sel_node = (
        [selected["syntax_candidate"]["root"]]
        if (selected and isinstance(selected.get("syntax_candidate"), dict) and selected["syntax_candidate"].get("root"))
        else []
    )
    e5 = emit(
        "gsc01_selection", "选择",
        "EXECUTED" if selected is not None else "NO_SELECTION",
        f"SELECTED_{selected['verdict']}" if selected else "NO_CANDIDATE_SELECTED",
        rule_ids=sel_rules,
        node_ids=sel_node,
        candidate_ids=sel_id,
        parent_deps=[e4],
        details={
            "selected_rank": selected.get("rank") if selected else None,
            "selected_score": selected.get("score") if selected else None,
            "forest_size": len(forest),
            "selected_completeness": selected.get("completeness") if selected else "NONE",
            "competing_candidate_ids": [c["candidate_id"] for c in forest[1:]],
        },
    )

    # Stage 6: independent structural validation
    val_valid = bool(val.get("valid"))
    val_issues = val.get("issues") or []
    e6 = emit(
        "gsc01_structural_validation", "结构验证",
        "EXECUTED",
        "VALID_STRUCTURE" if val_valid else ("REJECTED:" + ",".join(val_issues[:4]) if val_issues else "REJECTED_UNKNOWN"),
        rule_ids=sel_rules,
        node_ids=sel_node,
        candidate_ids=sel_id,
        parent_deps=[e5],
        details={
            "validator_version": val.get("validator_version"),
            "valid": val_valid,
            "verified_syntax": bool(val.get("verified_syntax")),
            "verdict": val.get("verdict"),
            "failed_checks": [k for k, ok in (val.get("checks") or {}).items() if not ok],
            "issues": val_issues,
            "search_attempts_used": val.get("search_attempts_used"),
            "bypassed_search": bool(val.get("bypassed_search")),
        },
    )

    # Stage 7: post-hoc read-only legacy valency compatibility
    lic_checked = bool(lic.get("checked"))
    e7 = emit(
        "gsc01_legacy_valency_compat", "旧配价兼容",
        "EXECUTED" if lic_checked else "SKIPPED",
        str(lic.get("status", "UNKNOWN")),
        node_ids=sel_node,
        candidate_ids=sel_id,
        parent_deps=[e6],
        details={
            "checked": lic_checked,
            "status": lic.get("status"),
            "predicate": lic.get("predicate"),
            "surface_family": lic.get("surface_family"),
            "missing_slots": lic.get("missing_slots", []),
            "blocks_complete_claim": bool(lic.get("blocks_complete_claim")),
            "legacy_frames_registered": lic.get("legacy_frames_registered"),
            "residual_collocation": bool(lic.get("residual_collocation")),
            "legacy_sse02_comparison": lic.get("legacy_sse02_comparison"),
            "gsc_grants_final_accept": bool((result.get("admission") or {}).get("gsc_grants_final_accept")),
        },
    )

    return {
        "ledger_version": LEDGER_VERSION,
        "request_id": req_id,
        "trace_id": trace_id,
        "capture_complete": all(r["capture_complete"] for r in records),
        "stage_count": len(records),
        "records": records,
    }
