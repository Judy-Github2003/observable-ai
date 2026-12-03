"""Read-only adapter bridging frozen SSE-02 lexical/POS outputs into GSC-01.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: GSC-01 must consume frozen SSE-02 token spans, sense/Class references,
and independent POS evidence without altering frozen SSE-02 code, weights, or
lexical/valency indexes, and without leaking old grammar's pos_selected back
into student arms A/B.
"""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import sys

HERE = Path(__file__).resolve().parents[1]
RESEARCH = HERE.parent
SSE02_DIR = RESEARCH / "sse-02-lexical"
SSE01_DIR = RESEARCH / "standard-chinese-01r"
STCN_DIR = RESEARCH / "standard-chinese-01"

for _p in (SSE02_DIR, SSE01_DIR, STCN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sse02.pos import guarded_context  # noqa: E402
from sse02.runtime import _annotation, _request, open_environment  # noqa: E402
from sse.assets import digest  # noqa: E402

ADAPTER_VERSION = "gsc01.adapter.v1"
ALLOWED_ARMS = frozenset({"A", "B", "C", "D", "D2"})
STUDENT_ARMS = frozenset({"A", "B"})


def stable_digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


def make_request_id(row, arm):
    return "gsc01:req:" + stable_digest([row.get("id"), row.get("text"), row.get("tokens"), arm])[:24]


@contextmanager
def open_gsc_environment(build=None, *, portable=False, lex_index=None, pos_model=None,
                         valency=None, seg_weights=None):
    """Open frozen SSE-02 environment read-only for GSC-01 and post-hoc compat checks."""
    build_path = Path(build) if build is not None else None
    lex_path = Path(lex_index) if lex_index is not None else None
    pos_path = Path(pos_model) if pos_model is not None else None
    val_path = Path(valency) if valency is not None else None
    seg_path = Path(seg_weights) if seg_weights is not None else None
    with open_environment(
        build_path,
        portable=portable,
        lex_index=lex_path,
        pos_model=pos_path,
        valency=val_path,
        seg_weights=seg_path,
    ) as sse_env:
        yield SimpleNamespace(
            sse=sse_env,
            base=sse_env.base,
            lex=sse_env.lex,
            index=sse_env.index,
            model=sse_env.model,
            providers=sse_env.providers,
            seg=sse_env.seg,
            meta=dict(sse_env.meta, gsc_adapter_version=ADAPTER_VERSION),
        )


def stem_evidence(surface, env=None):
    """Read-only lexical stem lookup used strictly for morphological polarity evidence.

    Never mutates the lexicon or valency index. Returns sorted POS tags and sense IDs
    attested for `surface` in the frozen SSE-02 lexicon / lexical sidecar.
    """
    if env is None or not surface:
        return {"attested": False, "pos": [], "sense_ids": [], "semantic_types": []}
    rows = []
    if getattr(env, "index", None) is not None:
        rows.extend(env.index.candidates_for(surface))
    if getattr(env, "lex", None) is not None:
        rows.extend(env.lex.lookup(surface))
    pos = sorted({r.get("pos") for r in rows if isinstance(r, dict) and r.get("pos") and r.get("pos") != "X"})
    sense_ids = list(dict.fromkeys(
        r.get("sense_id") for r in rows if isinstance(r, dict) and r.get("sense_id")
    ))[:8]
    sem_types = sorted({
        r.get("semantic_type") or r.get("type")
        for r in rows
        if isinstance(r, dict) and (r.get("semantic_type") or r.get("type"))
    })
    return {"attested": bool(pos), "pos": pos, "sense_ids": sense_ids, "semantic_types": sem_types}


def adapt_tokens(raw_text, sse_tokens, *, forced_pos=None):
    """Adapt frozen SSE-02 token dicts into GSC-01 token views without losing provenance.

    Preserves exact codepoint spans, lexeme_id, sense_candidates (Class/sense refs),
    pos_candidates, and independent contextual POS scores. On student arms (`forced_pos`
    is None), any pre-existing `pos_selected` from an upstream legacy parse is stripped
    so GSC-01 never inherits old grammar decisions.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("empty raw_text")
    if forced_pos is not None and len(forced_pos) != len(sse_tokens):
        raise ValueError("forced_pos length differs from token count")
    adapted = []
    for idx, tok in enumerate(sse_tokens):
        span = list(tok["span"])
        if not (0 <= span[0] < span[1] <= len(raw_text)):
            raise ValueError(f"token span {span} out of bounds for raw_text length {len(raw_text)}")
        surface = tok["surface"]
        if raw_text[span[0]:span[1]] != surface:
            raise ValueError(f"token surface {surface!r} does not align to raw_text[{span[0]}:{span[1]}]")
        senses = [dict(s) for s in tok.get("sense_candidates", ()) if isinstance(s, dict)]
        sense_refs = list(dict.fromkeys(s.get("sense_id") for s in senses if s.get("sense_id")))
        sem_types = sorted({
            s.get("semantic_type") or s.get("type")
            for s in senses
            if s.get("semantic_type") or s.get("type")
        })
        subclasses = sorted({s.get("grammatical_subclass") for s in senses if s.get("grammatical_subclass")})
        pos_cands = list(dict.fromkeys(
            p for p in tok.get("pos_candidates", ()) if isinstance(p, str)
        ))
        forced = forced_pos[idx] if forced_pos is not None else None
        adapted.append({
            "id": tok.get("id", f"t{idx}"),
            "index": idx,
            "surface": surface,
            "span": span,
            "lexeme_id": tok.get("lexeme_id") or ("sse:lexeme:" + digest(surface)[:24]),
            "sense_candidates": senses,
            "sense_refs": sense_refs,
            "semantic_types": sem_types,
            "subclasses": subclasses,
            "pos_candidates": pos_cands,
            "preferred_pos": tok.get("preferred_pos"),
            "pos_lexical_top1": tok.get("pos_lexical_top1") or tok.get("preferred_pos"),
            "pos_lexical_confidence": tok.get("pos_lexical_confidence", 0.5),
            "pos_contextual": forced if forced is not None else (
                tok.get("pos_contextual") or tok.get("preferred_pos") or "X"
            ),
            "pos_context_confidence": 1.0 if forced is not None else tok.get("pos_context_confidence", 0.5),
            "pos_confidence": 1.0 if forced is not None else tok.get("pos_confidence", 0.5),
            "pos_context_scores": {} if forced is not None else dict(tok.get("pos_context_scores") or {}),
            "pos_frequency_train": tok.get("pos_frequency_train", 0),
            "pos_route": "diagnostic_forced_pos" if forced is not None else tok.get("pos_route", "direct_adapted"),
            "pos_guard": tok.get("pos_guard"),
            "pos_unresolved": False if forced is not None else bool(tok.get("pos_unresolved", False)),
            "new_evidence_hits": tok.get("new_evidence_hits", 0),
            "pos_forced": forced,
            # Selected POS is filled after GSC-01 structural selection (never copied from legacy grammar).
            "pos_selected": forced,
        })
    return adapted


def adapt_request(row, env, *, arm="A", morphology=True, observe_pos=False):
    """Run frozen SSE-02 lexical + independent POS stages ONLY (no legacy grammar)."""
    if arm not in ALLOWED_ARMS:
        raise ValueError(f"unsupported GSC-01 arm: {arm}")
    sse_arm = "C" if arm == "C" else ("B" if arm == "B" else "A")
    # Reuse SSE-01/02 input contract validation; D/D2 strip syntax_object before _request if needed
    # because _request expects syntax_object only for arm D/D2.
    req_row = dict(row)
    if arm in {"D", "D2"}:
        req = _request({k: v for k, v in req_row.items() if k in {"id", "text", "tokens"}}, "A")
    else:
        req = _request(req_row, sse_arm)

    settings = {"lex": True, "trained": True, "valency": False}
    raw_tokens, seg_trace = _annotation(req, env.sse, sse_arm, settings, morphology=morphology)
    # Run frozen SSE-02 independent POS model + guarded dictionary/trained routing.
    pos_analyzed = env.model.analyze(raw_tokens, mode="trained", observe=observe_pos)
    pos_routed = guarded_context(pos_analyzed)
    forced = row.get("pos") if arm == "C" else None
    tokens = adapt_tokens(req["text"], pos_routed, forced_pos=forced)
    stage_meta = {
        "arm": arm,
        "segmentation": seg_trace,
        "lexical_new_rows": sum(t.get("new_evidence_hits", 0) for t in raw_tokens),
        "lexical_new_forms": sum(t.get("new_evidence_hits", 0) > 0 for t in raw_tokens),
        "sidecar_active": env.index is not None,
    }
    return req["text"], tokens, stage_meta
