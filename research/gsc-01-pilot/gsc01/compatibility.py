"""Optional read-only post-hoc compatibility check against frozen SSE-02 valency.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: keep candidate construction strictly valency-free while reporting
transparent post-hoc comparison against frozen SSE-01 FRAMES, SSE-02 ValencyProvider,
and optionally frozen SSE-02 predict results. Never mutates frozen assets and
never elevates GSC-01 candidates to final ACCEPT.
"""
from dataclasses import asdict

COMPAT_VERSION = "gsc01.compat.v1"

# Map GSC-01 surface core kinds to SSE-01/02 valency family names.
KIND_TO_SSE_FAMILIES = {
    "TRANSITIVE": {"transitive", "placement", "transfer", "report"},
    "INTRANSITIVE": {"intransitive"},
    "COPULA": {"copula"},
    "EXISTENTIAL": {"existential"},
    "POSSESSIVE": {"possessive"},
    "PROPERTY": {"attribute"},
}


def check_compatibility(core, structural_validation, env=None, *, valency_mode="open",
                        legacy_result=None):
    """Read-only post-hoc compatibility comparison. Never called during candidate generation."""
    if core is None or not (structural_validation and structural_validation.get("valid")):
        return {
            "compat_version": COMPAT_VERSION,
            "checked": True,
            "status": "NOT_APPLICABLE",
            "predicate": core["predicate"]["head"] if core else None,
            "surface_family": core["kind"] if core else None,
            "overt_slots": [],
            "missing_slots": [],
            "legacy_frames_registered": False,
            "licensed_frames": [],
            "residual_collocation": False,
            "blocks_complete_claim": False,
            "legacy_sse02_comparison": _legacy_summary(legacy_result),
        }

    pred_surface = core["predicate"]["head"]
    kind = core["kind"]
    voice = core.get("voice", "ACTIVE")
    overt_slots = []
    if core.get("objects") or voice == "PASSIVE":
        overt_slots.append("object")

    # Property predicates are governed by adjectival predication, not verbal valency tables.
    if kind == "PROPERTY":
        return {
            "compat_version": COMPAT_VERSION,
            "checked": True,
            "status": "ADJECTIVAL_PROPERTY",
            "predicate": pred_surface,
            "surface_family": kind,
            "overt_slots": overt_slots,
            "missing_slots": [],
            "legacy_frames_registered": False,
            "licensed_frames": [],
            "residual_collocation": False,
            "blocks_complete_claim": False,
            "legacy_sse02_comparison": _legacy_summary(legacy_result),
        }

    if env is None or not hasattr(env, "providers"):
        return {
            "compat_version": COMPAT_VERSION,
            "checked": False,
            "status": "SKIPPED_NO_PROVIDER",
            "predicate": pred_surface,
            "surface_family": kind,
            "overt_slots": overt_slots,
            "missing_slots": [],
            "legacy_frames_registered": None,
            "licensed_frames": [],
            "residual_collocation": False,
            "blocks_complete_claim": False,
            "legacy_sse02_comparison": _legacy_summary(legacy_result),
        }

    from sse.grammar_rules import FRAMES as LEGACY_FRAMES, RESIDUAL_WORDS

    provider = env.providers[valency_mode]
    frames = provider.lookup(pred_surface)
    legacy_registered = pred_surface in LEGACY_FRAMES
    licensed_dicts = [
        {"family": f.family, "required": list(f.required), "optional": list(f.optional),
         "authority": f.authority, "source": f.source, "proves_missing_slot": f.proves_missing_slot}
        for f in frames
    ]

    # Check residual collocation diagnostic (e.g., 我打电话 -> 打 + 电话 in SSE-01 RESIDUAL_WORDS).
    obj_heads = {o["head"] for o in core.get("objects", ())}
    residual_hits = [w for w in RESIDUAL_WORDS.get(pred_surface, ()) if w in obj_heads]

    allowed_families = KIND_TO_SSE_FAMILIES.get(kind, set())
    actual_roles = set(overt_slots)

    matching = [
        f for f in frames
        if f.family in allowed_families
        and set(f.required) <= actual_roles
        and actual_roles <= set(f.required) | set(f.optional)
    ]

    if matching:
        status = "LICENSED_MATCH"
        missing_slots = []
        blocks = False
    elif not frames:
        status = "UNLICENSED_PREDICATE"
        missing_slots = []
        blocks = False
    else:
        # Check if an independently reviewed frame proves a required slot is missing (e.g. 小王购买了)!
        # IMPORTANT: only blocks when NO licensed frame matches the overt roles (e.g. a verb with BOTH
        # intransitive and transitive frames would already have matched above!).
        missing = sorted({
            role
            for f in frames
            if f.proves_missing_slot and actual_roles <= set(f.required) | set(f.optional)
            for role in set(f.required) - actual_roles
        })
        if missing:
            status = "MISSING_REQUIRED_SLOT"
            missing_slots = missing
            blocks = True
        else:
            status = "VALENCY_MISMATCH"
            missing_slots = []
            blocks = False

    return {
        "compat_version": COMPAT_VERSION,
        "checked": True,
        "valency_mode": valency_mode,
        "status": status,
        "predicate": pred_surface,
        "surface_family": kind,
        "overt_slots": overt_slots,
        "missing_slots": missing_slots,
        "legacy_frames_registered": legacy_registered,
        "licensed_frames": licensed_dicts,
        "residual_collocation": bool(residual_hits),
        "residual_objects": residual_hits,
        "blocks_complete_claim": blocks,
        "legacy_sse02_comparison": _legacy_summary(legacy_result),
    }


def _legacy_summary(legacy_result):
    if legacy_result is None:
        return None
    adm = legacy_result.get("admission") or {}
    c0 = (legacy_result.get("cores") or [None])[0]
    return {
        "profile": legacy_result.get("research_profile"),
        "status": adm.get("status"),
        "syntax_status": adm.get("syntax_status"),
        "reason_codes": adm.get("reason_codes", []),
        "missing_slots": adm.get("missing_slots", []),
        "has_core": c0 is not None,
        "core_kind": c0.get("kind") if c0 else None,
        "core_predicate": (c0.get("predicate") or {}).get("head") if c0 else None,
    }
