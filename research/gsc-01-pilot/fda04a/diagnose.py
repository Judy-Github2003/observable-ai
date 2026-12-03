"""Evidence-based diagnostic classifier for FDA-04A (no answer back-filling!).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: classify witnessed execution outcomes into distinct failure/success
families (missing rule, POS domain gap, generation failure, pruned/truncated,
ranking failure, structural validation rejection, legacy valency block, unknown,
record missing) strictly from observed events. Absence of observation is NEVER
treated as proof of absence.
"""

DIAGNOSE_VERSION = "fda04a.diagnose.v1"

DIAGNOSIS_CODES = frozenset({
    "OK_COMPLETE_CANDIDATE",
    "LEGACY_VALENCY_BLOCKED",
    "MISSING_REQUIRED_SLOT_BLOCKED",
    "SCOPE_UNKNOWN_HELD",
    "STRUCTURAL_VALIDATION_REJECTED",
    "RANKING_FAILURE",
    "PRUNED_OR_TRUNCATED",
    "POS_DOMAIN_GAP",
    "MISSING_RULE",
    "GENERATION_FAILURE",
    "DISABLED_RULE_BLOCKED",
    "OUT_OF_SCOPE_BOUNDARY",
    "PARTIAL_PHRASE_OR_FRAGMENT",
    "RECORD_MISSING",
    "UNKNOWN",
})


def _core_matches_ref(cand, ref):
    """Compare a single candidate's core against a reference dict (evaluation-only)."""
    if not ref or ref.get("verdict") != "COMPLETE_CLAUSE" or ref.get("core") is None:
        return False
    c = cand.get("core")
    if c is None or cand.get("verdict") != "COMPLETE_CLAUSE":
        return False
    val = cand.get("structural_validation") or {}
    if not val.get("valid"):
        return False

    def eq(core_spec):
        want_voice = (core_spec.get("voice") or "ACTIVE").upper()
        got_voice = (c.get("voice") or "ACTIVE").upper()
        return (
            c.get("kind") == core_spec.get("kind")
            and got_voice == want_voice
            and (c.get("subject") or {}).get("head") == core_spec.get("subject")
            and (c.get("predicate") or {}).get("head") == core_spec.get("predicate")
            and [o.get("head") for o in c.get("objects", ())] == list(core_spec.get("objects") or [])
        )

    if eq(ref["core"]):
        return True
    for alt in ref.get("alternatives") or ():
        if alt.get("core") and eq(alt["core"]):
            return True
    return False


