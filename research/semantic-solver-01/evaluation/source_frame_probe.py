"""Codex, 2026-12-02. Real SC02 release probe for native frame compilation."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter

from scvc02.engine import Engine
from solver01.native_frames import SourceFrameMixin


class SourceFrameEngine(SourceFrameMixin, Engine):
    pass


POSITIVES = (
    ("教室发生了问题。", "source-event-occur", {"location": "教室", "theme": "问题"}),
    ("消息来自图书馆。", "source-origin", {"theme": "消息", "source": "图书馆"}),
    ("茶来自工厂。", "source-origin", {"theme": "茶", "source": "工厂"}),
    ("记者宣布消息。", "source-announce", {"speaker": "记者", "content": "消息"}),
    ("老师宣布学生买书。", "source-announce", {"speaker": "老师", "content": "buy"}),
    ("政府公布结果。", "source-publish", {"speaker": "政府", "content": "结果"}),
    ("记者公布了报告。", "source-publish", {"speaker": "记者", "content": "报告"}),
    ("公司召开会议。", "source-convene", {"agent": "公司", "theme": "会议"}),
    ("医生参加了会议。", "source-attend", {"agent": "医生", "theme": "会议"}),
    ("会议引起了问题。", "source-bring-about", {"cause": "会议", "result": "问题"}),
    ("学校鼓励学生买书。", "source-encourage", {"speaker": "学校", "recipient": "学生", "action": "buy"}),
    ("医生提醒病人喝水。", "source-remind", {"speaker": "医生", "recipient": "病人", "action": "drink"}),
    ("医院发生了火灾。", "source-event-occur", {"location": "医院", "theme": "火灾"}),
    ("裁员引起了争议。", "source-bring-about", {"cause": "裁员", "result": "争议"}),
)
NEGATIVES = (
    ("书发生了教室。", "source-event-occur"),
    ("水公布政府。", "source-publish"),
    ("石头宣布消息。", "source-announce"),
    ("图书馆来自消息。", "source-origin"),
    ("大树召开会议。", "source-convene"),
    ("会议参加医生。", "source-attend"),
    ("会议引起了纸箱。", "source-bring-about"),
    ("学校鼓励桌子买书。", "source-encourage"),
    ("医生提醒石头喝水。", "source-remind"),
)
CONTROLS = ("小王买书。", "老师给学生一本书。", "如果小王买书，小李就跑步。")


def matches(graph, predicate, expected=None):
    if not isinstance(graph, dict) or graph.get("predicate") != predicate:
        return False
    if expected is None:
        return True
    roles = graph.get("roles", {})
    return set(roles) == set(expected) and all(
        roles[key].get("name", roles[key].get("predicate")) == value for key, value in expected.items()
    )


def evaluate(source_db, overlay):
    cases = [*(("positive",) + case for case in POSITIVES),
             *(("negative", text, key, None) for text, key in NEGATIVES),
             *(("control", text, None, None) for text in CONTROLS)]
    recipes = {
        "prior": {"native_frames": False},
        "support_only": {"source_mode": "support"},
        "source_off": {"source_mode": "off"},
        "source_disabled": {"disabled": ("AS-SRL",)},
        "enabled": {},
        "restored": {},
    }
    results, manifest = {}, None
    for variant, options in recipes.items():
        start = perf_counter()
        engine = SourceFrameEngine(source_db, overlay=overlay, **options)
        if variant == "enabled":
            manifest = engine.native_sources.manifest()
        try:
            by_route = {}
            for route in ("a", "b"):
                summary, records = Counter(), []
                for population, sentence, predicate, roles in cases:
                    parsed = engine.parse(sentence, route, budget=4096, diagnostic=True, trace=True)
                    def correct(candidate):
                        return bool(candidate["complete"] and predicate
                                    and matches(candidate["graph"], predicate, roles))

                    roots = [candidate for branch in parsed["trace"]["branches"]
                             for candidate in branch["root_before_beam"]]
                    retained = parsed["trace"]["pre_display"]
                    complete = [candidate for candidate in retained if correct(candidate)]
                    staged = {
                        "case": sentence,
                        "set": population,
                        "status": parsed["status"],
                        "generated_complete": any(correct(candidate) for candidate in roots),
                        "retained_complete": bool(complete),
                        "displayed_complete": any(correct(candidate) for candidate in parsed["candidates"]),
                        "top_contract": (parsed["graph"] or {}).get("predicate"),
                        "top_exact": (population == "positive" and parsed["status"] == "RESOLVED"
                                      and matches(parsed["graph"], predicate, roles)),
                        "top_graph": parsed["graph"],
                    }
                    if complete:
                        staged["teacher_contract_provenance"] = any(
                            ref.startswith("OA:SS01:MAP:AS-SRL:") for ref in complete[0]["evidence"]
                        )
                        staged["native_evidence_provenance"] = any(
                            ref.startswith("OA:SC02:EVIDENCE:") for ref in complete[0]["evidence"]
                        )
                    summary[population + "_cases"] += 1
                    summary[population + "_top_exact"] += staged["top_exact"]
                    for metric in ("generated_complete", "retained_complete", "displayed_complete"):
                        summary[population + "_" + metric] += staged[metric]
                    records.append(staged)
                by_route[route] = {"summary": dict(summary), "cases": records}
            results[variant] = {"routes": by_route, "elapsed_seconds": perf_counter() - start}
        finally:
            engine.sources.close()
    for route in ("a", "b"):
        for arm in ("prior", "support_only", "source_off", "source_disabled"):
            assert not results[arm]["routes"][route]["summary"]["positive_retained_complete"]
        on = results["enabled"]["routes"][route]
        off = results["prior"]["routes"][route]
        assert on == results["restored"]["routes"][route]
        assert not on["summary"]["negative_generated_complete"]
        assert [r for r in on["cases"] if r["set"] == "control"] == [
            r for r in off["cases"] if r["set"] == "control"
        ]
    return {
        "design": "Authored targeted source-development interventions against the real SC02 read-only release.",
        "scope": "Frozen SCVC02 Analysis A/B with native frame injection only. Local candidate completeness.",
        "version": "SS01-R05-v1",
        "native_manifest": manifest,
        "arms": results,
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--source-db", type=Path, required=True)
    args.add_argument("--source-overlay", type=Path, required=True)
    args.add_argument("--out", type=Path, required=True)
    args = args.parse_args()
    output = evaluate(args.source_db, args.source_overlay)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({arm: {route: result["summary"] for route, result in data["routes"].items()}
                      for arm, data in output["arms"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
