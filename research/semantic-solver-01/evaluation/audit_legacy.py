"""Codex, 2026-12-02. Evaluator-only replay of the exposed SCVC02 legacy challenge."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
from importlib import import_module
import json
from pathlib import Path
import sys


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def index(path):
    rows = {}
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line)
            if row["id"] in rows:
                raise ValueError("duplicate historical record")
            rows[row["id"]] = row
    return rows


def relaxed(node, explicit_sufficiency):
    if not isinstance(node, dict) or "operator" not in node:
        return node
    label = node["operator"]
    if label == "temporal_order":
        label = "before"
    elif label == "sufficient_condition" and explicit_sufficiency:
        label = "conditional"
    # The documented legacy sufficiency sensitivity applies to the leading
    # construction, not arbitrary embedded conditional expressions.
    return {**node, "operator": label, "args": [relaxed(child, False) for child in node["args"]]}


def discrepancy(expected, actual, scorer, path=()):
    """Describe mismatches without exporting private text, entity names or graphs."""
    if not isinstance(actual, dict):
        return [{"path": path, "kind": "missing_subgraph"}]
    if "operator" in expected:
        differences = []
        wanted, observed = expected["operator"], actual.get("operator")
        if scorer.normalize_operator(wanted) != scorer.normalize_operator(observed):
            differences.append({"path": path, "kind": "operator", "expected": wanted,
                                "observed": observed})
        args = actual.get("args", ())
        if len(expected["args"]) != len(args):
            differences.append({"path": path, "kind": "operand_count", "expected": len(expected["args"]),
                                "observed": len(args)})
        elif len(args) == 2 and scorer.full(expected["args"][0], args[1]) and scorer.full(expected["args"][1], args[0]):
            if not all(scorer.full(left, right) for left, right in zip(expected["args"], args)):
                differences.append({"path": path, "kind": "operand_order"})
                return differences
        for position, (left, right) in enumerate(zip(expected["args"], args)):
            differences.extend(discrepancy(left, right, scorer, (*path, position)))
        return differences
    wanted = expected.get("predicate")
    if wanted != actual.get("predicate"):
        return [{"path": path, "kind": "predicate_or_embedding", "expected": wanted,
                 "observed": actual.get("predicate") or actual.get("operator")}]
    want_roles = expected.get("roles", {})
    if wanted == "see" and "agent" in want_roles:
        want_roles = {("experiencer" if name == "agent" else name): value for name, value in want_roles.items()}
    seen_roles = actual.get("roles", {})
    differing = set(want_roles) ^ set(seen_roles)
    results = []
    if differing:
        results.append({"path": path, "kind": "role_set", "missing": sorted(set(want_roles) - set(seen_roles)),
                        "extra": sorted(set(seen_roles) - set(want_roles))})
    for role in sorted(set(want_roles) & set(seen_roles)):
        if scorer.fold(scorer.name(seen_roles[role]) or "") != scorer.fold(want_roles[role]):
            results.append({"path": path, "kind": "role_identity", "role": role,
                            "observed_type": seen_roles[role].get("type")})
    return results


def replay(args):
    sys.path.insert(0, str(args.runtime))
    sys.path.insert(0, str(args.scorer))
    from scvc02.engine import Engine, canonical

    GraphValidator = import_module(args.validator_module).GraphValidator
    scorer = import_module("score")
    inputs = index(args.input)
    labels = index(args.reference)
    recorded = index(args.answers)
    if inputs.keys() != labels.keys() or labels.keys() != recorded.keys():
        raise ValueError("historical assets are not paired")
    receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
    for field, path in (("input_sha256", args.input), ("answers_sha256", args.answers),
                        ("source_overlay_sha256", args.overlay), ("context_overlay_sha256", args.context)):
        if receipt[field] != digest(path):
            raise ValueError("frozen replay bytes differ: " + field)
    for path, expected in receipt["runtime_files_sha256"].items():
        if digest(args.runtime / "scvc02" / path) != expected:
            raise ValueError("historical Python file differs: " + path)
    network_attempts = Counter()

    def audit(event, _):
        if event.startswith("socket."):
            network_attempts[event] += 1
            raise RuntimeError("network access was blocked")

    sys.addaudithook(audit)
    engine = Engine(source_path=args.source, overlay=args.overlay, context_overlay=args.context)
    validator = GraphValidator(engine.frame_contract)
    totals = Counter()
    rows, private = [], []
    for key, answer in recorded.items():
        previous, = answer["turns"]
        if previous["status"] != "RESOLVED":
            continue
        gold_ref = labels[key]
        target = gold_ref["reference"]["graph"]
        old_correct = scorer.full(target, previous["graph"])
        text, = inputs[key]["turns"]
        current = engine.parse(text, route=receipt["route"], budget=receipt["budget"],
                               beam=receipt["beam"], display=receipt["display"], diagnostic=True)
        expected_identity = sha256(key.encode()).hexdigest()
        if current["status"] != previous["status"] or canonical(current["graph"]) != canonical(previous["graph"]):
            raise ValueError("historic RESOLVED failed exact replay: " + expected_identity)
        totals["resolved_replayed"] += 1
        option = current["candidates"][0]
        validation = validator.validate(current["graph"], option["evidence"],
                                        text=current["trace"]["normalized"],
                                        construction=option["construction"])
        if old_correct:
            totals["strict_correct_preserved_by_validator"] += validation.complete
            totals["strict_correct_resolved_replayed"] += 1
            continue
        totals["strict_false_complete_replayed"] += 1
        stratum = gold_ref["stratum"]
        compatibility = scorer.full(target, relaxed(current["graph"], text.startswith("只要")))
        differences = discrepancy(target, current["graph"], scorer)
        axes = sorted({entry["kind"] for entry in differences})
        if any(issue.code == "UNLICENSED_BARE_SOURCE_SPLIT" for issue in validation.issues):
            axes.append("unwitnessed_source_segmentation")
        if any(entry.get("expected") == "not" and entry.get("observed") == "not_actual"
               for entry in differences):
            axes.append("negation_vs_nonoccurrence")
        if any(entry.get("expected") == "and" and entry.get("observed") == "simultaneous"
               for entry in differences):
            axes.append("coordination_vs_overlap")
        if "role_identity" in axes and "role_set" not in axes:
            axes.append("nominal_identity_or_modifier_projection")
        assessment = ("strict_label_compatibility" if compatibility else
                      "validator_detected_semantic_error" if not validation.complete else
                      "structurally_plausible_semantic_mismatch")
        totals[assessment] += 1
        details = {
            "case_id_sha256": expected_identity, "stratum": stratum,
            "strict_discrepancies": differences, "interpretation": assessment, "diagnosis_axes": axes,
            "candidate_proof_complete": validation.complete,
            "validator_issues": [issue.code for issue in validation.issues],
            "exact_stage": {
                "root_generated": any(scorer.full(target, item["graph"])
                                      for branch in current["trace"]["branches"]
                                      for item in branch["root_before_beam"]),
                "root_retained": any(scorer.full(target, item["graph"])
                                     for item in current["trace"]["pre_display"]),
                "top_12": any(scorer.full(target, item["graph"]) for item in current["candidates"][:12]),
            },
        }
        rows.append(details)
        private.append({**details, "id": key, "input": text, "reference_graph": target,
                        "resolved_graph": current["graph"], "validation": validation.as_dict(),
                        "candidate_references": option["evidence"], "legacy_trace": current["trace"]})
    if totals["resolved_replayed"] != 23 or totals["strict_false_complete_replayed"] != 17:
        raise ValueError("frozen historical resolved counts changed")
    return {"cohort": "exposed historical challenge; replay only", "baseline": "SCVC02 R03 B",
            "sha256": {name: digest(getattr(args, name))
                       for name in ("input", "reference", "answers", "receipt")},
            "replay_verified": True, "counts": dict(totals), "cases": rows,
            "python_socket_audit": dict(network_attempts)}, private


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("input", "reference", "answers", "receipt", "source", "overlay", "context",
                 "runtime", "scorer", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--private-output", type=Path)
    parser.add_argument("--validator-module", default="solver01.validator")
    args = parser.parse_args()
    report, private = replay(args)
    for path, data in ((args.output, report), (args.private_output, private)):
        if path is not None:
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
    print(json.dumps(report["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
