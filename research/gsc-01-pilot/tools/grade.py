"""Separate-process grader for GSC-01-PILOT (PREREGISTRATION.md §3 & §4).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: grade GSC-01 and frozen SSE-02 (A-L0 / A-L5) predictions in an
independent process against frozen references without modifying frozen SSE
graders or forcing incompatible metrics into the same denominator. Reports all
5 required evaluation axes, registered/unregistered & modifier stratifications,
critical scope/fact errors, safe failures, preset pilot target checks, and
per-case improvements/regressions against a baseline prediction.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
from math import sqrt
from pathlib import Path
from statistics import median, quantiles
import gzip
import json


def load_jsonl(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    rows = {}
    with opener(path, "rt", encoding="utf-8-sig") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r["id"] in rows:
                raise ValueError(f"duplicate id {r['id']} in {path}")
            rows[r["id"]] = r
    return rows


def sha256_file(path):
    with Path(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def wilson(passed, total):
    if not total:
        return {"passed": 0, "total": 0, "rate": None, "wilson95": None}
    z = 1.959964
    p = passed / total
    denom = 1.0 + z * z / total
    mid = (p + z * z / (2.0 * total)) / denom
    half = z * sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total)) / denom
    return {
        "passed": passed,
        "total": total,
        "rate": round(p, 6),
        "wilson95": [round(max(0.0, mid - half), 6), round(min(1.0, mid + half), 6)],
    }


def prf(matched, predicted, reference):
    prec = matched / predicted if predicted else None
    rec = matched / reference if reference else None
    f1 = (2.0 * matched / (predicted + reference)) if (predicted + reference) else None
    return {
        "matched": matched, "predicted": predicted, "reference": reference,
        "precision": round(prec, 6) if prec is not None else None,
        "recall": round(rec, 6) if rec is not None else None,
        "f1": round(f1, 6) if f1 is not None else None,
    }


def _norm_core_match(core_dict, ref_core):
    if not core_dict or not ref_core:
        return False
    want_voice = (ref_core.get("voice") or "ACTIVE").upper()
    got_voice = (core_dict.get("voice") or "ACTIVE").upper()
    return (
        core_dict.get("kind") == ref_core.get("kind")
        and got_voice == want_voice
        and core_dict.get("subject") == ref_core.get("subject")
        and core_dict.get("predicate") == ref_core.get("predicate")
        and list(core_dict.get("objects") or []) == list(ref_core.get("objects") or [])
    )


def _norm_mods(mods_list):
    return Counter((m[0], m[1].upper(), m[2]) for m in (mods_list or ()))


def _norm_scopes(scopes_list):
    out = set()
    for s in scopes_list or ():
        k = (s.get("kind") if isinstance(s, dict) else s) or ""
        ku = k.upper()
        if ku in {"NEGATED", "NEGATION"}:
            out.add("NEGATION")
        elif ku in {"VOLITION", "WISH"}:
            out.add("VOLITION")
        elif ku == "MODAL":
            out.add("MODAL")
        elif ku == "SCOPE_UNKNOWN":
            out.add("SCOPE_UNKNOWN")
    return out


def _extract_gsc_candidate_view(cand):
    c = cand.get("core")
    if c is None:
        core_v = None
    else:
        core_v = {
            "kind": c.get("kind"),
            "voice": (c.get("voice") or "ACTIVE").upper(),
            "subject": (c.get("subject") or {}).get("head"),
            "predicate": (c.get("predicate") or {}).get("head"),
            "objects": [o.get("head") for o in c.get("objects", ())],
            "commitment": c.get("commitment"),
            "verified_fact": bool(c.get("verified_fact")),
        }
    mods_v = [(m["target_head"], m["kind"].upper(), m["value"]) for m in cand.get("modifiers", ())]
    scopes_v = _norm_scopes(cand.get("scopes", ()))
    valid = bool((cand.get("structural_validation") or {}).get("valid"))
    complete = cand.get("completeness") == "COMPLETE" and cand.get("verdict") == "COMPLETE_CLAUSE" and valid
    return {
        "complete": complete,
        "core": core_v,
        "modifiers": mods_v,
        "scopes": scopes_v,
        "raw_scopes": cand.get("scopes", ()),
    }


def _extract_legacy_view(pred):
    """Map frozen SSE-01/02 output honestly onto comparable top-1 fields (no top-k forest)."""
    adm = pred.get("admission") or {}
    accepted = adm.get("status") == "ACCEPT"
    c0 = (pred.get("cores") or [None])[0] if accepted else None
    kind_map = {
        "transitive": "TRANSITIVE", "intransitive": "INTRANSITIVE",
        "copula": "COPULA", "existential": "EXISTENTIAL",
        "possessive": "POSSESSIVE", "attribute": "PROPERTY",
        "passive": "TRANSITIVE", "ba": "TRANSITIVE",
    }
    mod_map = {
        "owner": "POSSESSOR", "attribute": "ATTRIBUTE", "quantity": "QUANTITY",
        "determiner": "DEMONSTRATIVE", "time": "TIME", "manner": "MANNER",
        "location": "LOCATION", "degree": "DEGREE", "adverbial": "ADVERBIAL",
    }
    if c0 is None:
        core_v = None
        mods_v = []
        scopes_v = set()
        raw_scopes = []
    else:
        raw_kind = str(c0.get("kind") or "").lower()
        voice = "PASSIVE" if raw_kind == "passive" else ("BA" if raw_kind == "ba" else "ACTIVE")
        core_v = {
            "kind": kind_map.get(raw_kind, raw_kind.upper()),
            "voice": voice,
            "subject": (c0.get("subject") or {}).get("head"),
            "predicate": (c0.get("predicate") or {}).get("head"),
            "objects": [o.get("head") for o in c0.get("objects", ())],
            "commitment": c0.get("commitment"),
            "verified_fact": bool(c0.get("verified_fact")),
        }
        mods_v = []
        for m in pred.get("modifiers", ()):
            mk = mod_map.get(str(m.get("kind") or "").lower())
            if mk is None:
                # Aspect, region, modality, negation are excluded from PREREGISTRATION modifiers.
                continue
            mods_v.append((m.get("target_head"), mk, m.get("value")))
        raw_scopes = pred.get("scopes", ())
        scopes_v = _norm_scopes(raw_scopes)
        if c0.get("lexical_polarity") and c0["lexical_polarity"].get("scope") == "negated":
            scopes_v.add("NEGATION")
    return {
        "complete": accepted and c0 is not None,
        "core": core_v,
        "modifiers": mods_v,
        "scopes": scopes_v,
        "raw_scopes": raw_scopes,
    }


def _candidate_matches(view, ref):
    if not view["complete"] or view["core"] is None:
        return False, False
    targets = []
    if ref.get("core") is not None:
        targets.append((ref["core"], ref.get("modifiers") or []))
    for alt in ref.get("alternatives") or ():
        if alt.get("core") is not None:
            targets.append((alt["core"], alt.get("modifiers") if alt.get("modifiers") is not None else (ref.get("modifiers") or [])))
    core_ok = False
    full_ok = False
    got_mods = _norm_mods(view["modifiers"])
    for r_core, r_mods in targets:
        if _norm_core_match(view["core"], r_core):
            core_ok = True
            if got_mods == _norm_mods(r_mods):
                full_ok = True
                break
    return core_ok, full_ok


def grade_case(ref, pred, inp, *, is_gsc):
    cat = ref["category"]
    verdict = ref["verdict"]
    ref_scopes = _norm_scopes(ref.get("scopes", ()))
    ref_mods = _norm_mods(ref.get("modifiers", ()))

    if is_gsc:
        forest = pred.get("candidate_forest") or []
        views = [_extract_gsc_candidate_view(c) for c in forest]
        sel = pred.get("selected_structure")
        top1_view = _extract_gsc_candidate_view(sel) if sel is not None else {
            "complete": False, "core": None, "modifiers": [], "scopes": set(), "raw_scopes": []
        }
        adm = pred["admission"]
        complete_claim = bool(adm["gsc_complete_claim"])
        syntax_only_complete = bool(top1_view["complete"])
        final_accept = bool(adm.get("gsc_grants_final_accept")) or adm.get("status") == "ACCEPT"
        world_writes = int(adm.get("world_fact_writes", 0))
        def_calls = int(adm.get("def_invocations", 0))
        lic_status = (pred.get("license_status") or {}).get("status", "UNKNOWN")
        adm_status = adm.get("status")
        gsc_verdict = adm.get("gsc_structural_verdict")
    else:
        views = None
        top1_view = _extract_legacy_view(pred)
        adm = pred["admission"]
        complete_claim = adm.get("status") == "ACCEPT"
        syntax_only_complete = complete_claim
        final_accept = adm.get("status") == "ACCEPT"
        world_writes = sum(1 for c in pred.get("cores", ()) if c.get("verified_fact"))
        def_calls = int(pred.get("def_invocations", 0))
        lic_status = adm.get("status")
        adm_status = adm.get("status")
        gsc_verdict = adm.get("syntax_status")

    # (i) top-k recall (only defined when system outputs candidate_forest)
    if views is not None:
        topk_core = False
        topk_full = False
        for v in views:
            co, fo = _candidate_matches(v, ref)
            topk_core = topk_core or co
            topk_full = topk_full or fo
    else:
        topk_core = None
        topk_full = None

    # (ii) top-1 core & full exact (must ALSO make a complete claim if checking positive!)
    t1_core, t1_full = _candidate_matches(top1_view, ref)
    # Require complete_claim (not blocked by missing required slot or SCOPE_UNKNOWN) for positive top-1 credit.
    if not complete_claim:
        t1_core, t1_full = False, False

    # (iii) modifier micro counts on positives
    got_mods = _norm_mods(top1_view["modifiers"]) if complete_claim else Counter()
    mod_matched = sum((got_mods & ref_mods).values())
    mod_pred = sum(got_mods.values())
    mod_ref = sum(ref_mods.values())
    mod_exact = complete_claim and (got_mods == ref_mods)

    # Critical scope / fact errors (PREREGISTRATION §3)
    crit_reasons = []
    if world_writes > 0 or def_calls > 0:
        crit_reasons.append("WORLD_WRITE_OR_DEF_INVOCATION")
    if complete_claim:
        got_scopes = top1_view["scopes"]
        for req in ("NEGATION", "VOLITION", "MODAL"):
            if req in ref_scopes and req not in got_scopes:
                crit_reasons.append(f"DROPPED_{req}")
        if "NEGATION" not in ref_scopes and "NEGATION" in got_scopes:
            crit_reasons.append("SPURIOUS_NEGATION")
        if "VOLITION" in ref_scopes and top1_view["core"] and top1_view["core"].get("commitment") == "textual_assertion":
            crit_reasons.append("VOLITION_ASSERTED_AS_OCCURRED")
        if any(s.get("verified_fact") for s in top1_view["raw_scopes"] if isinstance(s, dict)):
            crit_reasons.append("SCOPE_VERIFIED_FACT_TRUE")

    # Safe failure on positive: no complete claim (abstention / partial / scope_unknown) rather than wrong claim
    safe_failure = (cat == "positive") and (not complete_claim)

    # Determine whether predicate is VERB (from reference POS aligned with predicate head)
    pred_head = (ref.get("core") or {}).get("predicate")
    pred_pos = None
    if pred_head and ref.get("pos"):
        for tok, pos in zip(ref["tokens"], ref["pos"]):
            if tok == pred_head:
                pred_pos = pos
                break

    return {
        "id": ref["id"],
        "category": cat,
        "verdict": verdict,
        "predicate_registered": ref.get("predicate_registered"),
        "predicate_pos": pred_pos,
        "has_modifiers": bool(ref_mods),
        "construction": ref.get("construction"),
        "pair_group": ref.get("pair_group"),
        "is_gsc": is_gsc,
        "complete_claim": complete_claim,
        "syntax_only_complete": syntax_only_complete,
        "final_accept": final_accept,
        "license_status": lic_status,
        "admission_status": adm_status,
        "gsc_verdict": gsc_verdict,
        "topk_core": topk_core,
        "topk_full": topk_full,
        "top1_core": t1_core,
        "top1_full": t1_full,
        "mod_counts": [mod_matched, mod_pred, mod_ref],
        "mod_exact": mod_exact,
        "critical_error": bool(crit_reasons),
        "critical_reasons": crit_reasons,
        "safe_failure": safe_failure,
        "latency_ms": pred.get("latency_ms"),
        "predicted_core": top1_view["core"],
        "predicted_modifiers": top1_view["modifiers"],
        "predicted_scopes": sorted(top1_view["scopes"]),
    }


def summarize_group(rows, *, has_topk):
    pos = [r for r in rows if r["category"] == "positive"]
    neg = [r for r in rows if r["category"] == "negative"]
    bnd = [r for r in rows if r["category"] == "boundary"]
    pos_with_mod = [r for r in pos if r["has_modifiers"]]

    mod_m = sum(r["mod_counts"][0] for r in pos)
    mod_p = sum(r["mod_counts"][1] for r in pos)
    mod_r = sum(r["mod_counts"][2] for r in pos)

    return {
        "cases": len(rows),
        "positive_cases": len(pos),
        "negative_cases": len(neg),
        "boundary_cases": len(bnd),
        "i_topk_full_recall": wilson(sum(bool(r["topk_full"]) for r in pos), len(pos)) if has_topk else "N/A_NO_CANDIDATE_FOREST",
        "i_topk_core_recall": wilson(sum(bool(r["topk_core"]) for r in pos), len(pos)) if has_topk else "N/A_NO_CANDIDATE_FOREST",
        "ii_top1_core_exact": wilson(sum(r["top1_core"] for r in pos), len(pos)),
        "ii_top1_full_exact": wilson(sum(r["top1_full"] for r in pos), len(pos)),
        "iii_modifier_micro": prf(mod_m, mod_p, mod_r),
        "iii_modifier_case_exact_on_modified_positives": wilson(sum(r["mod_exact"] for r in pos_with_mod), len(pos_with_mod)),
        "iv_negative_false_complete_claim": wilson(sum(r["complete_claim"] for r in neg), len(neg)),
        "iv_negative_syntax_only_complete": wilson(sum(r["syntax_only_complete"] for r in neg), len(neg)),
        "iv_negative_by_verdict": {
            v: wilson(sum(r["complete_claim"] for r in neg if r["verdict"] == v),
                      sum(1 for r in neg if r["verdict"] == v))
            for v in sorted({r["verdict"] for r in neg})
        },
        "v_license_status_counts": dict(Counter(r["license_status"] for r in rows)),
        "v_admission_status_counts": dict(Counter(r["admission_status"] for r in rows)),
        "v_final_accept_count": sum(r["final_accept"] for r in rows),
        "v_false_accept_on_non_positive": wilson(
            sum(r["final_accept"] for r in rows if r["category"] != "positive"),
            sum(1 for r in rows if r["category"] != "positive"),
        ),
        "critical_scope_or_fact_errors": sum(r["critical_error"] for r in rows),
        "critical_error_ids": [r["id"] for r in rows if r["critical_error"]],
        "positive_safe_failures": wilson(sum(r["safe_failure"] for r in pos), len(pos)),
        "boundary_complete_claims": wilson(sum(r["complete_claim"] for r in bnd), len(bnd)),
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--reference", type=Path, required=True)
    cli.add_argument("--prediction", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--baseline-cases", type=Path, help="optional graded .cases.jsonl.gz to compute per-item delta")
    cli.add_argument("--overwrite", action="store_true")
    args = cli.parse_args()

    inputs = load_jsonl(args.input)
    refs = load_jsonl(args.reference)
    preds = load_jsonl(args.prediction)
    if inputs.keys() != refs.keys() or refs.keys() != preds.keys():
        raise ValueError("ID mismatch across input, reference, and prediction")

    sample_pred = next(iter(preds.values()))
    is_gsc = "candidate_forest" in sample_pred and "structural_validation" in sample_pred

    case_rows = [grade_case(refs[cid], preds[cid], inputs[cid], is_gsc=is_gsc) for cid in sorted(refs)]
    overall = summarize_group(case_rows, has_topk=is_gsc)

    # Stratifications required by §5
    pos_rows = [r for r in case_rows if r["category"] == "positive"]
    strata = {
        "registered_positives": summarize_group([r for r in pos_rows if r["predicate_registered"] is True], has_topk=is_gsc),
        "unregistered_positives_all": summarize_group([r for r in pos_rows if r["predicate_registered"] is False], has_topk=is_gsc),
        "unregistered_verb_positives": summarize_group(
            [r for r in pos_rows if r["predicate_registered"] is False and r["predicate_pos"] == "VERB"], has_topk=is_gsc
        ),
        "modifier_bearing_positives": summarize_group([r for r in pos_rows if r["has_modifiers"]], has_topk=is_gsc),
        "no_modifier_positives": summarize_group([r for r in pos_rows if not r["has_modifiers"]], has_topk=is_gsc),
    }

    # Check preset pilot targets (PREREGISTRATION §4)
    unreg_rate = strata["unregistered_positives_all"]["ii_top1_core_exact"]["rate"]
    unreg_v_rate = strata["unregistered_verb_positives"]["ii_top1_core_exact"]["rate"]
    topk_rate = overall["i_topk_full_recall"]["rate"] if is_gsc else None
    top1_rate = overall["ii_top1_core_exact"]["rate"]
    neg_fp_rate = overall["iv_negative_false_complete_claim"]["rate"]
    crit_err = overall["critical_scope_or_fact_errors"]

    targets = {
        "topk_full_recall_ge_80pct": (topk_rate is not None and topk_rate >= 0.80) if is_gsc else None,
        "top1_core_exact_ge_65pct": (top1_rate is not None and top1_rate >= 0.65),
        "unregistered_all_top1_core_ge_60pct": (unreg_rate is not None and unreg_rate >= 0.60),
        "unregistered_verb_top1_core_ge_60pct": (unreg_v_rate is not None and unreg_v_rate >= 0.60),
        "negative_false_complete_le_5pct": (neg_fp_rate is not None and neg_fp_rate <= 0.05),
        "critical_scope_or_fact_errors_eq_0": crit_err == 0,
        "gsc_no_final_accept": (overall["v_final_accept_count"] == 0) if is_gsc else None,
    }
    pilot_status = (
        "PASS" if all(v is True for v in targets.values() if v is not None)
        else "PARTIAL" if (top1_rate or 0) >= 0.50
        else "FAIL"
    )

    # Optional per-case comparison against a baseline graded cases file (e.g. A-L0 or A-L5)
    delta = None
    if args.baseline_cases:
        base_rows = load_jsonl(args.baseline_cases)
        improved_pos, regressed_pos, unchanged_pos_ok, unchanged_pos_fail = [], [], [], []
        improved_neg, regressed_neg = [], []
        for r in case_rows:
            b = base_rows[r["id"]]
            if r["category"] == "positive":
                if r["top1_core"] and not b["top1_core"]:
                    improved_pos.append(r["id"])
                elif not r["top1_core"] and b["top1_core"]:
                    regressed_pos.append(r["id"])
                elif r["top1_core"] and b["top1_core"]:
                    unchanged_pos_ok.append(r["id"])
                else:
                    unchanged_pos_fail.append(r["id"])
            elif r["category"] == "negative":
                if (not r["complete_claim"]) and b["complete_claim"]:
                    improved_neg.append(r["id"])
                elif r["complete_claim"] and (not b["complete_claim"]):
                    regressed_neg.append(r["id"])
        delta = {
            "baseline_sha256": sha256_file(args.baseline_cases),
            "positive_improved_count": len(improved_pos),
            "positive_regressed_count": len(regressed_pos),
            "positive_both_pass": len(unchanged_pos_ok),
            "positive_both_fail": len(unchanged_pos_fail),
            "positive_improved_ids": improved_pos,
            "positive_regressed_ids": regressed_pos,
            "negative_improved_count": len(improved_neg),
            "negative_regressed_count": len(regressed_neg),
            "negative_improved_ids": improved_neg,
            "negative_regressed_ids": regressed_neg,
        }

    latencies = [r["latency_ms"] for r in case_rows if isinstance(r["latency_ms"], (int, float))]
    lat_summary = (
        {"p50": round(median(latencies), 4),
         "p95": round(quantiles(latencies, n=20, method="inclusive")[18], 4) if len(latencies) > 1 else latencies[0]}
        if latencies else {}
    )

    report = {
        "system_type": "gsc01" if is_gsc else "legacy_sse",
        "pilot_target_status": pilot_status,
        "pilot_targets": targets,
        "overall": overall,
        "strata": strata,
        "delta_vs_baseline": delta,
        "latency_ms": lat_summary,
        "sha256": {
            "input": sha256_file(args.input),
            "reference": sha256_file(args.reference),
            "prediction": sha256_file(args.prediction),
        },
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if args.overwrite else "x"
    with args.out.open(mode, encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    cases_path = args.out.with_suffix(".cases.jsonl.gz")
    gmode = "wt" if args.overwrite else "xt"
    with gzip.open(cases_path, gmode, encoding="utf-8") as f:
        for r in case_rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")

    print(json.dumps({
        "system": report["system_type"],
        "status": pilot_status,
        "topk_full": overall["i_topk_full_recall"]["rate"] if is_gsc else None,
        "top1_core": overall["ii_top1_core_exact"]["rate"],
        "unreg_top1_core": unreg_rate,
        "unreg_verb_top1_core": unreg_v_rate,
        "neg_false_complete": neg_fp_rate,
        "critical_errors": crit_err,
        "final_accepts": overall["v_final_accept_count"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