def diagnose(result, *, legacy_result=None, reference=None):
    """Classify witnessed execution events without back-filling traces from answers.

    Returns two clearly separated sections:
      - `execution_diagnosis`: computed strictly from witnessed `result` + `observation`.
      - `reference_diagnosis`: populated ONLY when `reference` is explicitly supplied
        (e.g. during dev evaluation or paired interventions), separating candidate
        existence (top-k) vs ranking failure vs POS gap vs generation failure.
    """
    obs = result.get("observation")
    ledger = (obs or {}).get("fda04a_ledger") if isinstance(obs, dict) else None
    raw_events = (obs or {}).get("raw_events") if isinstance(obs, dict) else None
    c_trace = (raw_events or {}).get("constructor_trace") if isinstance(raw_events, dict) else None

    if obs is None or ledger is None or not ledger.get("capture_complete"):
        exec_diag = {
            "code": "RECORD_MISSING",
            "certainty": "NOT_OBSERVED",
            "note": "Absence of observation does not prove absence of capability or failure.",
            "witnessed_stages": len((ledger or {}).get("records", ())),
        }
    else:
        tokens = result.get("tokens") or []
        coverage = result.get("coverage") or {}
        val = result.get("structural_validation") or {}
        lic = result.get("license_status") or {}
        adm = result.get("admission") or {}
        selected = result.get("selected_structure")

        pos_gaps = [t["id"] for t in tokens if not (set(t.get("pos_candidates", ())) - {"X"})]
        disabled_hits = (c_trace or {}).get("disabled_hits") or {}

        if not val.get("valid") and selected is not None:
            code = "STRUCTURAL_VALIDATION_REJECTED"
            ev = {"issues": val.get("issues", [])}
        elif disabled_hits and not adm.get("gsc_complete_claim"):
            code = "DISABLED_RULE_BLOCKED"
            ev = {"disabled_hits": disabled_hits}
        elif lic.get("blocks_complete_claim"):
            code = "MISSING_REQUIRED_SLOT_BLOCKED"
            ev = {"missing_slots": lic.get("missing_slots", []), "predicate": lic.get("predicate")}
        elif "SCOPE_UNKNOWN_HELD" in adm.get("reason_codes", ()):
            code = "SCOPE_UNKNOWN_HELD"
            ev = {"scopes": result.get("scopes", [])}
        elif adm.get("gsc_complete_claim"):
            # Check if legacy SSE-02 blocked this valid complete candidate due to valency!
            legacy_adm = (legacy_result or {}).get("admission") or (lic.get("legacy_sse02_comparison") or {})
            if lic.get("status") == "UNLICENSED_PREDICATE" or (
                legacy_adm and legacy_adm.get("status") != "ACCEPT"
                and "VERB_WITHOUT_INDEPENDENT_LICENSE" in legacy_adm.get("reason_codes", ())
            ):
                code = "LEGACY_VALENCY_BLOCKED"
                ev = {"predicate": lic.get("predicate"), "license_status": lic.get("status"),
                      "legacy_reasons": legacy_adm.get("reason_codes", [])}
            else:
                code = "OK_COMPLETE_CANDIDATE"
                ev = {"license_status": lic.get("status")}
        elif pos_gaps:
            code = "POS_DOMAIN_GAP"
            ev = {"pos_gap_tokens": pos_gaps}
        elif coverage.get("truncated") and "BUDGET_EXHAUSTED" in coverage.get("truncation_reasons", ()):
            code = "PRUNED_OR_TRUNCATED"
            ev = {"truncation_reasons": coverage.get("truncation_reasons", []), "attempts": coverage.get("attempts")}
        elif coverage.get("out_of_scope_cues"):
            code = "OUT_OF_SCOPE_BOUNDARY"
            ev = {"out_of_scope_cues": coverage.get("out_of_scope_cues", [])}
        elif selected is not None and selected.get("completeness") == "PARTIAL":
            code = "PARTIAL_PHRASE_OR_FRAGMENT"
            ev = {"verdict": selected.get("verdict"), "covered_tokens": coverage.get("covered_tokens"),
                  "token_count": coverage.get("token_count")}
        elif coverage.get("attempts", 0) == 0 and not (result.get("evidence") or {}).get("bypassed_search"):
            code = "MISSING_RULE"
            ev = {"rule_rejections": (c_trace or {}).get("rule_rejections", {})}
        else:
            code = "GENERATION_FAILURE"
            ev = {"rule_rejections": (c_trace or {}).get("rule_rejections", {})}

        exec_diag = {"code": code, "certainty": "OBSERVED", "evidence": ev}

    ref_diag = None
    if reference is not None:
        forest = result.get("candidate_forest") or []
        tokens = result.get("tokens") or []
        selected = result.get("selected_structure")
        if reference.get("verdict") == "COMPLETE_CLAUSE":
            top1_ok = selected is not None and _core_matches_ref(selected, reference)
            matched_ranks = [c["rank"] for c in forest if _core_matches_ref(c, reference)]
            gold_pos = reference.get("pos") or []
            missing_gold_pos = [
                {"index": i, "surface": t["surface"], "gold": g, "candidates": t.get("pos_candidates", [])}
                for i, (t, g) in enumerate(zip(tokens, gold_pos))
                if g and g not in set(t.get("pos_candidates", ()))
            ]
            if top1_ok:
                rc = "TOP1_CORRECT"
            elif matched_ranks:
                rc = "RANKING_FAILURE"
            elif missing_gold_pos:
                rc = "POS_DOMAIN_GAP"
            elif (result.get("coverage") or {}).get("truncated"):
                rc = "PRUNED_OR_TRUNCATED"
            elif (c_trace or {}).get("disabled_hits"):
                rc = "DISABLED_RULE_BLOCKED"
            elif not (result.get("structural_validation") or {}).get("valid") and selected is not None:
                rc = "STRUCTURAL_VALIDATION_REJECTED"
            elif (result.get("coverage") or {}).get("out_of_scope_cues"):
                rc = "OUT_OF_SCOPE_BOUNDARY"
            else:
                rc = "GENERATION_FAILURE"
            ref_diag = {
                "code": rc,
                "top1_core_match": top1_ok,
                "topk_core_match": bool(matched_ranks),
                "matched_ranks": matched_ranks,
                "missing_gold_pos": missing_gold_pos,
            }
        else:
            claimed = bool((result.get("admission") or {}).get("gsc_complete_claim"))
            ref_diag = {
                "code": "FALSE_COMPLETE_CLAIM" if claimed else "NON_CLAUSE_PROPERLY_HELD",
                "false_complete": claimed,
                "expected_verdict": reference.get("verdict"),
                "actual_verdict": (result.get("admission") or {}).get("gsc_structural_verdict"),
            }

    return {
        "diagnose_version": DIAGNOSE_VERSION,
        "request_id": result.get("request_id"),
        "execution_diagnosis": exec_diag,
        "reference_diagnosis": ref_diag,
    }
