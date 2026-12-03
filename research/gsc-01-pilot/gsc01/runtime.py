"""Top-level GSC-01 runtime separating construction, validation, compatibility, and admission.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: provide a clean, directly callable entry point returning every required
interface field (request_id, raw_text, tokens/spans, candidate_forest,
selected_structure, core_candidates, modifiers, scopes, coverage,
structural_validation, license_status, admission, evidence, trace_id), while
enforcing zero world writes, zero Def calls, zero final ACCEPT grants by GSC-01,
and strict trace on/off functional equivalence.
"""
from time import perf_counter

from .adapter import (
    adapt_request,
    adapt_tokens,
    make_request_id,
    stable_digest,
    stem_evidence,
)
from .compatibility import check_compatibility
from .constructor import CONSTRUCTOR_VERSION, construct
from .validator import VALIDATOR_VERSION, validate_structure

RUNTIME_VERSION = "gsc01.runtime.v1"


def _finalize_token_pos(tokens, selected_candidate):
    """Attach chosen structural POS without overwriting independent POS provenance."""
    chosen_pos = None
    if selected_candidate is not None:
        syn = selected_candidate.get("syntax_candidate") or {}
        if syn.get("token_pos") and len(syn["token_pos"]) == len(tokens):
            chosen_pos = syn["token_pos"]
    out = []
    for idx, tok in enumerate(tokens):
        p = chosen_pos[idx] if (chosen_pos and chosen_pos[idx]) else tok.get("pos_contextual")
        # Strip full sense dicts from compact output? No, keep sense_refs & compact sense_candidates
        # so Class/sense references are preserved per task requirement §2!
        out.append({
            "id": tok["id"],
            "index": tok["index"],
            "surface": tok["surface"],
            "span": tok["span"],
            "lexeme_id": tok["lexeme_id"],
            "sense_refs": tok.get("sense_refs", []),
            "semantic_types": tok.get("semantic_types", []),
            "pos_candidates": tok.get("pos_candidates", []),
            "pos_lexical_top1": tok.get("pos_lexical_top1"),
            "pos_contextual": tok.get("pos_contextual"),
            "pos_selected": p,
            "pos_confidence": tok.get("pos_confidence"),
            "pos_route": tok.get("pos_route"),
            "pos_forced": tok.get("pos_forced"),
            "new_evidence_hits": tok.get("new_evidence_hits", 0),
        })
    return out


