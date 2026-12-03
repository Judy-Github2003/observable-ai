"""Paired counterfactual interventions and trace on/off parity suite for FDA-04A.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: execute controlled paired interventions on >=20 failure, >=10 success,
and >=10 negative control dev items:
  - old SSE-02 L5 vs GSC-01 valency-free vs GSC-01 + read-only compat
  - general rule ablation & restoration (proving causal effect and trace_id restore)
  - valency diagnostic isolation (separating valency block from structural ability)
  - corrupted POS & damaged structure probes (proving trace faithfulness)
  - trace on/off parity (<=50 items): functional equivalence, truncation, real latency
Never modifies frozen assets and never uses D/D2/C results as student scores.
"""
from collections import Counter
from hashlib import sha256
from statistics import median, quantiles

from gsc01.runtime import predict as gsc_predict
from sse02.runtime import predict as sse02_predict

from .diagnose import _core_matches_ref, diagnose

INTERVENTION_VERSION = "fda04a.interventions.v1"

# Candidate general rules prioritized for real ablation/restoration trials.
ABLATION_PRIORITY_RULES = (
    "gsc-vp-obj",
    "gsc-v-neg",
    "gsc-v-vol",
    "gsc-vp-cop",
    "gsc-vp-exist",
    "gsc-np-owner",
    "gsc-v-deg",
    "gsc-v-manner-adj",
    "gsc-clause-sv",
)


def _sse02_matches_ref(sse_res, ref):
    """Check whether frozen SSE-02 L5 accepted and matched the reference core & scopes."""
    if sse_res["admission"]["status"] != "ACCEPT" or not sse_res.get("cores"):
        return False
    if ref.get("verdict") != "COMPLETE_CLAUSE" or ref.get("core") is None:
        return False
    c0 = sse_res["cores"][0]
    want = ref["core"]
    kind_map = {
        "transitive": "TRANSITIVE", "intransitive": "INTRANSITIVE",
        "copula": "COPULA", "existential": "EXISTENTIAL",
        "possessive": "POSSESSIVE", "attribute": "PROPERTY",
        "passive": "TRANSITIVE", "ba": "TRANSITIVE",
    }
    got_kind = kind_map.get(str(c0.get("kind", "")).lower(), str(c0.get("kind", "")).upper())
    got_voice = "PASSIVE" if c0.get("kind") == "passive" else ("BA" if c0.get("kind") == "ba" else "ACTIVE")
    if (got_kind != want["kind"]
            or got_voice != (want.get("voice") or "ACTIVE")
            or (c0.get("subject") or {}).get("head") != want["subject"]
            or (c0.get("predicate") or {}).get("head") != want["predicate"]
            or [o.get("head") for o in c0.get("objects", ())] != list(want.get("objects") or [])):
        return False
    # Also check critical non-asserted scopes (e.g. NEGATION, VOLITION) so dropped negation counts as failure!
    sse_scopes = {str(s.get("kind", "")).upper() for s in sse_res.get("scopes", ())}
    norm_sse = set()
    for sk in sse_scopes:
        if sk in {"NEGATED", "NEGATION"}:
            norm_sse.add("NEGATION")
        elif sk in {"VOLITION", "WISH"}:
            norm_sse.add("VOLITION")
        elif sk == "MODAL":
            norm_sse.add("MODAL")
    for req_scope in ref.get("scopes") or ():
        if req_scope in {"NEGATION", "VOLITION", "MODAL"} and req_scope not in norm_sse:
            return False
    return True


def _corrupt_pos(gold_pos):
    """Produce a deliberately wrong POS sequence for corrupted-POS sensitivity tests."""
    swap = {
        "VERB": "PART",
        "ADJ": "PART",
        "NOUN": "PART",
        "PROPN": "PART",
        "PRON": "PART",
        "ADV": "NUM",
        "AUX": "NUM",
        "PART": "VERB",
        "DET": "VERB",
        "NUM": "ADP",
        "ADP": "NUM",
    }
    return [swap.get(p, "PART") for p in gold_pos]


