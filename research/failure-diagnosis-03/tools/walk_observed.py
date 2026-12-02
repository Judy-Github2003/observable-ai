"""Codex, 2026-12-02. Reuse the frozen FDA-02 graph walker for joins in live R3 receipts."""
from argparse import ArgumentParser
from collections import Counter
from gzip import open as compressed
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.knowledge import file_sha


SOURCE_KINDS = frozenset({"SOURCE_ROW", "ACTIVE_KNOWLEDGE_RECORD"})
DECISION_KINDS = frozenset({"DECISION", "RANKED_CANDIDATE"})


def walk_knowledge(args):
    sys.path.insert(0, str(args.fda02))
    from fda2.core import verify, walk

    with compressed(args.trace, "rt", encoding="utf8") as stream:
        artifact = json.load(stream)
    counts = Counter()
    source_kinds, back_kinds, scope_reasons = Counter(), Counter(), Counter()
    with args.local.open("x", encoding="utf8", newline="\n") as stream:
        for request in artifact["runtime"]:
            if "complete_trace" not in request:
                continue
            for label, key in (("primary", "complete_trace"), ("late", "late_trace")):
                graph = request[key]
                verify(graph)
                counts[label + "_graphs"] += 1
                scope_reasons.update(row.get("reason") or "NO_REASON_DECLARED" for row in graph["scopes"])
                for node in graph["nodes"]:
                    forward = node["kind"] in SOURCE_KINDS
                    if not forward and node["kind"] not in DECISION_KINDS:
                        continue
                    branch = walk(graph, node["id"], forward=forward)
                    kinds = Counter(row.get("kind", "EVENT") for row in branch["items"])
                    if forward:
                        counts["source_seeds"] += 1
                        if any(kinds[kind] for kind in DECISION_KINDS):
                            counts["sources_reaching_decision_or_ranked"] += 1
                        source_kinds.update(kinds)
                    else:
                        counts["decision_or_ranked_seeds"] += 1
                        if kinds["INPUT"]:
                            counts["decision_or_ranked_with_input"] += 1
                        if any(kinds[kind] for kind in SOURCE_KINDS):
                            counts["decision_or_ranked_with_observed_source"] += 1
                        back_kinds.update(kinds)
                    stream.write(json.dumps({
                        "request_id": request["id"], "branch": label, "forward": forward, "start": node["id"],
                        "node_kinds": kinds, "scope_ids": sorted({item["scope_id"] for item in branch["items"]}),
                        "objects": [item["id"] for item in branch["items"]], "edges": branch["edges"],
                        "meaning": branch["meaning"],
                    }, ensure_ascii=False, separators=(",", ":")) + "\n")
    report = {
        "counts": counts, "forward_kind_occurrences": source_kinds, "backward_kind_occurrences": back_kinds,
        "scope_reasons": scope_reasons, "private_walk_sha256": file_sha(args.local),
        "input_trace_sha256": file_sha(args.trace),
        "scope": "Verified observed graph reachability only. A seed can be present in multiple windows or paths. Absence and causal effect require separate evidence.",
    }
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(counts))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("fda02", "trace", "local", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    walk_knowledge(p.parse_args())
