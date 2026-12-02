"""Codex, 2026-12-02. Diagnostic observation of the frozen SL01 conversation path."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
import json
from time import perf_counter

from fda.core import Recorder, RunContext, digest


def install_candidates(session, card, mode, counters):
    """Replace the parser-to-memory value on one isolated turn only.

    The request still runs the original parser. The session continues through
    the frozen threshold, surface/authority, binding, revision and query code.
    A diagnostic card certifies only its hand-checked surface projection.
    """
    if mode not in {"off", "counters", "full"}:
        raise ValueError("unknown dialogue capture mode")
    original = session._candidates
    active = card.get("graph") if card else None
    if active and card.get("align_existing_descriptor"):
        active = deepcopy(active)
        slots = active["args"][0]["roles"]
        name = slots["theme"]["name"]
        descriptors = [{m.node for m in world.mentions if m.name == name} for world in session.worlds]
        if len(descriptors[0]) == 1 and all(d == descriptors[0] for d in descriptors[1:]):
            slots["theme"] = json.loads(next(iter(descriptors[0])))
            counters["descriptor_alignment"] = "unique_shared_descriptor"
        else:
            counters["descriptor_alignment"] = "unresolved"
    if active is None and mode == "off":
        return lambda: None

    def candidates(result):
        if active is None:
            admitted, omitted = original(result)
            saved = result.get("interpretations", ())
        else:
            leaf = active["args"][0] if "operator" in active else active
            frame = session.engine.frame_contract(leaf["predicate"])
            if frame is None or not frame.evidence:
                raise ValueError("diagnostic projection requires a frozen frame and evidence")
            evidence = [*frame.evidence, "FDA:diagnostic-projection:v1"]
            if active.get("operator") == "correction":
                evidence.append("T:explicit-correction")
            candidate = {"candidate_id": "fda:" + digest(active)[:20], "graph": active,
                         "graded_score": 0.0, "issues": [], "evidence": evidence}
            admitted, omitted = original({"interpretations": [candidate]})
            saved = result.get("interpretations", ())
        counters["parser_retained"] = len(saved)
        counters["parser_question_graphs"] = sum(r["graph"].get("operator") == "question" for r in saved)
        counters["memory_admitted"] = len(admitted)
        counters["memory_omitted"] = omitted
        if mode == "full":
            counters["admitted"] = [{"id": row.get("candidate_id"), "graph": row["graph"],
                                     "evidence": row["evidence"], "issues": row.get("issues", [])}
                                    for row in admitted]
        return admitted, omitted

    session._candidates = candidates
    return lambda: delattr(session, "_candidates")


def capture_turn(session, text, *, card=None, mode="full", trace=True, context=None, arm=None, case_id=None):
    """Capture the real result plus evidence from the unmodified session branches."""
    counts = {}
    before = digest([asdict(world) for world in session.worlds]) if mode != "off" else None
    undo = install_candidates(session, card, mode, counts)
    started = perf_counter()
    try:
        result = session.turn(text, trace=trace)
    finally:
        undo()
    elapsed = (perf_counter() - started) * 1000
    trace = result["trace"]
    memory = trace["memory"]
    question = memory["question"]
    attempts = memory["assertion_attempts"]
    after = digest([asdict(world) for world in session.worlds]) if mode != "off" else None
    note = {
        "status": result["status"], "answer": result["answer"], "state": result["state"],
        "interpretations_sha256": digest(result.get("interpretations", [])),
        "budget_used": trace.get("budget_used"), "decision": result.get("decision"),
        "question": question, "assertion_attempts": attempts,
        "memory_limits": {name: memory.get(name) for name in ("candidate_omissions", "world_omissions")},
        "local_choices_sha256": digest(getattr(session, "_location_choices", {})),
    }
    record = Recorder(arm, case_id, mode=mode, context=context, cap=256) if context is not None else None
    if record is not None and record.enabled:
        record.emit("premise_parse", "RETAIN", "parser_interpretations", count=max(1, counts["parser_retained"]))
        record.emit("query_parse", "RETAIN", "question_graph_retained" if counts["parser_question_graphs"] else
                    "no_question_graph_in_retained_set")
        if counts["memory_omitted"]:
            record.mark_limit("premise_parse")
        for attempt in attempts:
            parent = record.emit("premise_update", "ASSERT", "assertion_attempt", object_id=attempt["candidate"])
            for path in attempt["asserted_paths"]:
                applied = path["outcome"] in {"APPLIED", "RECORDED_DENIAL"}
                action = "ASSERT" if applied else "REJECT"
                record.emit("premise_update", action, path["outcome"], parent_ids=(parent,) if parent else ())
                for old in path.get("retracted_claims", ()):
                    record.emit("premise_update", "RETRACT", "superseded_claim", object_id=digest(old))
        record.emit("premise_update", "VERIFY", "unchanged_world" if after == before else "changed_world", object_id=after)
        for hypothesis in question["hypotheses"]:
            refs = tuple(digest(link) for link in hypothesis["support"])
            source = record.emit("retrieve", "RETRIEVE", hypothesis["reason"], ref_ids=refs)
            if hypothesis["values"]:
                record.emit("derive", "EXECUTE", "values_derived", parent_ids=(source,) if source else ())
        record.emit("realize", "REALIZE", question["status"])
        for stage in ("premise_parse", "query_parse", "premise_update", "retrieve", "derive", "realize"):
            record.finish_stage(stage)
    if card and card.get("graph") and card["kind"] not in {"query", "negative-wrong-role"} and mode != "off":
        from solver02.memory import _blocked_surface, _surface, correction_prefix

        surface = _surface(text)
        leaf = card["graph"]
        if leaf.get("operator") == "correction":
            end = len(surface.rstrip("。！？!"))
            offset = correction_prefix(surface, 0, end)
            surface = surface[offset:] if offset is not None else surface
            leaf = leaf["args"][0]
        frame = session.engine.frame_contract(leaf["predicate"])
        counts["diagnostic_surface_has_frame_form"] = any(form in surface for form in frame.forms)
        counts["diagnostic_surface_blocked"] = _blocked_surface(surface, frame)
    return {"outcome": note, "outcome_sha256": digest(note), "elapsed_ms": elapsed,
            "counts": counts, "world_before_sha256": before, "world_after_sha256": after,
            "worlds": [asdict(world) for world in session.worlds] if mode == "full" else None,
            "mode": mode, "diagnostic_projection": card.get("kind") if card else None,
            "fda_trace": record.receipt() if record is not None else None}


def start_session(engine, turns, *, replacements=None, mode="full", frozen=None, arm=None, case_id=None):
    session = engine.session("b", 2048)
    if session.history or session.revision or len(session.worlds) != 1:
        raise ValueError("dialogue diagnostics require a fresh and empty conversation")
    replacements = replacements or {}
    captured = []
    for index, text in enumerate(turns):
        context = RunContext(digest(text), frozen["runtime_commit"], frozen["assets"],
                             {"beam": 16, "budget": 2048, "isolation": "hypothetical"},
                             route="b", turn=index + 1,
                             session_sha256=digest([asdict(world) for world in session.worlds])) if frozen else None
        captured.append(capture_turn(session, text, card=replacements.get(index), mode=mode,
                                     context=context, arm=arm, case_id=case_id))
    for entry in captured:
        state = entry["outcome"]["state"]
        if state["verified_world_write"] or state["external_action"]:
            raise RuntimeError("a diagnostic conversation left its hypothetical world")
    return captured


def stage_signals(turns):
    """Preserve concurrent premise and query blockers in the declared memory domain."""
    prior, final = turns[:-1], turns[-1]
    question = final["outcome"]["question"]
    worlds = prior[-1]["worlds"] if prior else None
    claims = [claim for world in worlds or [] for claim in world["claims"] if claim["polarity"] == "positive"]
    events = Counter(note["outcome"] for step in prior for attempt in step["outcome"]["assertion_attempts"]
                     for note in attempt["asserted_paths"])
    return {
        "question_graphs_retained": final["counts"].get("parser_question_graphs"),
        "query_retrieval_attempted": bool(question["hypotheses"]),
        "positive_claims_observed": len(claims) if worlds is not None else None,
        "query_support_observed": any(record["support"] for record in question["hypotheses"]),
        "query_reasons": sorted({record["reason"] for record in question["hypotheses"]}),
        "answer_emitted": final["outcome"]["answer"] is not None,
        "premise_attempt_outcomes": dict(events),
        "parser_limit": bool(question["search_limited"]),
    }
