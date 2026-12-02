"""Codex, 2026-12-03. Run a read-only E3 diagnostic on supplied typed premises."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
from pathlib import Path
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stcn.io import E3, TASK, digest, line, local_assets, read, rows, save, sha


SCOPE = "CONDITIONAL_E3_FROM_SUPPLIED_PREMISES"
NOMINAL_BUDGET = 384
QUERY_BUDGET = 2048
UNKNOWN_TYPES = frozenset({None, "unknown", "entity", "any"})
FRAME_MAP = {"location": ("located", {}), "put": ("place", {"destination": "location"}),
             "have": ("possess", {"owner": "holder"})}


class Unsupported(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class Projection:
    """Resolve surfaces using frozen nominal domains, then require a unique graph."""

    def __init__(self, engine):
        self.engine = engine

    @lru_cache(maxsize=1024)
    def nominals(self, surface):
        # Use the real E3 lexical/nominal route rather than assigning each name
        # the target slot's type. Inferred indefinite names are excluded.
        work = self.engine.analysis_type(self.engine, surface, "b", NOMINAL_BUDGET, {}, False)
        result = work.nominal(0, len(surface))
        return tuple(n for n in result if n.certain and n.evidence
                     and n.graph.get("kind") == "entity"
                     and n.graph.get("type") not in UNKNOWN_TYPES
                     and n.graph.get("name") == surface)

    def nominal(self, surface, role):
        if not isinstance(surface, str) or not surface or len(surface) > 42:
            raise Unsupported("INVALID_OR_NESTED_ROLE_VALUE")
        domain = self.nominals(surface)
        if not domain:
            raise Unsupported("NO_CERTAIN_FROZEN_NOMINAL")
        # The supplied projection carries a descriptor but no Class sense ID.
        # Source-specific sense IDs may have the same complete typed structure.
        # Conflicting types and other graph fields remain distinct.
        allowed = [item for item in domain if role.accepts(item.graph)]
        if not allowed:
            raise Unsupported("FROZEN_NOMINAL_ROLE_TYPE_CONFLICT")
        structures = {digest({name: value for name, value in item.graph.items() if name != "sense"})
                      for item in allowed}
        if len(structures) != 1:
            raise Unsupported("AMBIGUOUS_FROZEN_NOMINAL_DOMAIN")
        item = max(allowed, key=lambda candidate: (candidate.score, digest(candidate.graph)))
        return item.graph, item.evidence

    def event(self, projection):
        from scvc02.engine import operator

        if not isinstance(projection, dict) or "operator" in projection:
            raise Unsupported("COMPOSED_PREMISE_REQUIRES_UNAVAILABLE_INJECTION")
        if set(projection) != {"predicate", "roles"} or not isinstance(projection["roles"], dict):
            raise Unsupported("E_PROJECTION_SHAPE")
        declared = projection["predicate"]
        key, aliases = FRAME_MAP.get(declared, (declared, {}))
        frame = self.engine.frame_contract(key)
        if frame is None or not frame.evidence:
            raise Unsupported("NO_FROZEN_FRAME")

        requested = {aliases.get(name, name): value for name, value in projection["roles"].items()}
        polarity = requested.pop("polarity", None)
        if polarity not in {None, "negative"}:
            raise Unsupported("UNAVAILABLE_POLARITY_PROJECTION")
        quantity = requested.pop("quantity", None)
        if quantity is not None and (type(quantity) is not int or quantity < 0 or "theme" not in requested):
            raise Unsupported("UNLICENSED_QUANTITY_PROJECTION")
        roles = {role.name: role for role in frame.roles}
        if set(requested) - roles.keys():
            raise Unsupported("ROLE_OUTSIDE_FROZEN_FRAME")
        if any(not role.optional and role.name not in requested for role in frame.roles):
            raise Unsupported("REQUIRED_FROZEN_ROLE_OMITTED")
        bound = {}
        evidence = set(frame.evidence)
        for name, value in requested.items():
            graph, references = self.nominal(value, roles[name])
            bound[name] = {**graph, "quantity": quantity} if name == "theme" and quantity is not None else graph
            evidence.update(references)
        if frame.binding_issue(bound):
            raise Unsupported("FROZEN_FRAME_BINDING_ERROR")
        graph = {"kind": "event", "predicate": frame.key, "roles": bound, "aspect": None}
        if polarity == "negative":
            graph = operator("not_actual", graph)
            evidence.add("T:unary-scope:not_actual")
        check = self.engine.validator.validate(graph, sorted(evidence), construction="E-supplied-premise")
        if not check.complete:
            raise Unsupported("FROZEN_VALIDATOR_INCOMPLETE")
        return graph, sorted(evidence)


def run_case(record, engine, project):
    from adapters.dialogue import capture_turn
    from scvc02.realization import realize_detailed

    if set(record) != {"id", "arm", "question", "semantic"} or record["arm"] != "E":
        raise ValueError("E accepts only ID, question and a supplied semantic projection")
    question, document = record["question"], record["semantic"]
    if not isinstance(question, str) or not question.strip() or not isinstance(document, dict):
        raise ValueError("Invalid supplied E question/projection")
    if set(document) != {"operator", "children"} or document["operator"] != "sequence":
        raise ValueError("E input must supply an ordered premise list")
    premises = document["children"]
    if not isinstance(premises, list) or not premises:
        raise ValueError("Premise list must be populated")

    typed = []
    parts = []
    for premise in premises:
        try:
            graph, refs = project.event(premise)
        except Unsupported as exc:
            parts.append({"typed": False, "reason": exc.code})
            continue
        realized = realize_detailed(graph)
        parts.append({"typed": True, "realized": bool(realized.text), "realizer_reason": realized.reason,
                      "graph_sha256": digest(graph), "reference_sha256": digest(refs)})
        if realized.text:
            typed.append((graph, realized.text))
    result = {"id": record["id"], "parts": parts, "answer": None, "scope": SCOPE}
    if len(typed) != len(premises):
        return result | {"status": "UNKNOWN_UNPROJECTABLE_PREMISE"}

    session = engine.session("b", QUERY_BUDGET)
    captures = []
    for graph, text in typed:
        result_turn = capture_turn(session, text, card={"kind": "premise", "graph": graph}, mode="full")
        state = result_turn["outcome"]["state"]
        if state["verified_world_write"] or state["external_action"]:
            raise RuntimeError("E diagnostics must remain inside the ephemeral research session")
        graph_hash = digest(graph)
        injected = {row["id"] for row in result_turn["counts"]["admitted"]
                    if digest(row["graph"]) == graph_hash and row["id"].startswith("fda:")}
        node = graph["args"][0] if graph["kind"] == "operator" else graph
        applied = any(path["outcome"] == "APPLIED"
                      and set(dict(path["assertion"]["roles"])) == node["roles"].keys()
                      or path["outcome"] == "RECORDED_DENIAL"
                      and node["roles"].keys() == {"theme", "location"}
                      for trace in result_turn["outcome"]["assertion_attempts"] if trace["candidate"] in injected
                      for path in trace["asserted_paths"])
        captures.append({"injected": bool(injected), "applied": applied,
                         "world_changed": result_turn["world_before_sha256"] != result_turn["world_after_sha256"]})
    result["premise_injection"] = captures
    if not all(entry["applied"] for entry in captures):
        return result | {"status": "UNKNOWN_PREMISE_NOT_ADMITTED_OR_APPLIED"}
    query = capture_turn(session, question, mode="counters")["outcome"]
    if query["state"]["verified_world_write"] or query["state"]["external_action"]:
        raise RuntimeError("E query must remain inside the ephemeral research session")
    return result | {"status": query["question"]["status"], "answer": query["answer"],
                     "query_hypotheses": len(query["question"]["hypotheses"]),
                     "query_mutated_state": query["state"]["revision_before"] != query["state"]["revision_after"]}


def predict(args):
    from stcn.runtime import open_runtime

    locations = local_assets(args.build.resolve(strict=True))
    with open_runtime(locations) as (engine, assets, upstream, sockets):
        from adapters import dialogue
        from scvc02 import realization

        counts = Counter()
        projector = Projection(engine)
        probe = {
            "id": "E-PUBLIC-CONTROL", "arm": "E", "question": "谁把电脑给了小李？",
            "semantic": {"operator": "sequence", "children": [{
                "predicate": "give", "roles": {"agent": "小王", "theme": "电脑", "recipient": "小李"}
            }]},
        }
        control = run_case(probe, engine, projector)
        with args.predictions.open("x", encoding="utf-8", newline="\n") as stream:
            for record in rows(args.inputs):
                result = run_case(record, engine, projector)
                counts[result["status"]] += 1
                line(stream, result)
        if sum(sockets.values()):
            raise RuntimeError("Frozen E3 diagnostic attempted network access")
        save(args.predictions.with_suffix(".receipt.json"), {
            "scope": SCOPE, "runtime_release": E3, "upstream_runtime": upstream,
            "runtime_asset_hashes": assets, "input_sha256": sha(args.inputs),
            "prediction_sha256": sha(args.predictions), "total": sum(counts.values()),
            "socket_attempts": sum(sockets.values()), "tool_sha256": sha(__file__),
            "candidate_injection": {"module": "adapters.dialogue.capture_turn", "sha256": sha(dialogue.__file__)},
            "realizer": {"module": "scvc02.realization.realize_detailed", "sha256": sha(realization.__file__)},
            "class_lookup": "E3 SL02 analysis_type.nominal with exact surface, certainty and frame checks. "
                            "Deduplicate identical descriptor graphs after excluding Class sense IDs, "
                            "then retain an actual frozen witness.",
            "public_control": {"status": control["status"], "returned_expected": control["answer"] == "小王",
                               "parts": control["parts"], "premise_injection": control.get("premise_injection")},
        })
    print(f"E3 conditional prediction complete for {sum(counts.values())} cases")


def normalize_value(value):
    return "".join(unicodedata.normalize("NFKC", str(value)).strip().split())


def grade(args):
    receipt = read(args.predictions.with_suffix(".receipt.json"))
    if sha(args.predictions) != receipt["prediction_sha256"]:
        raise ValueError("Predictions changed after conditional E inference")
    predicted = list(rows(args.predictions))
    by_id = {row["id"]: row for row in predicted}
    if len(by_id) != len(predicted) or len(predicted) != receipt["total"]:
        raise ValueError("Prediction manifest contains duplicate or missing IDs")
    reference = {ref["id"]: ref["expect"]["answer"] for ref in rows(args.references)
                 if ref["id"] in by_id and ref["positive"] and "answer" in ref["expect"]}
    if reference.keys() != by_id.keys():
        raise ValueError("Conditional E reference coverage mismatch")
    counts = Counter(row["status"] for row in predicted)
    local = [item for row in predicted for item in row["parts"]]
    typed = sum(item["typed"] for item in local)
    rendered = sum(item.get("realized", False) for item in local)
    complete = sum(all(part["typed"] for part in row["parts"]) for row in predicted)
    executed = sum(all(part["applied"] for part in row["premise_injection"])
                   for row in predicted if "premise_injection" in row)
    answered = sum(row["answer"] is not None for row in predicted)
    correct = sum(row["answer"] is not None and normalize_value(row["answer"]) == normalize_value(reference[row["id"]])
                  for row in predicted)
    receipt.update({
        "autonomous_student_credit": False, "prediction_process_read_reference": False,
        "prediction_process_os_reference_isolation": False, "grading_reference_sha256": sha(args.references),
        "query": {"correct_exact_normalized": correct, "answered": answered, "fully_typed_stories": complete,
                  "premises_applied": executed, "total": len(predicted), "terminal_status": dict(counts)},
        "projection": {"premise_units": len(local), "fully_typed_units": typed,
                       "typed_units_with_realizer_text": rendered,
                       "unsupported": dict(Counter(item["reason"] for item in local if not item["typed"])),
                       "realizer_failure_categories": dict(Counter(item["realizer_reason"].partition(":")[0]
                           for item in local if item["typed"] and not item["realized"]))},
        "limits": [
            "E supplied ordered premise projections and the natural question; the question still uses frozen inference.",
            "Each available typed premise is rendered with frozen E3 and injected for a local conversation turn. Class and frame provenance are verified first.",
            "The E reference lacks a canonical frozen graph for every premise, and generic story arithmetic and state transitions are not wired through this adapter.",
            "Realizer text coverage is measured. Text semantic fidelity and grammar are not independently rated by this tool.",
            "Full-document denominators and complete typed subset are reported independently.",
        ],
    })
    save(args.report, receipt)
    print(f"Conditional E3 exact normalized: {correct}/{len(predicted)}; applied subset {executed}; typed premises {typed}/{len(local)}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)
    worker = stages.add_parser("predict")
    grader = stages.add_parser("grade")
    for stage in (worker, grader):
        stage.add_argument("--predictions", required=True, type=Path)
    worker.add_argument("--build", required=True, type=Path)
    worker.add_argument("--inputs", required=True, type=Path)
    grader.add_argument("--references", required=True, type=Path)
    grader.add_argument("--report", type=Path, default=TASK / "evidence/DIAGNOSTIC_E.json")
    args = parser.parse_args()
    if args.stage == "predict":
        predict(args)
    else:
        grade(args)
