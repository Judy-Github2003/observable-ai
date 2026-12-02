"""Codex, 2026-12-02. Inspect the 122 historical local-binding misses by scoped intervention."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
import gzip
import json
import sys

from study_env import BUILD, HOME_DIR, locations, study_arm

sys.path.insert(0, str(HOME_DIR))
from fda2.causal import Trial, assess
from fda2.core import Trace, digest
from fda2.stream import sha256_file


STAGE = "SOME_EXPECTED_BINDINGS_OBSERVED_NO_CORRECT_ROOT"


def read(path):
    with path.open(encoding="utf-8-sig") as source:
        return [json.loads(line) for line in source if line.strip()]


def compose_child(analysis, expected, span):
    """Offer minimally typed, source-aligned leaves only to this isolated diagnostic."""
    from scvc02.engine import Nominal, entity, operator
    from solver01.constraints import RoleChoice
    left, right = span
    if "operator" in expected:
        # No scope oracle for arbitrary internal shapes. Negation needs an observed cue.
        if expected["operator"] not in {"negation", "not"} or len(expected["args"]) != 1:
            return None, "UNSUPPORTED_CHILD_OPERATOR"
        if not any(cue in analysis.text[left:right] for cue in ("不", "没", "未", "无")):
            return None, "UNALIGNED_NEGATION"
        inner, reason = compose_child(analysis, expected["args"][0], span)
        return (replace(inner, graph=operator("negation", inner.graph)), reason) if inner else (None, reason)
    frame = analysis.engine.frame_contract(expected.get("predicate"))
    if frame is None:
        return None, "FRAME_UNAVAILABLE"
    anchors = [(a, b) for a, b, frame_option in analysis.frame_anchors(left, right) if frame_option.key == frame.key]
    if len(anchors) != 1:
        return None, "PREDICATE_ANCHOR_NOT_UNIQUE"
    roles = expected["roles"]
    if frame.key == "see" and "agent" in roles:
        roles = {("experiencer" if role == "agent" else role): val for role, val in roles.items()}
    if set(roles) - {item.name for item in frame.roles}:
        return None, "ROLE_NOT_EXPRESSIBLE"
    domains = {}
    for i, role in enumerate(frame.roles):
        if role.name not in roles:
            if role.optional:
                continue
            return None, "UNOBSERVED_REQUIRED_ROLE_ALIGNMENT"
        value = roles[role.name]
        if not isinstance(value, str) or not value:
            return None, "COMPLEX_ROLE_ALIGNMENT_UNAVAILABLE"
        start = analysis.text.find(value, left, right)
        if start < 0 or analysis.text.find(value, start + 1, right) >= 0:
            return None, "ROLE_LITERAL_NOT_UNIQUE"
        types = role.types
        if not types:
            return None, "NO_TYPE_CONTRACT"
        options = tuple(RoleChoice(Nominal(entity(value, typ), 1, ("T:FDA02:local_overt_role",), True),
                                   (start, start + len(value))) for typ in types)
        domains[i] = options
    assignments = analysis._solve_roles(frame, domains, "active", (), anchors[0])
    for binding in assignments:
        candidate = analysis.finish(frame, binding, "active", None, (), anchors[0])
        if candidate and candidate.complete:
            validation = analysis.engine.validator.validate(candidate.graph, candidate.evidence, text=analysis.text,
                                                            construction=candidate.construction)
            if validation.valid:
                return candidate, "VALID_TYPED_CHILD"
    return None, "CHILD_VALIDATOR_REJECTS"


def case_study(engine, text, expected):
    from native_factorial import compact
    from score import full, normalize_operator
    from solver01 import recursive
    surface, _ = compact(text)
    scope = {"inputs": surface, "cues": (), "children": (), "fail_reason": None}
    if len(expected.get("args", ())) != 2:
        return scope | {"fail_reason": "UNSUPPORTED_ROOT_ARITY"}
    left, right = expected["args"]
    op = expected["operator"]
    drafts = (*recursive.proposals(surface, 0, len(surface)), *recursive.additional_scopes(surface, 0, len(surface)))
    matches = [draft for draft in drafts if normalize_operator(draft.operator) == normalize_operator(op)]
    if len(matches) != 1:
        reason = ("NO_SCOPE_PROPOSAL" if not drafts else "NO_MATCHING_SCOPE_PROPOSAL"
                  if not matches else "AMBIGUOUS_MATCHING_SCOPE_PROPOSALS")
        return scope | {"fail_reason": reason, "observed_drafts": len(drafts), "matching_drafts": len(matches)}
    draft = matches[0]
    natural = engine.parse(text, "b", 2048, trace=True, diagnostic=True)
    # Credential-free independent analysis instances share code/assets, but do not share caches.
    def analysis():
        return engine.analysis_type(engine, surface, "b", 2048, {}, False, 16, False, forest=None)
    main = analysis()
    local = (tuple(main.clause(*draft.left)), tuple(main.clause(*draft.right)))
    correct = (tuple(row for row in local[0] if full(left, row.graph)),
               tuple(row for row in local[1] if full(right, row.graph)))
    child_engine = analysis()
    left_injected, left_reason = compose_child(child_engine, left, draft.left)
    right_injected, right_reason = compose_child(child_engine, right, draft.right)
    oracle = ((left_injected,) if left_injected else (), (right_injected,) if right_injected else ())
    natural_targets = [(row["graph"], row.get("issues")) for row in natural.get("interpretations", ())
                       if full(expected, row["graph"])]
    out = scope | {"cues": draft.marker_spans, "children": [draft.left, draft.right],
                   "natural_local_correct": list(map(len, correct)), "natural_local_counts": list(map(len, local)),
                   "natural_root_retained": len(natural_targets), "children_aligned": [left_reason, right_reason],
                   "draft_rule": draft.contract_id}
    repaired = tuple(correct[i][:1] or oracle[i] for i in range(2))
    if not all(repaired):
        return out | {"fail_reason": "CHILD_PRECONDITION_UNAVAILABLE"}

    def try_join(values, definition, *, join_oracle=True):
        worker = analysis()
        # Each supplied value is addressed to a real half-open operand; scope owner still checks markers/overlap.
        ports = {draft.left: values[0], draft.right: values[1]}
        original = worker.clause
        worker.clause = lambda lo, hi: ports[(lo, hi)] if (lo, hi) in ports else original(lo, hi)
        if join_oracle:
            with patch.object(recursive, "proposals", return_value=(definition,)), patch.object(
                recursive, "additional_scopes", return_value=()
            ):
                built = tuple(worker.paired(0, len(surface)))
        else:
            built = tuple(worker.paired(0, len(surface)))
        accepted = 0
        valid = 0
        issues = Counter()
        for row in built:
            check = engine.validator.validate(row.graph, row.evidence, text=surface, construction=row.construction)
            issues.update(issue.code for issue in check.issues)
            valid += bool(check.valid and check.complete)
            accepted += bool(check.valid and check.complete and full(expected, row.graph))
        return {"generated": len(built), "valid": valid, "exact": accepted, "used": worker.used,
                "issues": dict(issues)}

    def swap_two_roles(graph):
        if len(graph.get("roles", ())) >= 2:
            roles = dict(graph["roles"])
            first, second = list(roles)[:2]
            roles[first], roles[second] = roles[second], roles[first]
            return dict(graph, roles=roles)
        if len(graph.get("args", ())) == 1:
            child = swap_two_roles(graph["args"][0])
            return dict(graph, args=[child]) if child else None
        return None

    ordinary = try_join(local, draft, join_oracle=False)
    sham = try_join(local, draft, join_oracle=False)
    restore = try_join(local, draft, join_oracle=False)
    variants = {
        "baseline": ordinary,
        "children_only": try_join(repaired, draft, join_oracle=False),
        "connection_only": try_join(local, draft),
        "treatment": try_join(repaired, draft),
        "sham": sham,
        "restore": restore,
        "negative": try_join(tuple(reversed(repaired)), draft),
        "negative_overlap_or_marker": try_join(repaired, replace(draft, right=draft.left)),
        "negative_unattested_scope": try_join(repaired, replace(draft, marker_spans=())),
    }
    for lane in range(2):
        altered = swap_two_roles(repaired[lane][0].graph)
        if altered:
            choices = list(repaired)
            choices[lane] = (replace(repaired[lane][0], graph=altered),)
            variants["negative_role_swap"] = try_join(choices, draft)
            break
    return out | {"trials": variants}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build", type=Path, default=BUILD)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    b = args.build
    paths = locations(b)
    sys.path[:0] = [
        str(paths["app"]), str(paths["app"] / "tools"),
        str(paths["fda"] / "frozen/research/semantic-conversion-01/benchmark"),
    ]
    from sl02.runtime import deny_network
    network = deny_network()
    stages = b / "failure-diagnosis-01/private/local-historical/CAUSE_EVIDENCE_LOCAL.private.jsonl"
    inputs = paths["previous"] / "private/historical-prompts/FDA1242.jsonl"
    references = b / "semantic-learning-01/private/custody/frozen/references.jsonl"
    cohort = [row for row in read(stages) if row["source_scope"] == "strict" and row["failure_frontier"] == STAGE]
    if len(cohort) != 122 or len({(row["id"], row["turn"]) for row in cohort}) != 122:
        raise ValueError("FDA binding cohort differs")
    prompts = {row["id"]: row for row in read(inputs)}
    targets = {row["id"]: row["reference"] for row in read(references)}
    code = {"symbol": "solver01.recursive.RecursiveScopes.paired",
            "sha256": sha256_file(paths["fda"] / "frozen/research/semantic-solver-01/solver01/recursive.py")}
    census, cells = Counter(), Counter()
    start = perf_counter()
    with study_arm(paths, "E3") as (engine, pins, sl01), gzip.open(args.output, "xt", encoding="utf-8") as out:
        for position, stage in enumerate(cohort):
            identity, turn = stage["id"], stage["turn"]
            text = prompts[identity]["turns"][turn]
            target = targets[identity]
            target = target.get("turns", [target])[turn]["graph"]
            invariant = {"input_sha256": digest(text), "runtime_sha256": code["sha256"], "assets": pins, "sl01": sl01,
                         "policy": {"route": "b", "budget": 2048, "beam": 16, "local_probe_only": True}}
            trace = Trace("composition/" + str(position), invariant)
            source = trace.obj("raw_turn", text, ref={"case": identity, "turn": turn})
            ref = trace.obj("expected_root", target, origin="isolated_reference")
            observed = case_study(engine, text, target)
            value = trace.obj("scope_and_local_domains", {key: val for key, val in observed.items()
                                                         if key not in {"trials", "inputs"}})
            trace.event("same_frame_surface_scope_alignment", [source, ref], [value], code=code,
                        status="blocked" if observed["fail_reason"] else "executed", reason=observed["fail_reason"])
            receipt = None
            if "natural_local_correct" in observed:
                census["both_exact_children_observed"] += all(observed["natural_local_correct"])
                census["one_or_more_children_missing"] += not all(observed["natural_local_correct"])
                census.update("child/" + reason for reason in observed["children_aligned"])
            if "trials" in observed:
                trials = {}
                for label, result in observed["trials"].items():
                    node = trace.obj("local_composition_trial", result)
                    trace.event("compose_then_independent_validate", [value], [node], code=code,
                                details={"attempt": label, **result})
                    trials[label] = Trial.observed(label, invariant, result, node, target=bool(result["exact"]))
                    cells[label] += bool(result["exact"])
                    census["attempts"] += 1
                receipt = assess(*(trials[name] for name in ("baseline", "treatment", "sham", "restore", "negative")),
                                 local=True, cause="COMPOSITION_FAILURE",
                                 definition="exact validated binary scope root in isolated local composer")
                census[receipt["grade"]] += 1
                census.update(receipt["failures"])
            else:
                census["blocked/" + observed["fail_reason"]] += 1
            trace.validate()
            out.write(json.dumps({"id": identity, "turn": turn, "observation": observed, "trace": trace.snapshot(),
                                  "intervention": receipt}, ensure_ascii=False, separators=(",", ":")) + "\n")
    report = {"cases": 122, "counts": dict(census), "exact_by_cell": dict(cells), "scope":
              "Only uniqueness of actual root proposal, overt role alignment and child validity are certified. "
              "No direct final graph injection. Conditional on local candidate oracle, without global adoption.",
              "source_pins": {key: sha256_file(path) for key, path in
                              (("FDA_scope", stages), ("inputs", inputs), ("references", references))},
              "seconds": perf_counter() - start, "socket_attempts": dict(network), "private_sha256": sha256_file(args.output)}
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
