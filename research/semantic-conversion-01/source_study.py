"""Reproduce source-specific, teacher-authored development controls.

Codex, 2026-12-02. These controls do not use any independent holdout.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

from scv2.engine import Engine
from scv2.sources import SourceContracts


# The strata intentionally test semantic selection, partial support and
# corroboration separately. No source-owned task utterance or labels are here.
CONTROLS = (
    ("hownet_typed_transfer", "知更鸟看见了驯鹿", "HOWNET", "HOWNET-OPEN", (),
     ("RESOLVED", "see"), "selection"),
    ("cow_lexical_presence", "小李看见了圆规", "COW", "COW-1.1", ("HOWNET",),
     ("PARTIAL", "see"), "partial_candidate"),
    ("as_srl_native_role_attestation", "知更鸟看见了驯鹿", "AS-SRL", "AS-SRL", (),
     ("RESOLVED", "see"), "corroboration"),
    ("ud_surface_alternation", "股权被法院冻结了", "UD", "UD-CHINESE-GSD", (),
     ("RESOLVED", "freeze-assets"), "corroboration"),
    ("docfee_financial_scope", "股权被法院冻结了", "DOCFEE", "DOCFEE", (),
     ("RESOLVED", "freeze-assets"), "corroboration"),
    ("gcdt_condition_scope", "如果小明吃苹果，那么小李喝茶", "GCDT", "GCDT", (),
     ("RESOLVED", "conditional"), "corroboration"),
    ("crosswoz_goal_domain", "我询问酒店的价格", "CROSSWOZ", "CROSSWOZ", (),
     ("RESOLVED", "ask-content"), "corroboration"),
    ("risawoz_goal_domain", "我询问酒店的价格", "RISAWOZ", "RISAWOZ-NLU", (),
     ("RESOLVED", "ask-content"), "corroboration"),
)
CONTEXTS = (
    ("agriculture_novel_expression", "本村农民并非全都重视农时", "农时", "RESOLVED"),
    ("transit_novel_expression", "这辆公交不得不临时改线", "改线", "RESOLVED"),
    ("no_marker", "他说农时到了", "农时", "UNKNOWN"),
    ("opposite_direction", "农时过后农民才歇息", "农时", "UNKNOWN"),
)
NEGATIVES = (
    ("finance_non_scope", "小明冻结了饮料", "DOCFEE"),
    ("dialogue_non_scope", "小明询问苹果的颜色", "CROSSWOZ"),
)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def attributed(evidence, marker):
    return sorted(ref for ref in evidence if ":" + marker + ":" in ref)


def compare(parser, text, marker, route):
    res = parser.parse(text, route=route, trace=True)
    chosen = (res.get("candidates") or [{}])[0]
    graph = res.get("graph")
    meaning_key = graph.get("predicate", graph.get("operator")) if graph else None
    return {"status": res["status"], "graph_sha256": digest(graph),
            "semantic_head": meaning_key, "source_witnesses": attributed(chosen.get("evidence", ()), marker),
            "candidate_graphs": len(res.get("candidates", ())),
            "selected_route_ids": chosen.get("routes", ()),
            "complete": chosen.get("complete", False)}


def close(runtime):
    if runtime.sources is not None:
        runtime.sources.close()


def study(parent, overlay, route, *, include_witnesses=False):
    results = {"input_origin": "teacher-authored Chinese development controls",
               "official_holdout": False, "route": route, "results": []}
    for name, text, source, marker, paired_disabled, expected, hypothesis in CONTROLS:
        base = Engine(parent, paired_disabled, overlay)
        off = Engine(parent, (*paired_disabled, source), overlay)
        restored = Engine(parent, paired_disabled, overlay)
        try:
            before = compare(base, text, marker, route)
            ablated = compare(off, text, marker, route)
            after = compare(restored, text, marker, route)
        finally:
            for instance in (base, off, restored):
                close(instance)
        # Source contribution to a graph goes beyond merely finding a source ID
        # only when its controlled removal changes the resulting structure.
        changes_graph = before["graph_sha256"] != ablated["graph_sha256"]
        status_correct = (before["status"], before["semantic_head"]) == expected
        probe = {"hypothesis": hypothesis, "before": before, "ablated": ablated, "restored": after,
                 "selected_source": bool(before["source_witnesses"]),
                 "selected_source_off": bool(ablated["source_witnesses"]),
                 "semantic_graph_changed": changes_graph,
                 "exact_restore": before == after, "expected_semantic_result": status_correct}
        probe["passes"] = (probe["selected_source"] and not probe["selected_source_off"]
                           and probe["exact_restore"] and status_correct
                           and changes_graph == (hypothesis != "corroboration"))
        if not include_witnesses:
            for snapshot in (before, ablated, after):
                snapshot["source_witness_count"] = len(snapshot.pop("source_witnesses"))
        results["results"].append({"id": name, "sentence_sha256": digest(text),
                                   "source": marker, "also_disabled": list(paired_disabled), **probe})

    main = SourceContracts(parent, overlay=overlay)
    off = SourceContracts(parent, disabled=("MICLS",), overlay=overlay)
    restored = SourceContracts(parent, overlay=overlay)
    try:
        unique_texts = {row[1] for row in CONTROLS + CONTEXTS + NEGATIVES}
        overlap_count = sum(bool(main.parent.execute(
            "SELECT 1 FROM knowledge WHERE query=? LIMIT 1", (text,)).fetchone())
            for text in sorted(unique_texts)) if main.parent is not None else None
        results["input_audit"] = {
            "distinct_teacher_texts": len(unique_texts),
            "sc02_exact_active_query_overlaps": overlap_count,
            "scope": "SC02 knowledge query index only; not a cross-corpus holdout audit",
            "compiled_micls_surfaces": len(main.context_forms()),
        }
        results["micls_context_controls"] = []
        for name, text, target, expect in CONTEXTS:
            start = text.index(target)
            stop = start + len(target)
            first, without, again = [item.contextual_senses(text, start, stop)
                                      for item in (main, off, restored)]
            row = {"id": name, "sentence_sha256": digest(text), "before": first["status"],
                   "ablated": without["status"], "restored": again["status"],
                   "exact_restore": first == again,
                   "source_witness_count": len((first.get("selection") or {}).get("support", ())),
                   "passes": first["status"] == expect and without["status"] == "UNKNOWN" and first == again}
            if include_witnesses:
                row["derived_contexts"] = [first, without, again]
            results["micls_context_controls"].append(row)
    finally:
        for source in (main, off, restored):
            source.close()

    runtime = Engine(parent, overlay=overlay)
    try:
        results["scope_negative_controls"] = []
        for name, text, marker in NEGATIVES:
            result = compare(runtime, text, marker, route)
            results["scope_negative_controls"].append({
                "id": name, "sentence_sha256": digest(text), "source": marker,
                "status": result["status"], "passes": not result["source_witnesses"]})
    finally:
        close(runtime)
    rows = [*results["results"], *results["micls_context_controls"], *results["scope_negative_controls"]]
    results.update(passed=sum(row["passes"] for row in rows), total=len(rows))
    return results


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source-db", type=Path, required=True)
    cli.add_argument("--overlay", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--route", choices=("a", "b", "joint"), default="joint")
    cli.add_argument("--include-private-witnesses", action="store_true")
    args = cli.parse_args()
    report = study(args.source_db, args.overlay, args.route,
                   include_witnesses=args.include_private_witnesses)
    if args.output.exists():
        raise FileExistsError("use a new path to retain earlier control results")
    args.output.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                           encoding="utf-8")
    successful, total = report["passed"], report["total"]
    print(f"source-specific controls {successful}/{total}")
    raise SystemExit(successful != total)
