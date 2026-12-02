"""Codex, 2026-12-02. Paired raw development controls for AS-SRL frame proposals."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path

from scvc02.engine import Engine, canonical
from scvc02.source_frames import FRAME_MAPS
from scvc02.sources import readonly


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compare(parent, overlay):
    with closing(readonly(parent)) as database:
        overlap = sum(bool(database.execute("SELECT 1 FROM knowledge WHERE query=? LIMIT 1", (text,)).fetchone())
                      for frame in FRAME_MAPS for text in (frame.positive, frame.contrast))
    trials = []
    for slot, mode in (("initial", "proposal"), ("support_only", "support"),
                       ("ablated", "off"), ("restored", "proposal")):
        engine = Engine(parent, overlay=overlay, source_mode=mode)
        attempt = []
        try:
            for arm in ("a", "b"):
                for spec in FRAME_MAPS:
                    for kind, text in (("positive", spec.positive), ("contrast", spec.contrast)):
                        parsed = engine.parse(text, route=arm, trace=True)
                        graph = parsed["graph"]
                        picked = parsed["candidates"][0] if graph is not None else {}
                        branch = parsed["trace"]["branches"][0]["trace"]
                        anchors = [node["span"] for node in branch
                                   if node["stage"] == "predicate_anchor" and node["frame"] == spec.key]
                        evidence = picked.get("evidence", ())
                        attempt.append({
                            "route": arm, "contract": spec.identity, "kind": kind, "input_sha256": digest(text),
                            "status": parsed["status"], "predicate": graph.get("predicate") if graph else None,
                            "graph_sha256": digest(canonical(graph)),
                            "chosen_roles": {key: value.get("type", value["kind"])
                                             for key, value in (graph or {}).get("roles", {}).items()},
                            "proposed_anchor_spans": anchors,
                            "chosen_source_lineage": [ref for ref in evidence if
                                                      ref.startswith(("OA:SCVC02:MAP:AS-SRL:",
                                                                      "OA:SC02:PREDICATE_OCCURRENCE:AS-SRL:"))],
                            "alternatives": len(parsed["candidates"]),
                        })
        finally:
            engine.sources.close()
        trials.append({"slot": slot, "source_mode": mode,
                       "positive_status": Counter(x["status"] for x in attempt if x["kind"] == "positive"),
                       "contrast_status": Counter(x["status"] for x in attempt if x["kind"] == "contrast"),
                       "raw_attempts": attempt})
    if trials[0]["raw_attempts"] != trials[-1]["raw_attempts"]:
        raise AssertionError("proposal restoration diverged")
    for key in ("emerge", "bring-to", "worry"):
        results = [row for row in trials[0]["raw_attempts"] if row["predicate"] == key]
        if len(results) != 2 or not all(r["status"] == "RESOLVED" and r["chosen_source_lineage"] for r in results):
            raise AssertionError(f"{key} lacks two provenance-backed raw resolutions")
    if any(row["status"] == "RESOLVED" and row["kind"] == "contrast" for trial in trials
           for row in trial["raw_attempts"]):
        raise AssertionError("an invalid role control resolved")
    return {"scope": "hand-authored development contrasts; no member text from native source or heldout",
            "distinct_cases": len(FRAME_MAPS) * 2, "active_prior_exact_matches": overlap,
            "restore_exact": True, "trials": trials}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for argument in ("parent", "overlay", "out"):
        cli.add_argument("--" + argument, required=True, type=Path)
    args = cli.parse_args()
    result = compare(args.parent, args.overlay)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
