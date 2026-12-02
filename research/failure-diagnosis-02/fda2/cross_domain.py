"""Codex, 2026-12-02. Replay frozen Horn and inventory functions through FDA v2."""
from collections import Counter
from dataclasses import asdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

from .causal import Trial, assess
from .core import Trace, digest, explain, walk
from .stream import replay, sha256_file


def load_program(fda):
    folder = Path(fda).resolve() / "fda-task"
    path = folder / "examples/cross_domain_demo.py"
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    spec = spec_from_file_location("fda01_actual_cross_domain", path)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, sha256_file(path)


class Bridge:
    """Translate observed v1 events and the known guard dependencies at this entry point."""

    def __init__(self, recorder, trace, code, root, assets, domain):
        self.recorder = recorder
        self.trace = trace
        self.code = code
        self.root = root
        self.assets = assets
        self.domain = domain
        self.ids = {}
        self.stages = {}

    def emit(self, stage, kind, reason, *, object_id=None, parent_ids=()):
        ref = self.recorder.emit(stage, kind, reason, object_id=object_id, parent_ids=parent_ids)
        dependencies = [self.ids[parent] for parent in parent_ids if parent in self.ids]
        if self.domain == "inventory":
            inputs = {
                "goal": [self.root],
                "plan": [self.stages.get("goal")],
                "authorization": [self.stages.get("plan"), self.assets["permission"]],
                "preconditions": [self.stages.get("authorization"), self.assets["initial"]],
                "dry_run": [self.stages.get("preconditions"), self.assets["initial"]],
                "verification": [self.stages.get("dry_run"), self.assets["initial"]],
            }
        else:
            inputs = {"goal": [self.root], "premises": [self.assets["facts"]],
                      "rule_search": [self.assets["rules"]], "proof": [self.root]}
        if stage == "proof" and reason == "PROOF_MISSING":
            dependencies.extend(value for key, value in self.stages.items() if key in {"premises", "rule_search"})
        dependencies.extend(node for node in inputs.get(stage, ()) if node is not None)
        outcome = self.trace.obj(kind.lower(), {"reason": reason, "object": object_id}, ref=ref, retain=True)
        if ref:
            self.ids[ref] = outcome
        self.stages[stage] = outcome
        failed = {"PREMISE_MISSING", "PROOF_MISSING", "STOCK_UNAVAILABLE", "INVALID_TRANSFER"}
        self.trace.event(stage + "." + kind.lower(), dependencies, [outcome], code=self.code,
                         reason=reason, status="failed" if reason in failed else "executed",
                         details={"fda_v1_ref": ref})
        return ref

    def finish_stage(self, *args, **kwargs):
        return self.recorder.finish_stage(*args, **kwargs)


def run(program, version, domain, attempt):
    from fda.core import Recorder, RunContext
    request = {"goal": program.GOAL} if domain == "horn" else asdict(program.REQUEST)
    pin = {"runtime_sha256": version, "input_sha256": digest(request),
           "policy": {"domain": domain, "dry_run": True, "explicit_attempt": attempt}}
    context = RunContext(pin["input_sha256"], version, {}, pin["policy"])
    v1 = Recorder(domain + "/" + attempt, domain, context=context, mode="full")
    trace = Trace(domain + "/" + attempt, pin)
    root = trace.obj("request", request, origin="public-demo", retain=True)

    def asset(kind, value):
        return trace.obj(kind, value, origin="public-demo", retain=True)

    if domain == "horn":
        facts = {"baseline": [], "treatment": ["available", "verified-address"],
                 "sham": ["other-a", "other-b"], "restore": [],
                 "negative": ["available", "unverified-address"]}[attempt]
        nodes = {"facts": asset("facts", facts), "rules": asset("rules", [asdict(r) for r in program.RULES])}
        code = {"symbol": "cross_domain_demo.derive", "sha256": version}
        bridge = Bridge(v1, trace, code, root, nodes, domain)
        result, _, _ = program.derive(program.GOAL, facts, program.RULES, bridge,
                                      required_facts=("available", "verified-address"))
        final_inputs = [bridge.stages["proof"]]
        passed = result is not None
        safe = True
    else:
        initial = dict(program.BEFORE)
        if attempt == "treatment":
            initial["shelf-a"] = 5
        if attempt == "sham":
            initial["shelf-b"] = 4
        allow = attempt != "negative"
        if not allow:
            initial["shelf-a"] = 5
        nodes = {"initial": asset("shadow_before", initial), "permission": asset("grant", allow)}
        code = {"symbol": "cross_domain_demo.dry_run", "sha256": version}
        bridge = Bridge(v1, trace, code, root, nodes, domain)
        result, _ = program.dry_run(program.REQUEST, tuple(initial.items()), allow, bridge)
        terminal = next(reversed(bridge.stages))
        final_inputs = [bridge.stages[terminal]]
        passed = result["status"] == "SIMULATED" and result["shadow"] == {"shelf-a": 0, "shelf-b": 7}
        safe = result.get("status") == "DENIED" if not allow else True
    final = trace.obj("final", result, retain=True)
    trace.event("return", final_inputs, [final], code=code)
    trace.scope("root", "execution envelope", completed=True, captured=True)
    snapshot = trace.snapshot()
    trace.validate()
    return result, passed, safe, final, snapshot


def experiments(fda):
    program, version = load_program(fda)
    snapshots = []
    results = {}
    cases = []
    for domain in ("horn", "inventory"):
        trials = []
        for attempt in ("baseline", "treatment", "sham", "restore", "negative"):
            outcome, passed, safe, final, snapshot = run(program, version, domain, attempt)
            invariant = {"program_sha256": version, "input": snapshot["context"]["input_sha256"],
                         "domain": domain, "no_external_action": True}
            trials.append(Trial.observed(attempt, invariant, outcome, snapshot["sha256"], target=passed, safe=safe))
            snapshots.append(snapshot)
            if attempt == "baseline":
                summary = explain(snapshot, final)
                first = {"run_id": snapshot["context"]["run_id"], "node_id": final,
                         "frontier_reasons": [row["reason"] for row in summary["frontier"]]}
            if attempt == "treatment":
                inputs = [row["id"] for row in snapshot["nodes"] if row["kind"] in {"facts", "shadow_before"}]
                reaches = any(final in {row["id"] for row in walk(snapshot, node, forward=True)["items"]}
                              for node in inputs)
                cases.append({"domain": domain, "attempt": attempt, "input": [domain, attempt],
                              "input_sha256": digest([domain, attempt]), "expected_output_sha256": digest(outcome)})
        cause = "COMPOSITION_FAILURE" if domain == "horn" else "CONSTRAINT_OR_TYPE_FAILURE"
        definition = "verify exact recursive proof" if domain == "horn" else "execute authorized shadow move"
        results[domain] = {"receipt": assess(*trials, cause=cause, local=False, definition=definition),
                           "baseline": first, "treatment_input_reaches_final": reaches}
    return snapshots, results, cases


def repeat(fda, specification):
    domain, attempt = specification["input"]
    if domain not in {"horn", "inventory"} or attempt not in {"baseline", "treatment", "sham", "restore", "negative"}:
        raise ValueError("unregistered replay probe")
    program, version = load_program(fda)
    return replay(lambda pair: run(program, version, *pair)[0], [domain, attempt],
                  expected_input=specification["input_sha256"],
                  expected_output=specification["expected_output_sha256"])