def run_paired_interventions(cohorts, refs_by_id, env, *, budget=2048, width=8, top_k=5):
    """Run controlled paired interventions across failure (>=20), success (>=10), negative (>=10) cohorts."""
    summary = Counter()
    records = []
    ablation_trials = []
    valency_isolation_trials = []
    corrupt_pos_trials = []

    for cohort_name in ("failure", "success", "negative"):
        rows = cohorts[cohort_name]
        for row in rows:
            cid = row["id"]
            ref = refs_by_id[cid]
            inp = {"id": row["id"], "text": row["text"], "tokens": row["tokens"]}
            summary[f"{cohort_name}/cases"] += 1

            # 1. Frozen SSE-02 L5 baseline (same boundaries, frozen valency gate).
            old_l5 = sse02_predict(inp, env.sse, arm="A", profile="L5", observe=True)
            old_ok = _sse02_matches_ref(old_l5, ref) if cohort_name != "negative" else (old_l5["admission"]["status"] != "ACCEPT")

            # 2. GSC-01 valency-free (compat=False).
            gsc_free = gsc_predict(inp, env, arm="A", budget=budget, width=width, top_k=top_k,
                                   compat=False, observe=True)
            # 3. GSC-01 + read-only compatibility check (compat=True).
            gsc_compat = gsc_predict(inp, env, arm="A", budget=budget, width=width, top_k=top_k,
                                     compat=True, observe=True)

            diag_compat = diagnose(gsc_compat, legacy_result=old_l5, reference=ref)

            if cohort_name != "negative":
                cand_appears = any(_core_matches_ref(c, ref) for c in gsc_compat["candidate_forest"])
                sel = gsc_compat["selected_structure"]
                top1_recovered = sel is not None and _core_matches_ref(sel, ref)
                perm_unchanged = (gsc_compat["admission"]["gsc_grants_final_accept"] is False
                                  and gsc_compat["admission"]["status"] != "ACCEPT")
                summary[f"{cohort_name}/old_l5_ok"] += int(old_ok)
                summary[f"{cohort_name}/gsc_free_topk_appears"] += int(
                    any(_core_matches_ref(c, ref) for c in gsc_free["candidate_forest"])
                )
                summary[f"{cohort_name}/gsc_compat_topk_appears"] += int(cand_appears)
                summary[f"{cohort_name}/gsc_compat_top1_recovered"] += int(top1_recovered)
                summary[f"{cohort_name}/final_permission_unchanged"] += int(perm_unchanged)
            else:
                old_false_accept = old_l5["admission"]["status"] == "ACCEPT"
                gsc_free_complete = bool(gsc_free["admission"]["gsc_complete_claim"])
                gsc_compat_complete = bool(gsc_compat["admission"]["gsc_complete_claim"])
                cand_appears = False
                top1_recovered = not gsc_compat_complete
                perm_unchanged = (gsc_compat["admission"]["gsc_grants_final_accept"] is False
                                  and gsc_compat["admission"]["status"] != "ACCEPT")
                summary[f"{cohort_name}/old_l5_false_accept"] += int(old_false_accept)
                summary[f"{cohort_name}/gsc_free_false_complete"] += int(gsc_free_complete)
                summary[f"{cohort_name}/gsc_compat_false_complete"] += int(gsc_compat_complete)
                summary[f"{cohort_name}/final_permission_unchanged"] += int(perm_unchanged)

            # 4. Rule ablation + restoration on failure & success items where a general rule was used.
            ablation_rec = None
            used_rules = set(gsc_compat["evidence"]["rules_applied"])
            target_rule = next((rk for rk in ABLATION_PRIORITY_RULES if rk in used_rules), None)
            if cohort_name in {"failure", "success"} and target_rule and top1_recovered:
                ablated = gsc_predict(inp, env, arm="A", budget=budget, width=width, top_k=top_k,
                                      disabled_rules=(target_rule,), compat=True, observe=True)
                restored = gsc_predict(inp, env, arm="A", budget=budget, width=width, top_k=top_k,
                                       disabled_rules=(), compat=True, observe=True)
                abl_sel = ablated["selected_structure"]
                abl_still_ok = abl_sel is not None and _core_matches_ref(abl_sel, ref)
                restored_exact = restored["trace_id"] == gsc_compat["trace_id"]
                ledger_hit = bool(
                    ablated["observation"]["raw_events"]["constructor_trace"]["disabled_hits"].get(target_rule, 0) > 0
                )
                ablation_rec = {
                    "id": cid, "cohort": cohort_name, "disabled_rule": target_rule,
                    "before_ok": True, "ablated_ok": abl_still_ok,
                    "effect_observed": not abl_still_ok,
                    "ledger_witnessed_disabled_rule": ledger_hit,
                    "restored_exact_trace_id": restored_exact,
                    "before_trace_id": gsc_compat["trace_id"],
                    "ablated_trace_id": ablated["trace_id"],
                    "restored_trace_id": restored["trace_id"],
                }
                ablation_trials.append(ablation_rec)
                summary["ablation/cases"] += 1
                summary["ablation/effect_observed"] += int(not abl_still_ok)
                summary["ablation/ledger_witnessed"] += int(ledger_hit)
                summary["ablation/restored_exact"] += int(restored_exact)

            # 5. Valency diagnostic isolation on unlicensed-verb failure items.
            val_iso_rec = None
            if (cohort_name == "failure"
                    and gsc_compat["license_status"]["status"] == "UNLICENSED_PREDICATE"
                    and ref.get("core") and ref["core"].get("kind") in {"TRANSITIVE", "INTRANSITIVE"}):
                pred_word = ref["core"]["predicate"]
                fam = "transitive" if ref["core"]["kind"] == "TRANSITIVE" else "intransitive"
                old_with_v = sse02_predict(inp, env.sse, arm="A", profile="L5",
                                           review={pred_word: fam}, observe=True)
                old_v_ok = _sse02_matches_ref(old_with_v, ref)
                val_iso_rec = {
                    "id": cid, "predicate": pred_word, "diagnostic_family": fam,
                    "old_l5_status": old_l5["admission"]["status"],
                    "old_l5_reasons": old_l5["admission"]["reason_codes"],
                    "old_l5_with_v_review_status": old_with_v["admission"]["status"],
                    "old_l5_with_v_review_ok": old_v_ok,
                    "gsc_valency_free_top1_ok": bool(
                        gsc_free["selected_structure"] and _core_matches_ref(gsc_free["selected_structure"], ref)
                    ),
                    "gsc_compat_license_status": gsc_compat["license_status"]["status"],
                    "gsc_grants_final_accept": gsc_compat["admission"]["gsc_grants_final_accept"],
                }
                valency_isolation_trials.append(val_iso_rec)
                summary["valency_isolation/cases"] += 1
                summary["valency_isolation/old_blocked_then_v_rescued"] += int(
                    (not old_ok) and old_v_ok
                )
                summary["valency_isolation/gsc_recovered_without_license"] += int(
                    val_iso_rec["gsc_valency_free_top1_ok"]
                    and not val_iso_rec["gsc_grants_final_accept"]
                )

            # 6. Corrupted POS sensitivity probe (on first 10 failure + 5 success items).
            cpos_rec = None
            if (cohort_name == "failure" and len(corrupt_pos_trials) < 10) or (
                cohort_name == "success" and len(corrupt_pos_trials) < 15
            ):
                if ref.get("pos"):
                    bad_pos = _corrupt_pos(ref["pos"])
                    bad_res = gsc_predict(inp | {"pos": bad_pos}, env, arm="C",
                                          budget=budget, width=width, top_k=top_k,
                                          compat=True, observe=True)
                    bad_sel = bad_res["selected_structure"]
                    bad_ok = bad_sel is not None and _core_matches_ref(bad_sel, ref)
                    trace_changed = bad_res["trace_id"] != gsc_compat["trace_id"]
                    cpos_rec = {
                        "id": cid, "cohort": cohort_name,
                        "normal_ok": top1_recovered, "corrupt_pos_ok": bad_ok,
                        "corrupt_verdict": bad_res["admission"]["gsc_structural_verdict"],
                        "trace_changed": trace_changed,
                        "forced_pos_witnessed_in_ledger": bool(
                            bad_res["observation"]["fda04a_ledger"]["records"][0]["details"].get("forced_pos_used")
                        ),
                    }
                    corrupt_pos_trials.append(cpos_rec)
                    summary["corrupt_pos/cases"] += 1
                    summary["corrupt_pos/degraded_as_expected"] += int(not bad_ok)
                    summary["corrupt_pos/trace_changed"] += int(trace_changed)

            records.append({
                "id": cid,
                "cohort": cohort_name,
                "text": row["text"],
                "old_l5_status": old_l5["admission"]["status"],
                "old_l5_reasons": old_l5["admission"]["reason_codes"],
                "old_l5_ok": old_ok,
                "gsc_free_verdict": gsc_free["admission"]["gsc_structural_verdict"],
                "gsc_free_claim": gsc_free["admission"]["gsc_complete_claim"],
                "gsc_compat_verdict": gsc_compat["admission"]["gsc_structural_verdict"],
                "gsc_compat_claim": gsc_compat["admission"]["gsc_complete_claim"],
                "gsc_compat_license": gsc_compat["license_status"]["status"],
                "gsc_grants_final_accept": gsc_compat["admission"]["gsc_grants_final_accept"],
                "candidate_appears": cand_appears,
                "top1_recovered": top1_recovered,
                "final_permission_unchanged": perm_unchanged,
                "diagnosis": diag_compat,
                "ablation": ablation_rec,
                "valency_isolation": val_iso_rec,
                "corrupt_pos": cpos_rec,
            })

    return {
        "intervention_version": INTERVENTION_VERSION,
        "cohort_sizes": {k: len(v) for k, v in cohorts.items()},
        "summary": dict(summary),
        "ablation_trials": ablation_trials,
        "valency_isolation_trials": valency_isolation_trials,
        "corrupt_pos_trials": corrupt_pos_trials,
        "records": records,
    }


