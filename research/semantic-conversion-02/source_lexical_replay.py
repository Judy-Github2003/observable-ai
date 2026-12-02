"""Codex, 2026-12-02. Raw lexical-type replay with each native source isolated."""
from argparse import ArgumentParser
from contextlib import closing
import hashlib
import json
from pathlib import Path

from scvc02.engine import Engine, canonical
from scvc02.sources import readonly


PROBES = (
    ("HOWNET", "COW", "小明喝羹", "小明修理羹", "drink"),
    ("HOWNET", "COW", "小明吃面饼", "小明喝面饼", "eat"),
    ("HOWNET", "COW", "小明看见公交", "小明喝公交", "see"),
    ("COW", "HOWNET", "小明吃五香卤肉", "小明驾驶五香卤肉", "eat"),
    ("COW", "HOWNET", "小明喝佳酿", "小明驾驶佳酿", "drink"),
    ("COW", "HOWNET", "小明看见小轮车", "小明吃小轮车", "see"),
)


def paired(parent, overlay):
    trials, lexical_counts = {}, {}
    for label, extra_disabled in (("active", ()), ("ablated", ("source-types",)), ("restored", ())):
        cases = []
        for target, disabled, positive, contrast, predicate in PROBES:
            engine = Engine(parent, overlay=overlay, disabled=(disabled, *extra_disabled))
            lexical_counts[label + ":" + target] = len(engine.sources._cow_types)
            try:
                for route in ("a", "b"):
                    for kind, text in (("positive", positive), ("contrast", contrast)):
                        response = engine.parse(text, route=route, trace=True)
                        graph = response.get("graph")
                        proof = response["candidates"][0].get("evidence", ()) if graph else ()
                        cases.append({
                            "source": target, "route": route, "kind": kind,
                            "expected_positive_predicate": predicate,
                            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                            "status": response["status"],
                            "predicate": graph.get("predicate") if graph else None,
                            "roles": {key: {"type": role.get("type"), "source_sense": role.get("sense")}
                                      for key, role in (graph or {}).get("roles", {}).items()},
                            "matched_type_contracts": [item for item in proof if item.startswith("OA:SCVC02:TYPE:")],
                            "graph_sha256": hashlib.sha256(canonical(graph).encode("utf-8")).hexdigest(),
                        })
            finally:
                engine.sources.close()
        trials[label] = cases
    if trials["active"] != trials["restored"]:
        raise AssertionError("type contract restoration changed semantics")
    if any(item["status"] == "RESOLVED" for item in trials["active"] if item["kind"] == "contrast"):
        raise AssertionError("type mismatch was promoted to a complete graph")
    changed = {}
    for target in ("HOWNET", "COW"):
        changed[target] = sum(row["status"] == "RESOLVED" and prior["status"] != "RESOLVED"
                              and row["source"] == target and row["kind"] == "positive"
                              and row["predicate"] == row["expected_positive_predicate"] and bool(row["matched_type_contracts"])
                              for row, prior in zip(trials["active"], trials["ablated"]))
        if not changed[target]:
            raise AssertionError(f"{target} produced no source-causal raw graph")
    with closing(readonly(parent)) as database:
        overlap = sum(bool(database.execute("SELECT 1 FROM knowledge WHERE query=? LIMIT 1", (text,)).fetchone())
                      for _, _, positive, contrast, _ in PROBES for text in (positive, contrast))
    return {"scope": "authored development comparisons only, mutually isolated native sources",
            "distinct_cases": 2 * len(PROBES), "prior_exact_matches": overlap, "restore_exact": True,
            "causal_source_raw_resolutions": changed, "projected_cow_synsets": lexical_counts, "trials": trials}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for name in ("parent", "overlay", "out"):
        cli.add_argument("--" + name, required=True, type=Path)
    config = cli.parse_args()
    result = paired(config.parent, config.overlay)
    with config.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(result["causal_source_raw_resolutions"]))
