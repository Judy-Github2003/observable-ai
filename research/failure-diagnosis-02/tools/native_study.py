"""Codex, 2026-12-02. Re-run the native factorial through the frozen E3 role solver."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import asdict
from itertools import combinations
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

from study_env import BUILD, HOME_DIR, locations, study_arm

sys.path.insert(0, str(HOME_DIR))
from fda2.causal import Trial, assess
from fda2.core import Trace, digest
from fda2.stream import sha256_file


def run(args):
    paths = locations(args.build)
    sys.path[:0] = [str(paths["app"]), str(paths["app"] / "tools")]
    from native_factorial import compact, move_span, rows, run_cell
    from sl02.runtime import deny_network
    network = deny_network()
    prompts = {row["id"]: row for row in rows(args.inputs)}
    identities = [row["id"] for row in rows(args.members)]
    if not (len(identities) == len(set(identities)) == 68 and set(identities) <= prompts.keys()):
        raise ValueError("native benchmark membership differs")
    factors = ("layout", "lexeme", "type")
    cells = tuple(cell for size in range(4) for cell in combinations(factors, size))
    variants = [(("baseline" if not cell else "treatment" if cell == factors else "+".join(cell)), cell, False)
                for cell in cells]
    variants += [("sham", ("sham-layout", "sham-lexeme", "sham-type"), False),
                 ("restore", (), False), ("negative", factors, True)]
    code = {"symbol": "native_factorial.run_cell", "sha256": sha256_file(paths["app"] / "tools/native_factorial.py")}
    scope = "FDA training-split native occurrence and source spans; reference available only to isolated oracle and judge"
    result, integrity, reason_counts = Counter(), Counter(), Counter()
    start = perf_counter()
    with study_arm(paths, "E3") as (engine, pins, sl01), gzip.open(
        args.out, "xt", encoding="utf-8", newline="\n"
    ) as out:
        for identity in identities:
            record = prompts[identity]
            text, offsets = compact(record["text"])
            contract = record["contract"]
            spans = [contract["raw_span"], *[role["span"] for role in contract["roles"]]]
            projections = [(raw, move_span(raw, offsets)) for raw in spans]
            invariant = {"input_sha256": digest(record["text"]), "runtime_sha256": code["sha256"],
                         "assets": pins, "sl01": sl01, "policy": {"arm": "E3", "route": "b", "budget": 2048,
                           "beam": 24, "oracle": "FDA localized diagnostic, frozen prior helper"}, "case_id": identity}
            trace = Trace("native/" + identity, invariant)
            source = trace.obj("raw_input", record["text"], ref={"file_sha256": args.input_hash, "case": identity})
            normalized = trace.obj("normalized_input", text)
            ref = trace.obj("native_reference", contract, origin="oracle",
                            ref={"file_sha256": args.input_hash, "case": identity})
            coordinate = trace.obj("reference_alignment", projections, retain=True)
            trace.event("normalize", [source], [normalized], code=code)
            trace.event("map_overt_spans", [normalized, ref], [coordinate], code=code, relation="supervised_by")
            trials = {}
            for label, cell, wrong in variants:
                replay, facts = run_cell(engine, record, cell, wrong)
                spec = trace.obj("intervention", {"cells": cell, "wrong_role": wrong}, origin="oracle", retain=True)
                observation = trace.obj("weighted_role_outcome", facts, origin="runtime", retain=True)
                trace.event("solve_roles_and_independent_validate", [normalized, coordinate, spec], [observation],
                            code=code, reason="exact_valid_local_graph" if replay.target_pass else "no_exact_observed",
                            details={"declaration": "original anchor, role assignment and validator across one occurrence",
                                     "search_limited": facts["limitations"], "nodes_used": facts["used"]})
                attempts_invariant = dict(invariant)
                trials[label] = Trial.observed(label, attempts_invariant, replay.outcome_hash, observation,
                                               target=replay.target_pass)
                result[label] += replay.target_pass
                reason_counts.update(facts["issue_counts"])
            order = ("baseline", "treatment", "sham", "restore", "negative")
            report = assess(*(trials[k] for k in order), cause="CONSTRAINT_OR_TYPE_FAILURE",
                            local=True, definition="valid complete local graph with exact role spans' values")
            integrity[report["grade"]] += 1
            integrity.update(report["failures"])
            integrity["aligned_occurrences"] += all(compact_span is not None for _, compact_span in projections)
            trace.scope("root", "execution envelope", completed=True, captured=True, comparable=True,
                        reason="local target restricted to same predicate occurrence; no full-sentence evidence")
            trace.validate()
            out.write(json.dumps({"case_id": identity, "graph": trace.snapshot(), "qualification": report},
                                 ensure_ascii=False, separators=(",", ":")) + "\n")
    data = {"case_count": len(identities), "count_per_attempt": dict(result), "runtime_executions": len(identities) * len(variants),
            "integrity": dict(integrity), "validation_issues": dict(reason_counts), "scope": scope,
            "elapsed_seconds": perf_counter() - start, "socket_attempts": dict(network),
            "input_sha256": args.input_hash, "private_evidence_sha256": sha256_file(args.out)}
    args.report.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=BUILD)
    for key in ("inputs", "members", "out", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    a.input_hash = sha256_file(a.inputs)
    run(a)


if __name__ == "__main__":
    main()