def run_trace_parity(rows, env, *, max_cases=45, budget=2048, width=8, top_k=5):
    """Run trace OFF vs trace ON paired timing and functional equivalence check (<=50 items)."""
    subset = list(rows)[:min(max_cases, 50)]
    off_ms, on_ms = [], []
    equivalent = 0
    truncated_off = 0
    truncated_on = 0
    per_case = []

    for row in subset:
        inp = {"id": row["id"], "text": row["text"], "tokens": row["tokens"]}
        # Deterministic alternating order per item ID to cancel warm-cache bias.
        order = (False, True) if (sha256(row["id"].encode("utf-8")).digest()[0] % 2 == 0) else (True, False)
        pair = {}
        for obs in order:
            pair[obs] = gsc_predict(inp, env, arm="A", budget=budget, width=width, top_k=top_k,
                                    compat=True, observe=obs)
        eq = pair[False]["trace_id"] == pair[True]["trace_id"]
        equivalent += int(eq)
        truncated_off += int(bool(pair[False]["coverage"]["truncated"]))
        truncated_on += int(bool(pair[True]["coverage"]["truncated"]))
        off_ms.append(pair[False]["latency_ms"])
        on_ms.append(pair[True]["latency_ms"])
        per_case.append({
            "id": row["id"],
            "order": ["on" if o else "off" for o in order],
            "functional_equivalent": eq,
            "trace_id_off": pair[False]["trace_id"],
            "trace_id_on": pair[True]["trace_id"],
            "truncated_off": pair[False]["coverage"]["truncated"],
            "truncated_on": pair[True]["coverage"]["truncated"],
            "latency_off_ms": pair[False]["latency_ms"],
            "latency_on_ms": pair[True]["latency_ms"],
        })

    def stats(vals):
        if not vals:
            return {"n": 0, "p50": None, "p95": None, "mean": None}
        p95 = quantiles(vals, n=20, method="inclusive")[18] if len(vals) > 1 else vals[0]
        return {"n": len(vals), "p50": round(median(vals), 4), "p95": round(p95, 4),
                "mean": round(sum(vals) / len(vals), 4)}

    return {
        "cases": len(subset),
        "functional_equivalent": equivalent,
        "all_equivalent": equivalent == len(subset),
        "truncated_off": truncated_off,
        "truncated_on": truncated_on,
        "latency_off_ms": stats(off_ms),
        "latency_on_ms": stats(on_ms),
        "records": per_case,
    }
