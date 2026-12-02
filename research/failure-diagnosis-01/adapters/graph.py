"""Codex, 2026-12-02. Offline graph projections for frozen OA trace formats."""
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path
import json
import sys


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def json_rows(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def keyed(rows):
    result = {}
    for row in rows:
        ident = row["id"]
        if ident in result:
            raise ValueError("duplicate case ID")
        result[ident] = row
    return result


def load_evaluators(research):
    benchmark = research / "semantic-conversion-01" / "benchmark"
    evaluation = research / "semantic-learning-01" / "evaluation"
    for folder in (benchmark, evaluation):
        sys.path.insert(0, str(folder.resolve(strict=True)))
    import score
    import score_frozen
    from freeze import fold

    if Path(score.__file__).resolve() != benchmark.resolve() / "score.py":
        raise ValueError("legacy comparator was shadowed")
    if Path(score_frozen.__file__).resolve() != evaluation.resolve() / "score_frozen.py":
        raise ValueError("SL01 comparator was shadowed")
    return score, score_frozen, fold


def recursive_projection(gold, predicted, score):
    if not isinstance(gold, dict) or not isinstance(predicted, dict):
        return False
    if "operator" in gold:
        want, got = gold["args"], predicted.get("args", ())
        return (score.normalize_operator(gold["operator"]) == score.normalize_operator(predicted.get("operator"))
                and len(want) == len(got)
                and all(recursive_projection(a, b, score) for a, b in zip(want, got)))
    if "predicate" in gold:
        return score.full(gold, predicted)
    return "name" in gold and gold["name"] == predicted.get("name")


def graph_outcome(view, refs, match):
    def good(graph):
        return isinstance(graph, dict) and any(match(ref, graph) for ref in refs)

    generated, retained = view.get("generated"), view.get("retained")
    top = view.get("top1", view.get("forced_graph"))
    graph = view.get("graph", view.get("accepted_graph"))
    accepted = view["accepted"]
    generated_match = None if generated is None else any(map(good, generated))
    retained_match = None if retained is None else any(map(good, retained))
    first_match, accepted_match = good(top), accepted and good(graph)
    if accepted_match:
        stage = "CORRECT_ACCEPTED"
    elif first_match:
        stage = "FIRST_CORRECT_NOT_ACCEPTED" if not accepted else "ACCEPTED_GRAPH_DIFFERS"
    elif retained_match:
        stage = "RANKING_MISS"
    elif generated_match and retained is not None:
        stage = "RETENTION_OR_VALIDATION_MISS"
    elif generated is None:
        stage = "ROOT_NOT_OBSERVED"
    elif not generated:
        stage = "EMPTY_OBSERVED_ROOT_POOL"
    else:
        stage = "WRONG_ONLY_OBSERVED_ROOT_POOL"
    flags = {
        "limited": bool(view.get("search_limited") or view.get("scope_budget_limited")),
        "root_capture_cap_signal": bool(view.get("generated_scan_capped")),
        "root_trace_missing": generated is None,
        "retained_trace_missing": retained is None,
        "root_trace_inconsistent": not generated_match and bool(retained_match),
        "top_trace_inconsistent": first_match and not retained_match,
    }
    return {"stage": stage, "primary_cause": "UNLOCALIZED" if not accepted_match else None,
            "supported_causes": [], "generated": generated_match, "retained": retained_match,
            "top1": first_match, "accepted_correct": accepted_match,
            "accepted_wrong": accepted and not accepted_match, "accepted": accepted, "flags": flags}


def flatten(graph):
    if not isinstance(graph, dict):
        return
    yield graph
    for child in (*graph.get("args", ()), *graph.get("roles", {}).values()):
        yield from flatten(child)


def depth(graph):
    if not isinstance(graph, dict):
        return 0
    kids = (*graph.get("args", ()), *graph.get("roles", {}).values())
    return 1 + max((depth(child) for child in kids), default=0)


def local_evidence(view, refs, facets, observed_spans, fold, normalize):
    # Gold spans are not fabricated from surface names. Role projections compare values only.
    generated = view.get("generated")
    predicates = {p for ref in refs for p in facets(ref, fold, normalize)["predicates"]}
    expected_frames = {p for _, p in predicates}
    generations = None if generated is None else [
        facets(graph, fold, normalize)["predicates"] for graph in generated]
    anchor_observation = observed_spans(view.get("trace"), predicate_only=True)
    facts = {"expected_predicate_at_reference_path_seen_in_root": None if generations is None else
             any(predicates & item for item in generations),
             "expected_predicate_any_path_seen_in_root": None if generations is None else
             any(expected_frames & {p for _, p in item} for item in generations),
             "any_anchor_span_recorded": bool(anchor_observation) if anchor_observation is not None else None}
    if "role_layouts" not in view:
        return dict(facts, local_layout="NOT_CAPTURED")
    layouts = [layout for layout in view["role_layouts"] if layout["predicate"] in expected_frames]
    if not layouts:
        return dict(facts, local_layout="NO_EXPECTED_FRAME_IN_CAPTURED_LAYOUTS")
    if len(expected_frames) != 1 or len({tuple(row["anchor"]) for row in layouts}) != 1:
        return dict(facts, local_layout="ALIGNMENT_UNVERIFIED")
    checked, hits, joint = 0, 0, False
    for ref in refs:
        roles = ref.get("roles", {})  # Only flat reference has qualified local alignment.
        if any(isinstance(value, dict) for value in roles.values()):
            continue
        for layout in layouts:
            options = {}
            for role, expected in roles.items():
                role = "experiencer" if role == "agent" and ref.get("predicate") == "see" else role
                if role not in layout["domains"]:
                    continue
                ids = {choice["id"] for choice in layout["domains"][role]
                       if fold(str(choice["graph"].get("name", ""))) == fold(str(expected))}
                options[role] = ids
                checked += 1
                hits += bool(ids)
            if len(options) == len(roles) and options and all(options.values()):
                joint |= any(all(row.get(role) in ids for role, ids in options.items())
                             for row in layout["selected_assignments"])
    return dict(facts, local_layout="ALIGNED_VALUE_PROJECTION" if checked else "NO_ALIGNED_VALUES",
                compatible_role_domains=hits, compared_role_domains=checked,
                joint_role_assignment_seen=joint if checked else None,
                capture_count=(view.get("sl01_capture") or {}).get("count"),
                capture_omitted=(view.get("sl01_capture") or {}).get("omitted"),
                legacy_layout_cap_hit=len(view["role_layouts"]) >= 28)


def feature_collision(view, refs, match):
    rows = view.get("rows", [])
    if not rows:
        return None
    good = lambda row: any(match(ref, row["graph"]) for ref in refs)
    head = rows[0]
    rivals = [row for row in rows[1:] if good(row)]
    if good(head) or not rivals:
        return None
    fields = ("features", "offset")
    if any(field not in row for row in (head, *rivals) for field in fields):
        return {"observed": False}
    tied = sum(all(head[field] == other[field] for field in fields) for other in rivals)
    return {"observed": True, "same_vector_and_offset": tied, "correct_rivals": len(rivals)}


def axes(text, refs, label, view, *, route, budget, beam):
    nodes = [node for ref in refs for node in flatten(ref)]
    size = len(text)
    return {
        "split": label.get("split", "historical_diagnostic"),
        "source": label.get("origin", "unknown"),
        "family": label.get("group", "unknown"),
        "predicate": sorted({n["predicate"] for n in nodes if n.get("predicate")}) or ["unknown"],
        "operator": sorted({n["operator"] for n in nodes if n.get("operator")}) or ["flat"],
        "construction": sorted({r["construction"] for r in view.get("role_layouts", ()) if r.get("construction")}) or ["unobserved"],
        "length": "00-12" if size <= 12 else "13-24" if size <= 24 else "25-48" if size <= 48 else "49+",
        "reference_depth": str(max(map(depth, refs), default=0)),
        "route": route, "configuration": f"{route}/{budget}/{beam}",
    }


def stable_select(rows, count):
    # Round-robin stage families so one large template does not dominate the probe panel.
    buckets = {}
    for row in rows:
        key = (row["primary_stage"], row["family"])
        buckets.setdefault(key, []).append(row)
    for bucket in buckets.values():
        bucket.sort(key=lambda r: sha256(r["id"].encode()).digest())
    picks = []
    ordered = sorted(buckets.values(), key=lambda b: sha256(
        (b[0]["primary_stage"] + "/" + b[0]["family"]).encode()).digest())
    for index in range(max(map(len, ordered), default=0)):
        for bucket in ordered:
            if index < len(bucket):
                picks.append(bucket[index])
            if len(picks) == count:
                return picks
    return picks
