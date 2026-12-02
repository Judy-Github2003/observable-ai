"""Codex, 2026-12-02. Bound structural reachability using actual frozen frame types."""
from argparse import ArgumentParser
import json
from pathlib import Path
from types import SimpleNamespace

from run_opportunities import inherited
from fda3.finite import Constructor, closure
from fda3.opportunities import Ledger, Scope, digest


def run(build, baseline, report):
    old = inherited(baseline)
    args = SimpleNamespace(build_root=build, arm="E3", **{key: None for key in (
        "sl02_app", "fda", "release_manifest", "weights", "source", "overlay", "context_overlay", "source_overlay"
    )})
    frozen, assets, manifest = old.pins(args)
    from sl02.runtime import open_engine, deny_network
    no_network = deny_network()
    options = {key: getattr(args, key) for key in ("source", "overlay", "context_overlay", "source_overlay")}
    original = old.read_json(args.weights)
    options.update({k: original[k] for k in ("event_weights", "role_weights", "root_weights")})
    with open_engine(frozen, arm="ABCD", **options) as engine:
        from scvc02.engine import entity, operator
        from scvc02.scope import CONTRACTS
        nominal = {name: entity(raw, typ) for name, raw, typ in (
            ("a", "馆员", "person"), ("b", "教师", "person"), ("obj", "书", "book")
        )}
        contract = engine.frame_contract("buy")
        actual_roles = [role for role in contract.roles if not role.optional]
        if len(actual_roles) != 2 or not all(role.accepts(nominal[name]) for role, name in zip(actual_roles, ("a", "obj"))):
            raise RuntimeError("frozen BUY constructor shape differs")
        if "conditional" not in {item.operator for item in CONTRACTS}:
            raise RuntimeError("frozen clause contract is unavailable")
        symbols = [(("a",), "P"), (("b",), "P"), (("obj",), "B")]
        catalog = (Constructor("buy", ("P", "B"), "E"), Constructor("conditional", ("E", "E"), "S"))
        first = ("buy", ("a",), ("obj",))
        second = ("buy", ("b",), ("obj",))
        joined = ("conditional", first, second)
        samples = {
            "typed_frame": closure(first, symbols, catalog, depth=2, budget=100),
            "conditional": closure(joined, symbols, catalog, depth=2, budget=100),
            "bounded": closure(joined, symbols, catalog, depth=2, budget=1),
            "closed_missing_operator": closure(("inverted_counterfactual", first, second), symbols, catalog, depth=2, budget=100),
            "closed_wrong_role_types": closure(("buy", ("obj",), ("a",)), symbols, catalog, depth=2, budget=100),
            "disputed": closure(joined, symbols, catalog, depth=2, budget=100, comparable=False),
            "undeclared": closure(joined, symbols, catalog, depth=2, budget=100, declared=False),
        }
        def make(expr):
            if expr[0] == "buy":
                return {"kind": "event", "predicate": "buy", "roles": {
                    role.name: nominal[term[0]] for role, term in zip(actual_roles, expr[1:])}}
            return operator("conditional", *(make(term) for term in expr[1:]))
        for name in ("typed_frame", "conditional"):
            graph = make(samples[name]["target"])
            validated = engine.validator.validate(graph, tuple(contract.evidence))
            samples[name]["independent_e3_validation"] = {"valid": validated.valid, "complete": validated.complete,
                                                          "issues": [issue.code for issue in validated.issues]}
        registered = [op.name for op in catalog]
        graph = Ledger("closed-constructor-catalog")
        graph.record("finite_declared_operator", Scope("closed/depth2", declared=True, exhaustive=True,
                     capture_complete=True, engine_exhausted=True, reference_comparable=True, budget=100),
                     "OPERATION_UNAVAILABLE", "NOT_IN_OPERATION_REGISTRY", [digest(registered)],
                     subject=digest("inverted_counterfactual"),
                     details={"closed_registry": registered})
    ret = {"status": "PASS_WITH_SCOPE", "real_frame_accepts_contract": True, "assets": assets,
           "runtime": manifest["candidate_commit"], "samples": samples, "registry_only_unavailability": graph.records,
           "scope": "Two E3-backed constructors, three synthetic named constants, depth at most two. This is an independent finite structural generator, not a claim about Mandarin natural reachability.",
           "socket_attempts": dict(no_network)}
    report.write_bytes((json.dumps(ret, indent=2, ensure_ascii=False) + "\n").encode())
    print(json.dumps({key: val["status"] for key, val in samples.items()}))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for item in ("build", "baseline", "report"):
        p.add_argument("--" + item, type=Path, required=True)
    a = p.parse_args()
    run(a.build, a.baseline, a.report)
