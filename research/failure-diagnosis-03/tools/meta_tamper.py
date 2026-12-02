"""Codex, 2026-12-02. Mutate independent FDA-02 trace copies and score detection."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from hashlib import file_digest
from pathlib import Path
import gzip
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda3.meta import CaptureWitness, audit_capture, digest, edge_key
from meta_exam import PANELS, graph_for, reseal


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load_target(directory):
    with gzip.open(directory / "provenance.jsonl.gz", "rt", encoding="utf8") as stream:
        return {row["id"]: row for row in map(json.loads, stream) if row["mode"] == "targeted"}


def delete_stage(graph, event):
    graph["events"].remove(event)
    graph["edges"] = [edge for edge in graph["edges"] if edge["event_id"] != event["id"]]
    for number, remaining in enumerate(graph["events"], 1):
        remaining["sequence"] = number


def drop_key_event(graph):
    delete_stage(graph, next(event for event in graph["events"] if event["operation"] == "project executed turn"))


def drop_source_edge(graph):
    graph["edges"].remove(next(edge for edge in graph["edges"] if edge["relation"] == "cites_source_ref"))


def coalesce_identity(graph):
    by_content = {}
    for node in graph["nodes"]:
        key = (node["kind"], node["content_sha256"])
        if key in by_content:
            survivor = by_content[key]
            removed = node["id"]
            graph["nodes"].remove(node)
            for event in graph["events"]:
                for field in ("inputs", "outputs"):
                    event[field] = [survivor if identity == removed else identity for identity in event[field]]
            for edge in graph["edges"]:
                for field in ("from", "to"):
                    if edge[field] == removed:
                        edge[field] = survivor
            return
        by_content[key] = node["id"]
    raise LookupError("No equal-valued occurrences")


def mutate_source_id(graph):
    source = next(node for node in graph["nodes"] if node["kind"] == "source_record_ref")
    source["ref"] = {"replaced": "synthetic-unattested-source-id"}
    source["value"] = {"row": "synthetic-unattested-source-id"}
    source["content_sha256"] = digest(source["value"])


def truncate_candidates(graph):
    item = next(node for node in graph["nodes"] if node["kind"] == "ranked_candidates" and node["value"])
    item["value"] = item["value"][:-1]
    item["content_sha256"] = digest(item["value"])


def corrupt_quota(graph):
    scope = next(scope for scope in graph["scopes"] if scope["id"] != "root")
    scope["definition"]["per_symbol_quota"] = 0


def reorder(graph):
    graph["events"][0], graph["events"][1] = graph["events"][1], graph["events"][0]


def duplicate_event(graph):
    graph["events"].append(deepcopy(graph["events"][0]))


def corrupt_asset_pin(graph):
    asset = sorted(graph["context"]["assets"])[0]
    graph["context"]["assets"][asset] = digest("replaced-asset")


def drop_final_input(graph):
    event = next(event for event in graph["events"] if event["operation"] == "project executed turn")
    node = event["inputs"].pop()
    graph["edges"] = [edge for edge in graph["edges"] if
                      (edge["from"], edge["to"], edge["event_id"]) != (node, event["id"], event["id"])]


def launder_relation(graph):
    edge = next(edge for edge in graph["edges"] if edge["relation"] == "invoked_from")
    edge["relation"] = "CAUSAL_LOCAL"


MUTATIONS = {
    "delete_critical_event": drop_key_event,
    "delete_provenance_edge": drop_source_edge,
    "merge_equal_content_occurrences": coalesce_identity,
    "rewrite_source_id": mutate_source_id,
    "candidate_truncation": truncate_candidates,
    "lower_declared_quota": corrupt_quota,
    "event_reordering": reorder,
    "duplicate_event_id": duplicate_event,
    "modify_asset_hash": corrupt_asset_pin,
    "remove_final_parent": drop_final_input,
    "context_to_causal": launder_relation,
}


def generated_fixture(panel):
    def candidate_stream():
        for step in range(4):
            yield digest([panel.request, step])

    probes = {"yield_" + str(index): {"identity": value} for index, value in enumerate(candidate_stream())}
    return graph_for(panel, probes)


def examine(baseline, smaller, old_verify, private_path):
    receipt = json.loads((baseline / "RECEIPT.json").read_bytes())
    fewer_receipt = json.loads((smaller / "RECEIPT.json").read_bytes())
    for folder, report in ((baseline, receipt), (smaller, fewer_receipt)):
        if sha(folder / "provenance.jsonl.gz") != report["provenance_sha256"]:
            raise ValueError("Provenance file differs from prior-run receipt")
    full = load_target(baseline)
    fewer = load_target(smaller)
    if set(full) != set(fewer) or len(full) != 3:
        raise ValueError("Unexpected matched trace set")
    summary = {}
    counts = Counter()
    uncertain = Counter()

    def compare(tag, original, changed, sink, verifier):
        witness = CaptureWitness.issue(original)
        baseline_audit = audit_capture(original, witness)
        reseal(changed)
        altered = audit_capture(changed, witness)
        new_flags = sorted(set(altered["flags"]) - set(baseline_audit["flags"]))
        detected = bool(new_flags) and altered["status"] == "TRACE_INCOMPLETE"
        old_rejected = False
        if verifier is not None:
            try:
                verifier(changed)
            except ValueError:
                old_rejected = True
        actual = Counter(edge_key(edge) for edge in changed["edges"])
        expected = Counter(witness.ports)
        counts.update({"TP_edges": sum((expected & actual).values()),
                       "FP_edges": sum((actual - expected).values()), "FN_edges": sum((expected - actual).values())})
        sink.write(json.dumps({"fault": tag, "new_flags": new_flags, "old_rejected": old_rejected,
                               "baseline": original["sha256"], "mutated": changed["sha256"],
                               "audit": altered}, ensure_ascii=False) + "\n")
        stats = summary.setdefault(tag, Counter())
        stats.update({"tested": 1, "fda3_detected": int(detected), "fda2_structural_reject": int(old_rejected)})

    with gzip.open(private_path, "xt", encoding="utf8") as sink:
        for identifier, row in full.items():
            graph = row["v2"]
            witness = CaptureWitness.issue(graph)
            audit = audit_capture(graph, witness)
            uncertain["unmodified_bounded_traces_flagged_as_incomplete"] += audit["status"] == "TRACE_INCOMPLETE"
            uncertain["unmodified_false_tamper_flags"] += bool(set(audit["flags"]) - {"BOUNDED_OR_DROPPED"})
            uncertain["without_witness_marked_incomplete"] += audit_capture(graph)["status"] == "TRACE_INCOMPLETE"
            for tag, mutate in MUTATIONS.items():
                altered = deepcopy(graph)
                mutate(altered)
                compare(tag, graph, altered, sink, old_verify)
            lower = fewer[identifier]
            uncertain["actual_lower_quota_fingerprint_equal"] += row["functional"] == lower["functional"]
            uncertain["actual_lower_quota_event_count_reduced"] += len(lower["v2"]["events"]) < len(row["v2"]["events"])
            small = lower["v2"]
            uncertain["actual_lower_quota_capture_reported_incomplete"] += (
                audit_capture(small, CaptureWitness.issue(small))["status"] == "TRACE_INCOMPLETE"
            )
        for panel in PANELS:
            graph = generated_fixture(panel)
            altered = deepcopy(graph)
            delete_stage(altered, altered["events"][1])
            compare("drop_real_fixture_generator_yield", graph, altered, sink, None)
    all_tested = sum(value["tested"] for value in summary.values())
    found = sum(value["fda3_detected"] for value in summary.values())
    count_tp = counts["TP_edges"]
    return {
        "scope": "11 mutations on each of 3 fresh frozen E3 traces; actual synthetic generator yields for three further mutations",
        "matrix": summary,
        "trace_fidelity_detection": {"detected": found, "tested": all_tested},
        "edge_differences": counts,
        "mutated_payload_edge_precision": count_tp / (count_tp + counts["FP_edges"]),
        "mutated_payload_edge_recall": count_tp / (count_tp + counts["FN_edges"]),
        "unknown_and_control": uncertain,
        "capture_cost_and_mode_parity": {key: receipt[key] for key in (
            "cases", "turns", "runtime", "modes", "mode_differences", "timing",
            "rss_bytes", "process_peak_rss_bytes", "observer_errors", "socket_attempts"
        )},
        "source_pins": {key: receipt[key] for key in (
            "runtime", "inputs_sha256", "source_hashes", "provenance_sha256"
        )},
        "limits": ["Witness is issued from already captured output before export mutation.",
                   "It cannot prove engine-wide exhaustiveness or detect mutations upstream of both channels.",
                   "The E3 cases begin with bounded capture; false tamper detection is counted separately from expected incompleteness.",
                   "Graph payload edge precision/recall measures injected deviations from the preserved pre-export graph, not correctness of every semantic edge."],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--lower-quota", type=Path, required=True)
    parser.add_argument("--fda02-source", type=Path, required=True)
    parser.add_argument("--private-out", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.fda02_source))
    from fda2.core import verify
    result = examine(args.baseline, args.lower_quota, verify, args.private_out)
    result["private_mutation_index_sha256"] = sha(args.private_out)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({key: result[key] for key in ("trace_fidelity_detection", "unknown_and_control", "edge_differences")}))


if __name__ == "__main__":
    main()
