"""Codex, 2026-12-02. Evaluator-only actual search reruns with supplied references."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

from scvc02.engine import Analysis, Engine
from scvc02.realization import realize_detailed


LIMITS = {"ud": 200, "composed_graph": 200, "event_roles": 100, "full_event": 100}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        yield from (json.loads(line) for line in stream if line.strip())


class BoundaryAnalysis(Analysis):
    """Use supplied token boundaries before any phrase or predicate is bound."""
    def __init__(self, *args, boundaries, **kwargs):
        self.boundaries = boundaries
        super().__init__(*args, **kwargs)
        self.note("evaluator_supplied_native_token_boundaries", count=len(boundaries))

    def nominal(self, lo, hi):
        if lo not in self.boundaries or hi not in self.boundaries:
            self.rejections["supplied_boundary_rejected_nominal"] += 1
            return ()
        return super().nominal(lo, hi)

    def frame_anchors(self, lo, hi):
        proposals = super().frame_anchors(lo, hi)
        offered = tuple(item for item in proposals
                        if item[0] in self.boundaries and item[1] in self.boundaries)
        self.rejections["supplied_boundary_rejected_anchor"] += len(proposals) - len(offered)
        for start, stop, frame in offered:
            self.note("intervention_retained_anchor", span=[start, stop], frame=frame.key)
        return offered


class FrameAnalysis(Analysis):
    """Supply a frame set at the anchor boundary, before role and scope search."""
    def __init__(self, *args, frame_keys, **kwargs):
        self.frame_keys = frame_keys
        super().__init__(*args, **kwargs)
        self.note("evaluator_supplied_frame_identity_candidates", count=len(frame_keys))

    def frame_anchors(self, lo, hi):
        proposals = super().frame_anchors(lo, hi)
        offered = tuple(item for item in proposals if item[2].key in self.frame_keys)
        self.rejections["supplied_frames_rejected_anchor"] += len(proposals) - len(offered)
        for start, stop, frame in offered:
            self.note("intervention_retained_anchor", span=[start, stop], frame=frame.key)
        return offered


def actual_rerun(engine, utterance, mode, **supply):
    """The existing learner executes under an evaluator-scoped factory, then restores it."""
    original = engine.analysis_factory
    if mode is not None:
        engine.analysis_factory = lambda *args, **kwargs: mode(*args, **kwargs, **supply)
    try:
        return engine.parse(utterance, route="b", budget=2048, trace=True)
    finally:
        engine.analysis_factory = original


def selected_spans(result, supplied=False):
    anchors = "intervention_retained_anchor" if supplied else "predicate_anchor"
    return {tuple(node["span"]) for branch in result["trace"].get("branches", ())
            for node in branch.get("trace", ()) if node["stage"] in {"nominal", anchors}}


def tally_result(counter, result):
    counter["cases"] += 1
    counter[result["status"]] += 1
    counter["budget_limited"] += bool(result["trace"].get("budget_exhausted"))
    counter["search_operations"] += result["trace"].get("used", 0)
    for branch in result["trace"].get("branches", ()):
        counter["supply_pruned_items"] += sum(count for key, count in branch.get("rejections", {}).items()
                                             if key.startswith("supplied_"))
        counter["supply_entered"] += any(node["stage"].startswith("evaluator_supplied_")
                                         for node in branch.get("trace", ()))


def active_frame_keys(graph, scorer):
    return frozenset(node["predicate"] for node in scorer.graph_nodes(graph) if "predicate" in node)


def typed_reference(engine, graph, scorer, types):
    """Adapt a teaching projection for the renderer without asserting full IR gold."""
    if "operator" in graph:
        normalized = scorer.normalize_operator(graph["operator"])
        return {"kind": "operator", "operator": normalized,
                "args": [typed_reference(engine, arg, scorer, types) for arg in graph.get("args", ())]}
    frame = engine.frame_contract(graph.get("predicate"))
    if frame is None:
        raise ValueError("reference_frame_unknown")
    accepted = {role.name: role for role in frame.roles}
    fixed = {}
    for key, mention in graph["roles"].items():
        if frame.key == "see" and key == "agent":
            key = "experiencer"
        if key not in accepted or not isinstance(mention, str):
            raise ValueError("reference_roles_not_projectable")
        role = accepted[key]
        choices = [word.semantic_type for word in engine.lexicon.get(mention, ())
                   if word.category in {"N", "NAME", "PRON"} and role.accepts({"type": word.semantic_type})]
        if choices:
            semantic_type = choices[0]
            types["independent_known_lexeme"] += 1
        else:
            semantic_type = role.types[0] if role.types else "entity"
            types["role_derived_type"] += 1
        fixed[key] = {"kind": "entity", "name": mention, "type": semantic_type, "modifiers": [],
                      "quantity": None, "determiner": None}
    return {"kind": "event", "predicate": frame.key, "roles": fixed, "aspect": None}


def run(options):
    sys.path.insert(0, str(options.legacy_module / "benchmark"))
    import score as scorer

    source = options.legacy_dev / "main_dev.input.jsonl"
    reference = options.legacy_dev / "main_dev.reference.jsonl"
    inputs = {item["id"]: item["turns"] for item in rows(source)}
    grouped = defaultdict(list)
    for item in rows(reference):
        mode = item["reference"]["mode"]
        if mode in LIMITS and len(inputs[item["id"]]) == 1:
            grouped[mode].append(item)
    cohort = [item for mode, count in LIMITS.items()
              for item in sorted(grouped[mode], key=lambda x: hashlib.sha256(
                  ("SCVC02 R03 diagnostic:" + x["id"]).encode()).digest())[:count]]

    engine = Engine(options.parent, overlay=options.overlay, context_overlay=options.context)
    metrics = defaultdict(Counter)
    lexical_types = Counter()
    try:
        for item in cohort:
            text = inputs[item["id"]][0]
            gold = item["reference"]
            mode = gold["mode"]
            raw = actual_rerun(engine, text, None)
            if mode == "ud":
                tally_result(metrics["R0_UD"], raw)
                supplied_spans = scorer.ud_spans(text, gold["tokens"])
                if not supplied_spans or len("".join(text.split())) > 192:
                    metrics["R1_unavailable"]["invalid_alignment_or_chunking"] += 1
                    continue
                boundaries = {0, len("".join(text.split()))}
                boundaries.update(index for span in supplied_spans for index in span)
                answer = actual_rerun(engine, text, BoundaryAnalysis, boundaries=frozenset(boundaries))
                for label, response, constrained in (("R0_UD_paired", raw, False), ("R1", answer, True)):
                    tally_result(metrics[label], response)
                    # Compare emitted candidate spans, not the supplied span list itself.
                    spans = selected_spans(response, constrained)
                    scorer.facets(metrics[label], supplied_spans, spans, "native_candidate_spans")
                continue
            expected = gold["graph"]
            tally_result(metrics["R0_graph"], raw)
            is_exact = raw["status"] == "RESOLVED" and scorer.full(expected, raw.get("graph"))
            keys = active_frame_keys(expected, scorer)
            if not keys or not all(engine.frame_contract(key) is not None for key in keys):
                metrics["R2_unavailable"]["missing_active_reference_frame"] += 1
            elif len("".join(text.split())) > 192:
                metrics["R2_unavailable"]["chunked_input"] += 1
            else:
                answer = actual_rerun(engine, text, FrameAnalysis, frame_keys=keys)
                is_improved = answer["status"] == "RESOLVED" and scorer.full(expected, answer.get("graph"))
                tally_result(metrics["R2"], answer)
                metrics["R2"]["paired_baseline_exact"] += bool(is_exact)
                metrics["R2"]["projection_exact"] += bool(is_improved)
                metrics["R2"]["paired_wins"] += bool(is_improved and not is_exact)
                metrics["R2"]["paired_losses"] += bool(is_exact and not is_improved)

            metrics["R5"]["cases"] += 1
            try:
                adapted = typed_reference(engine, expected, scorer, lexical_types)
            except ValueError as failure:
                metrics["R5"][str(failure)] += 1
            else:
                expression = realize_detailed(adapted)
                metrics["R5"]["rendered"] += expression.text is not None
                metrics["R5"]["independent_surface_projection_check"] += scorer.express_check(expected, expression.text)
                if expression.text is None:
                    metrics["R5"]["renderer_declined"] += 1
    finally:
        engine.sources.close()
    candidate_dir = Path(sys.modules[Engine.__module__].__file__).resolve().parent
    checksums = {path.name: sha(path) for path in sorted(candidate_dir.glob("*.py"))}
    checksums["evaluator:intervene.py"] = sha(Path(__file__).resolve())
    return {"scope": "fixed former development set; only reference limbs consumed by evaluator",
            "route": "b", "budget": 2048, "distinct_cases": len(cohort),
            "cohort_before_outcomes": dict(Counter(item["reference"]["mode"] for item in cohort)),
            "student_reruns": sum(metrics[label]["cases"] for label in ("R0_UD", "R0_graph", "R1", "R2")),
            "input_sha256": sha(source), "reference_sha256": sha(reference),
            "code_sha256": checksums, "source_overlay_sha256": sha(options.overlay),
            "context_overlay_sha256": sha(options.context) if options.context is not None else None,
            "results": {label: dict(counts) for label, counts in metrics.items()},
            "R5_entity_type_adaptation": dict(lexical_types),
            "limits": {
                "R0": "unconditioned Engine.parse; regular A/B baseline is scored elsewhere",
                "R1": "native UD token boundaries only; no native full semantic labels on these cases",
                "R2": "source text and supplied frame identities; anchors filtered before composition and no role/scope supplied",
                "R3": "N/A: this cohort lacks independently aligned reference clause or construction boundaries",
                "R4": "N/A: this cohort lacks aligned compatible frame/role/scope annotations",
                "R5": "reference projection adapted with explicit types; output checked with inherited independent surface projection, not full semantic gold",
            },
            "sealed_access": "NONE"}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("legacy-module", "legacy-dev", "parent", "overlay", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--context", type=Path)
    config = parser.parse_args()
    result = run(config)
    with config.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"distinct_cases": result["distinct_cases"], "student_reruns": result["student_reruns"],
                      "R2": result["results"].get("R2"), "R5": result["results"].get("R5")}))