def _decide_admission(selected, validation, license_status, coverage):
    """Strictly separate structural candidate validity from final admission.

    Hard pilot invariant: gsc_grants_final_accept is ALWAYS False, and status is
    NEVER elevated to ACCEPT by GSC-01.
    """
    reasons = []
    if selected is None:
        verdict = "OUT_OF_SCOPE" if coverage.get("out_of_scope_cues") else "NO_CANDIDATE"
        reasons.append("NO_SPANNING_CANDIDATE")
        if coverage.get("out_of_scope_cues"):
            reasons.extend(coverage["out_of_scope_cues"])
        return {
            "gsc_structural_verdict": verdict,
            "gsc_complete_claim": False,
            "gsc_grants_final_accept": False,
            "status": "REJECT" if verdict == "NO_CANDIDATE" else "UNRESOLVED",
            "reason_codes": reasons,
            "world_fact_writes": 0,
            "def_invocations": 0,
        }

    cand_verdict = selected["verdict"]
    if not validation["valid"]:
        reasons.append("STRUCTURAL_VALIDATION_FAILED")
        reasons.extend(validation["issues"])
        return {
            "gsc_structural_verdict": "ILL_FORMED",
            "gsc_complete_claim": False,
            "gsc_grants_final_accept": False,
            "status": "REJECT",
            "reason_codes": reasons,
            "world_fact_writes": 0,
            "def_invocations": 0,
        }

    if selected["completeness"] != "COMPLETE" or cand_verdict != "COMPLETE_CLAUSE":
        reasons.append(cand_verdict)
        if coverage.get("out_of_scope_cues"):
            reasons.extend(coverage["out_of_scope_cues"])
        return {
            "gsc_structural_verdict": cand_verdict,
            "gsc_complete_claim": False,
            "gsc_grants_final_accept": False,
            "status": "REJECT" if cand_verdict in {"PHRASE_ONLY", "MISSING_SUBJECT", "ILL_FORMED"} else "UNRESOLVED",
            "reason_codes": reasons,
            "world_fact_writes": 0,
            "def_invocations": 0,
        }

    # Complete & independently validated syntax candidate.
    scopes = {s["kind"] for s in selected.get("scopes", ())}
    if "SCOPE_UNKNOWN" in scopes:
        reasons.extend(["GSC_CANDIDATE_VALID", "SCOPE_UNKNOWN_HELD", "GSC_PILOT_NO_FINAL_ACCEPT"])
        return {
            "gsc_structural_verdict": "COMPLETE_CLAUSE",
            "gsc_complete_claim": False,
            "gsc_grants_final_accept": False,
            "status": "UNRESOLVED",
            "reason_codes": reasons,
            "world_fact_writes": 0,
            "def_invocations": 0,
        }

    if license_status.get("blocks_complete_claim"):
        miss = license_status.get("missing_slots") or []
        reasons.append("MISSING_REQUIRED_SLOT:" + ",".join(miss))
        reasons.append("SURFACE_CANDIDATE_BLOCKED_BY_REVIEWED_VALENCY")
        return {
            "gsc_structural_verdict": "MISSING_REQUIRED_OBJECT" if "object" in miss else "MISSING_REQUIRED_SLOT",
            "gsc_complete_claim": False,
            "gsc_grants_final_accept": False,
            "status": "REJECT",
            "reason_codes": reasons,
            "world_fact_writes": 0,
            "def_invocations": 0,
        }

    reasons.append("GSC_CANDIDATE_VALID")
    if license_status.get("checked"):
        reasons.append("POST_LICENSE:" + str(license_status.get("status")))
    else:
        reasons.append("POST_LICENSE:SKIPPED")
    if license_status.get("residual_collocation"):
        reasons.append("RESIDUAL_COLLOCATION_DIAGNOSTIC")
    reasons.append("GSC_PILOT_NO_FINAL_ACCEPT")

    return {
        "gsc_structural_verdict": "COMPLETE_CLAUSE",
        "gsc_complete_claim": True,
        "gsc_grants_final_accept": False,
        "status": "UNRESOLVED",
        "reason_codes": reasons,
        "world_fact_writes": 0,
        "def_invocations": 0,
    }


