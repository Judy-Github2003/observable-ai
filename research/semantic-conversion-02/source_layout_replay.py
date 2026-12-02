"""Codex, 2026-12-02. Paired raw controls for the UD marked layout."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from scvc02.engine import Engine, canonical
from scvc02.source_layouts import CONTRACT
from scvc02.sources import readonly


CONTROLS = (
    ("positive", "老师将文件交给学生", "give"),
    ("positive", "老师將文件交给学生", "give"),
    ("positive", "学生将书读了", "read"),
    ("future_control", "学生将读书", None),
    ("destination_control", "学生将学校前往", None),
    ("type_control", "老师将桌子喝了", None),
    ("prior_grammar_control", "小明把书读了", "read"),
)


def run(parent, overlay):
    results = {}
    for name, mode, disabled in (("initial", "proposal", ()), ("support_only", "support", ()),
                                 ("off", "off", ()), ("ud_disabled", "proposal", ("UD",)),
                                 ("restored", "proposal", ())):
        engine = Engine(parent, overlay=overlay, source_mode=mode, disabled=disabled)
        rows = []
        try:
            for route in ("a", "b"):
                for scope, text, expected in CONTROLS:
                    result = engine.parse(text, route=route, trace=True)
                    graph = result["graph"]
                    selected = result["candidates"][0] if graph else {}
                    evidence = selected.get("evidence", ())
                    proof = [ref for ref in evidence if ref == CONTRACT
                             or ref.startswith("OA:SCV2:EVIDENCE:UD-CHINESE-GSD:")]
                    actual = graph.get("predicate") if graph else None
                    if scope == "positive" and name in {"initial", "restored"}:
                        assert result["status"] == "RESOLVED" and actual == expected and CONTRACT in proof
                    elif scope == "prior_grammar_control":
                        assert result["status"] == "RESOLVED" and actual == expected and CONTRACT not in proof
                    else:
                        assert result["status"] != "RESOLVED" and CONTRACT not in proof
                    rows.append({"route": route, "scope": scope, "input_sha256": sha256(text.encode()).hexdigest(),
                                 "predicate": actual, "status": result["status"],
                                 "construction": selected.get("construction"), "evidence": proof,
                                 "graph_sha256": sha256(canonical(graph).encode()).hexdigest()})
        finally:
            engine.sources.close()
        results[name] = rows
    assert results["initial"] == results["restored"], "Restored source layout changed output"
    with closing(readonly(parent)) as database:
        raw_exact = sum(bool(database.execute("select 1 from knowledge where query=? limit 1", (control[1],)).fetchone())
                        for control in CONTROLS)
    return {"scope": "teacher-authored raw development controls; no gold-assisted student input",
            "source_causal_positives": 3, "source_causal_route_executions": 6,
            "restored_identity": True, "parent_exact_query_matches": raw_exact, "modes": results}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for name in ("parent", "overlay", "out"):
        cli.add_argument("--" + name, required=True, type=Path)
    args = cli.parse_args()
    answer = run(args.parent, args.overlay)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(answer, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in answer.items() if key != "modes"}))