def predict(row, env=None, *, arm="A", budget=2048, width=8, top_k=5,
            disabled_rules=(), compat=True, valency_mode="open",
            include_legacy_compare=False, observe=False,
            adapted_tokens=None):
    """Run GSC-01 on a single request row (or directly on adapted SSE-02 tokens).

    - Arms A/B: student autonomous POS & structural construction (no gold POS, no valency gate).
    - Arm C: diagnostic teacher POS (never counts toward student scores).
    - Arms D/D2: direct teacher/tampered syntax_object injection into independent validator
      with search_attempts == 0 and bypassed_search == True!
    - Trace parity: `trace_id` hashes ONLY functional output (excludes `observation` and `latency_ms`).
    """
    started = perf_counter()
    req_id = make_request_id(row, arm)
    stem_fn = (lambda w: stem_evidence(w, env)) if env is not None else None

    if adapted_tokens is not None:
        raw_text = row["text"]
        tokens = adapt_tokens(raw_text, adapted_tokens, forced_pos=row.get("pos") if arm == "C" else None)
        stage_meta = {"arm": arm, "segmentation": {"direct_adapted": True}, "sidecar_active": env is not None and env.index is not None}
    else:
        if env is None:
            raise ValueError("env is required unless adapted_tokens is supplied")
        raw_text, tokens, stage_meta = adapt_request(row, env, arm=arm, observe_pos=observe)

    spans = [tok["span"] for tok in tokens]
    bypassed_search = arm in {"D", "D2"}

    if bypassed_search:
        # True D / D2 structural injection: NEVER calls chart constructor; search_attempts == 0!
        injected = row.get("syntax_object")
        inj_core = row.get("core_object")
        inj_mods = row.get("modifiers_object", [])
        inj_scopes = row.get("scopes_object", [])
        val = validate_structure(
            raw_text, tokens, injected,
            core=inj_core, modifiers=inj_mods, scopes=inj_scopes,
            require_complete_clause=True,
            search_attempts=0, bypassed_search=True,
            stem_lookup=stem_fn,
        )
        selected = {
            "candidate_id": "gsc01:injected:" + (injected.get("root", "none") if isinstance(injected, dict) else "none"),
            "rank": 1,
            "completeness": "COMPLETE" if (isinstance(injected, dict) and injected.get("full_coverage")) else "PARTIAL",
            "verdict": "COMPLETE_CLAUSE" if val["valid"] else "ILL_FORMED",
            "score": None,
            "syntax_candidate": injected,
            "verified_syntax": injected if val["valid"] else None,
            "core": inj_core,
            "modifiers": inj_mods,
            "scopes": inj_scopes,
            "structural_validation": val,
        }
        forest = [selected]
        coverage = {
            "token_count": len(tokens),
            "covered_tokens": len(injected.get("coverage", [])) if isinstance(injected, dict) else 0,
            "full_span_covered": bool(isinstance(injected, dict) and injected.get("full_coverage")),
            "completeness": selected["completeness"],
            "complete_clause_candidates_total": 0,
            "candidate_count_retained": 1,
            "top_k": top_k,
            "budget": budget,
            "width": width,
            "attempts": 0,
            "nodes_generated": 0,
            "width_pruned": 0,
            "width_replaced": 0,
            "duplicates_merged": 0,
            "forest_duplicates_merged": 0,
            "truncated": False,
            "truncation_reasons": [],
            "out_of_scope_cues": [],
        }
        c_trace = {
            "constructor_version": CONSTRUCTOR_VERSION,
            "bypassed_search": True,
            "search_attempts": 0,
            "disabled_rules": sorted(disabled_rules),
            "disabled_hits": {},
            "leaves": [],
            "rule_applied_counts": {},
            "rule_rejections": {},
            "pruned_examples": [],
            "spanning_clause_ids": [],
        }
    else:
        built = construct(
            raw_text, tokens,
            budget=budget, width=width, top_k=top_k,
            disabled_rules=disabled_rules,
            stem_lookup=stem_fn,
        )
        forest = built["candidate_forest"]
        coverage = built["coverage"]
        c_trace = built["trace"]
        c_trace["bypassed_search"] = False

        # Run independent structural validator on EVERY retained candidate without trusting constructor flags!
        for cand in forest:
            req_complete = cand["completeness"] == "COMPLETE"
            v = validate_structure(
                raw_text, tokens, cand["syntax_candidate"],
                core=cand["core"], modifiers=cand["modifiers"], scopes=cand["scopes"],
                require_complete_clause=req_complete,
                search_attempts=coverage["attempts"], bypassed_search=False,
                stem_lookup=stem_fn,
            )
            cand["structural_validation"] = v
            cand["verified_syntax"] = cand["syntax_candidate"] if v["valid"] else None

        # FDA-04A Repair R3: pick highest-ranked independently valid candidate (respecting
        # top-ranked PHRASE_ONLY when a spanning NP outscores a spurious secondary-POS clause).
        selected = next((c for c in forest if c["structural_validation"]["valid"]), None)
        if selected is None and forest:
            selected = forest[0]

    val_selected = (
        selected["structural_validation"] if selected is not None else {
            "validator_version": VALIDATOR_VERSION,
            "valid": False,
            "verified_syntax": False,
            "verdict": "NO_CANDIDATE",
            "checks": {},
            "issues": ["NO_CANDIDATE_TO_VALIDATE"],
            "search_attempts_used": coverage["attempts"],
            "bypassed_search": bypassed_search,
        }
    )

    # Optional read-only post-hoc compatibility check (NEVER called inside construct()).
    legacy_res = None
    if compat and include_legacy_compare and env is not None and arm in {"A", "B", "C"}:
        from sse02.runtime import predict as sse02_predict
        legacy_res = sse02_predict(row, env.sse, arm=arm, profile="L5", observe=False)

    if compat:
        compat_core = selected["core"] if (selected and selected["completeness"] == "COMPLETE") else None
        license_status = check_compatibility(
            compat_core,
            val_selected,
            env,
            valency_mode=valency_mode,
            legacy_result=legacy_res,
        )
    else:
        license_status = {
            "compat_version": "gsc01.compat.v1",
            "checked": False,
            "status": "SKIPPED",
            "predicate": selected["core"]["predicate"]["head"] if (selected and selected.get("core")) else None,
            "surface_family": selected["core"]["kind"] if (selected and selected.get("core")) else None,
            "overt_slots": [],
            "missing_slots": [],
            "legacy_frames_registered": None,
            "licensed_frames": [],
            "residual_collocation": False,
            "blocks_complete_claim": False,
            "legacy_sse02_comparison": None,
        }

    admission = _decide_admission(selected, val_selected, license_status, coverage)

    core_candidates = [
        {
            "candidate_id": c["candidate_id"],
            "rank": c["rank"],
            "score": c["score"],
            "completeness": c["completeness"],
            "verified": bool(c["structural_validation"]["valid"]),
            "core": c["core"],
            "modifiers": c["modifiers"],
            "scopes": c["scopes"],
        }
        for c in forest
        if c.get("core") is not None
    ]

    final_tokens = _finalize_token_pos(tokens, selected)
    rules_applied = sorted(
        selected["syntax_candidate"].get("rule_ids", [])
        if (selected and isinstance(selected.get("syntax_candidate"), dict))
        else []
    )

    functional = {
        "id": row.get("id"),
        "request_id": req_id,
        "arm": arm,
        "runtime_version": RUNTIME_VERSION,
        "raw_text": raw_text,
        "tokens": final_tokens,
        "spans": spans,
        "candidate_forest": forest,
        "selected_structure": selected,
        "core_candidates": core_candidates,
        "modifiers": selected["modifiers"] if selected else [],
        "scopes": selected["scopes"] if selected else [],
        "coverage": coverage,
        "structural_validation": val_selected,
        "license_status": license_status,
        "admission": admission,
        "evidence": {
            "constructor_version": CONSTRUCTOR_VERSION,
            "validator_version": VALIDATOR_VERSION,
            "rules_applied": rules_applied,
            "disabled_rules": sorted(disabled_rules),
            "budget_receipt": {
                "budget": budget,
                "width": width,
                "top_k": top_k,
                "attempts": coverage["attempts"],
                "truncated": coverage["truncated"],
                "truncation_reasons": coverage["truncation_reasons"],
            },
            "determinism": "deterministic_score_and_id_tiebreak",
            "search_attempts": coverage["attempts"],
            "bypassed_search": bypassed_search,
        },
    }
    trace_id = stable_digest(functional)
    output = dict(functional, trace_id=trace_id, latency_ms=round((perf_counter() - started) * 1000.0, 4))

    if observe:
        # Lazily attach FDA-04A ledger; FDA-04A is NEVER a required precondition for generation.
        raw_events = {
            "stage_meta": stage_meta,
            "constructor_trace": c_trace,
        }
        try:
            from fda04a.ledger import build_ledger
            ledger = build_ledger(output, raw_events)
        except Exception as exc:
            ledger = {"error": str(exc), "capture_complete": False, "records": []}
        output["observation"] = {
            "raw_events": raw_events,
            "fda04a_ledger": ledger,
        }

    return output
