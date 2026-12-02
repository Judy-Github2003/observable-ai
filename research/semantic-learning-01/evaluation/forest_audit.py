"""Codex, 2026-12-02. Run EBP against real SS02 role search without supplying gold to the parser."""
from argparse import ArgumentParser
from collections import Counter
from contextvars import ContextVar
from dataclasses import replace
from hashlib import sha256, file_digest
from itertools import product, zip_longest
import json
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve()
for module in ("semantic-conversion-02", "semantic-solver-01", "semantic-solver-02", "semantic-learning-01"):
    sys.path.insert(0, str(HERE.parents[2] / module))

from scvc02.engine import canonical
from solver02.construction import ConstructionAnalysis, ConstructionRecoveryAnalysis
from solver02.engine import GradedEngine
from solver02.search import lexical_grade, role_grade
from sl01.features import role_features
from sl01.packed import enumerate_small, numerical
from sl01.role_forest import compile_role_forest, UnfactorableRoleForest


REQUEST = ContextVar("ebp_role_capture", default=None)


def digest(path):
    with Path(path).open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def records(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def write_line(stream, item):
    stream.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")


def assign_identity(row):
    return sha256(canonical(row).encode()).hexdigest()[:24]


class AuditMixin:
    def _solve_roles(self, frame, domains, construction, polarity, anchor):
        # Exercise the inherited real solver before recording an independent
        # copy of its finite structural inputs. Its return value is unchanged.
        answer = super()._solve_roles(frame, domains, construction, polarity, anchor)
        dest = REQUEST.get()
        if dest is None or not domains or "weighted-binding" in self.engine.disabled:
            return answer
        candidate_lists = {}
        for index, choices in domains.items():
            if not 0 <= index < len(frame.roles):
                return answer
            role = frame.roles[index]
            accepted = {}
            for option in choices:
                nominal = option.nominal
                if not self.role_ok(role, nominal):
                    continue
                if "soft-role" in self.engine.disabled and not role.accepts(nominal.graph):
                    continue
                _, semantic = role_grade(role, nominal.graph)
                lexical = lexical_grade(nominal)
                row = {"span": option.span, "graph": nominal.graph,
                       "sources": tuple(nominal.evidence),
                       "features": role_features(frame, role, nominal.graph, semantic, lexical),
                       "offset": self.weights["role"] * semantic + self.weights["lexical"] * lexical}
                identity = assign_identity(row)
                accepted.setdefault(identity, dict(row, id=identity))
            candidate_lists[role.name] = tuple(accepted.values())
        if not all(candidate_lists.values()) or not any(len(c) > 1 for c in candidate_lists.values()):
            return answer
        interface = {"predicate": frame.key, "anchor": tuple(anchor), "construction": construction,
                     "polarity": tuple(polarity)}
        layout_id = assign_identity({"interface": interface, "domains": candidate_lists})
        # Capture scope is deliberately bounded. Rank audit material by
        # branching and arity, never by an oracle or a downstream answer.
        if layout_id not in dest["seen"]:
            dest["seen"].add(layout_id)
            dest["count"] += 1
            priority = (len(candidate_lists), sum(len(d) for d in candidate_lists.values()))
            item = {"layout_id": layout_id, "interface": interface, "domains": candidate_lists,
                    "route": self.route, "lane": self.lane, "returned_assignments": len(answer)}
            dest["rows"].append((priority, item))
            dest["rows"].sort(key=lambda pair: pair[0], reverse=True)
            del dest["rows"][dest["layout_cap"]:]
        return answer


class AuditAnalysis(AuditMixin, ConstructionAnalysis):
    pass


class AuditRecovery(AuditMixin, ConstructionRecoveryAnalysis):
    pass


def capture(args):
    # Only the supplied development input files are opened in this process.
    supplied = {"socket.": 0}

    def deny(event, _):
        if event.startswith("socket."):
            supplied["socket."] += 1
            raise RuntimeError("network denied during role audit capture")

    sys.addaudithook(deny)
    engine = GradedEngine(args.source, overlay=args.overlay, context_overlay=args.context_overlay, mode="hybrid")
    engine.analysis_type = AuditAnalysis
    engine.recovery_type = AuditRecovery
    total = eligible = 0
    latency = 0.
    seen_ids = set()
    seen_surfaces = set()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            sources = [records(path) for path in args.prompts]
            for batch in zip_longest(*sources):
                for item in batch:
                    if item is None:
                        continue
                    turns = item.get("turns", [item.get("text")])
                    if len(turns) != 1 or not isinstance(turns[0], str):
                        continue
                    key = canonical("".join(turns[0].split()).rstrip("。！？?!"))
                    if key in seen_surfaces or item["id"] in seen_ids:
                        continue
                    seen_surfaces.add(key)
                    seen_ids.add(item["id"])
                    captured = {"rows": [], "seen": set(), "count": 0, "layout_cap": args.layout_cap}
                    token = REQUEST.set(captured)
                    start = perf_counter()
                    try:
                        result = engine.parse(turns[0], "b", args.budget)
                    finally:
                        REQUEST.reset(token)
                    duration = perf_counter() - start
                    latency += duration
                    total += 1
                    eligible += bool(captured["rows"])
                    write_line(stream, {"id": item["id"], "group": item.get("group"), "seconds": duration,
                                        "scope_search_limited": result["decision"]["search_limited"],
                                        "domain_count": captured["count"],
                                        "layouts": [row for _, row in captured["rows"]]})
                    if total >= args.max_inputs or eligible >= args.min_eligible:
                        break
                if total >= args.max_inputs or eligible >= args.min_eligible:
                    break
    finally:
        if engine.sources:
            engine.sources.close()
    result = {"parsed_inputs": total, "observed_multichoice_inputs": eligible,
              "parse_seconds": latency, "beam": 16, "route": "b", "budget": args.budget,
              "layout_cap": args.layout_cap, "socket_events": supplied["socket."],
              "prompt_sha256": [digest(p) for p in args.prompts],
              "capture_sha256": digest(args.output)}
    args.output.with_suffix(".run.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


def matching_reference_events(root, predicate):
    if not isinstance(root, dict):
        return
    if root.get("predicate") == predicate:
        yield root.get("roles", {})
    for child in root.get("args", ()):
        yield from matching_reference_events(child, predicate)


def offline_labels(case, layout):
    if case is None:
        return {}
    ref = case["reference"].get("graph")
    matches = tuple(matching_reference_events(ref, layout["interface"]["predicate"]))
    # Do not infer which nested identical predicate a local anchor means.
    # Only an unambiguous projected occurrence and role value can supervise.
    if len(matches) != 1:
        return {}
    gold = matches[0]
    labels = {}
    for role, choices in layout["domains"].items():
        target = gold.get(role)
        if isinstance(target, dict):
            target = target.get("name")
        if isinstance(target, str):
            accepted = [row["id"] for row in choices if row["graph"].get("name") == target]
            if accepted:
                labels[role] = accepted
    return labels


def weights_for(compiled):
    keys = {key for edges in compiled.forest.values() for edge in edges for key, _ in edge.features
            if not key.startswith("@")}
    return {key: (int(sha256(key.encode()).hexdigest()[:4],16) / 65535 - .5) * .4 for key in keys}


def independent_assignments(domains):
    """Count directly from the witnessed choices, without compiled nodes."""
    count_assignments = 0
    for assignment in product(*domains.values()):
        spans = [tuple(row["span"]) for row in assignment if row["span"] is not None]
        if any(a >= b for a,b in spans):
            continue
        positions = sorted(spans)
        if any(right[0] < left[1] for left,right in zip(positions, positions[1:])):
            continue
        count_assignments += 1
    return count_assignments


def edge_numerical(compiled, weights, identity, objective):
    """Perturb one actual edge's local log score and keep its factor data fixed."""
    parameter = "@audit:edge-score"
    adjusted = {}
    for node, edges in compiled.forest.items():
        adjusted[node] = tuple(
            replace(edge, features=(*edge.features, (parameter,1.))) if edge.id == identity else edge
            for edge in edges
        )
    return numerical(adjusted,compiled.root,compiled.score_weights(weights),parameter,objective=objective)


def peak_rss_bytes():
    if sys.platform == "win32":
        import ctypes as c
        from ctypes import wintypes as w

        class Info(c.Structure):
            _fields_ = [("cb",w.DWORD),("faults",w.DWORD),*[(field,c.c_size_t) for field in
                ("peak","working","quota_peak","quota","np_peak","np","pagefile","pagefile_peak")]]

        process = c.WinDLL("kernel32").GetCurrentProcess
        process.restype = w.HANDLE
        metrics = c.WinDLL("psapi").GetProcessMemoryInfo
        metrics.argtypes = (w.HANDLE,c.POINTER(Info),w.DWORD)
        data = Info()
        data.cb = c.sizeof(data)
        return data.peak if metrics(process(),c.byref(data),data.cb) else None
    from resource import getrusage, RUSAGE_SELF
    units = 1 if sys.platform == "darwin" else 1024
    return getrusage(RUSAGE_SELF).ru_maxrss * units


def audit(args):
    references = {}
    for file in args.references:
        for case in records(file):
            if case.get("split","dev") not in {"dev","main_dev","development"}:
                raise ValueError("role audit only accepts registered development reference")
            references[case["id"]] = case
    counters = Counter()
    failure = Counter()
    errors = Counter()
    peak = Counter()
    timing = Counter()
    group = Counter()
    signed_samples = []
    cases_by_mode = Counter()
    audit_started = perf_counter()
    for captured in records(args.capture):
        counters["parsed_inputs"] += 1
        nonenumerative = 0.
        evaluated = checked = False
        paired = [(layout,offline_labels(references.get(captured["id"]),layout))
                  for layout in captured["layouts"]]
        paired.sort(key=lambda item: not bool(item[1]))
        for layout, labels in paired:
            started = perf_counter()
            try:
                compiled = compile_role_forest(layout["domains"],labels=labels,**layout["interface"])
            except UnfactorableRoleForest as error:
                failure[str(error)] += 1
                continue
            weights = weights_for(compiled)
            outcome = compiled.evaluate(weights,objective="partition")
            nonenumerative += perf_counter()-started
            counters.update(compiled_layouts=1, states=outcome["nodes"], edges=outcome["forward_edges"],
                            derivations=compiled.counts["derivations"], parameter_accesses=len(outcome["gradient"]))
            peak["states"] = max(peak["states"],outcome["nodes"])
            peak["edges"] = max(peak["edges"],outcome["forward_edges"])
            peak["assignments"] = max(peak["assignments"],compiled.counts["derivations"])
            evaluated = True
            if len(weights) > 0:
                cases_by_mode["score_gradients"] += 1
            if checked or compiled.counts["derivations"] > 4096:
                continue
            if counters["numerical_inputs"] >= args.checks and (not labels or counters["labelled_inputs"] >= 100):
                continue
            # Check one real input per case. When observed local labels allow a
            # nonzero risk gradient, additionally test its exact chain rule.
            full_weights = compiled.score_weights(weights)
            exhaustive = enumerate_small(compiled.forest,compiled.root,full_weights,limit=4096)
            assert exhaustive["derivations"] == compiled.counts["derivations"]
            assert exhaustive["derivations"] == independent_assignments(layout["domains"])
            errors["partition_absolute"] = max(errors["partition_absolute"],abs(exhaustive["log_z"]-outcome["log_z"]))
            if not weights:
                continue
            key = max(weights,key=lambda k:abs(outcome["gradient"].get(k,0.)))
            numeric = numerical(compiled.forest,compiled.root,full_weights,key,objective="partition")
            errors["partition_gradient_absolute"] = max(errors["partition_gradient_absolute"],
                                                         abs(numeric-outcome["gradient"][key]))
            genuine = [identity for identity, premise in compiled.premises.items() if premise[0] is not None]
            if genuine:
                identity = max(genuine,key=lambda name: abs(outcome["edge_gradient"].get(name,0.)))
                numeric = edge_numerical(compiled,weights,identity,"partition")
                errors["partition_edge_adjoint_absolute"] = max(errors["partition_edge_adjoint_absolute"],
                    abs(numeric-outcome["edge_gradient"].get(identity,0.)))
            if labels:
                risk = compiled.evaluate(weights)
                enumerated = exhaustive["gradient"]
                error = max((abs(g-enumerated.get(k,0.)) for k,g in risk["gradient"].items()),default=0.)
                errors["risk_gradient_absolute"] = max(errors["risk_gradient_absolute"],error)
                errors["risk_absolute"] = max(errors["risk_absolute"],abs(risk["risk"]-exhaustive["risk"]))
                key = max(weights,key=lambda k:abs(risk["gradient"].get(k,0.)))
                numeric = numerical(compiled.forest,compiled.root,full_weights,key)
                errors["risk_numerical_absolute"] = max(errors["risk_numerical_absolute"],abs(numeric-risk["gradient"][key]))
                if genuine:
                    identity = max(genuine,key=lambda name: abs(risk["edge_gradient"].get(name,0.)))
                    numeric = edge_numerical(compiled,weights,identity,"risk")
                    errors["risk_edge_adjoint_absolute"] = max(errors["risk_edge_adjoint_absolute"],
                        abs(numeric-risk["edge_gradient"].get(identity,0.)))
                nll = compiled.evaluate_nll(weights)
                counters["labelled_inputs"] += 1
                counters["positive_feasible_labelled"] += nll["status"] == "OK"
                counters["labelled_roles"] += len(labels)
                counters["nonzero_risk_gradient_inputs"] += abs(risk["gradient"][key])>1e-10
                if nll["status"] == "OK" and len(signed_samples)<16:
                    signed_samples.append({"input_id_sha256":sha256(captured["id"].encode()).hexdigest(),
                                           "derivations":compiled.counts["derivations"],
                                           "checked_edge_adjoints":len(risk["edge_gradient"]),
                                           "observed_roles":len(labels),"loss":nll["loss"],
                                           "risk":risk["risk"]})
            counters["numerical_inputs"] += 1
            checked = True
            group[captured.get("group") or "development"] += 1
        if evaluated:
            counters["compiled_inputs"] += 1
            timing["nonenumerative_compile_and_reverse_seconds"] += nonenumerative
    counters["inputs_without_eligible_layout"] = counters["parsed_inputs"]-counters["compiled_inputs"]
    result = {"scope":"real SS02 anchored role-domain AND/OR; finite pre-assignment pruning",
              "distribution":"explicit derivations; role/span/lexeme evidence remains distinct",
              "counts":dict(counters),"layout_rejections":dict(failure),"checks_by_group":dict(group),
              "max_absolute_errors":dict(errors),"peak_per_layout":dict(peak),
              "weighted_layouts":dict(cases_by_mode),"seconds":dict(timing),
              "wall_seconds":perf_counter()-audit_started,"labelled_samples":signed_samples,
              "peak_audit_working_set_bytes":peak_rss_bytes(),
              "asset_bindings":{"capture":digest(args.capture),"development_reference":[digest(p) for p in args.references]},
              "capture_receipt":json.loads(args.capture.with_suffix(".run.json").read_bytes()),
              "limitations":["Actual lexical lookup and higher clauses may already prune.",
                             "Global coreference, reference cycles, inter-clause scope, and non-additive graph loss are excluded.",
                             "Labels supervise exact projected role names only when one reference occurrence is unambiguous.",
                             "Within each captured case, supervision-bearing layouts were preferred for numerical checks.",
                             "Finite-difference checks do not differentiate discrete beam choices.",
                             "Compilation and reverse timing excludes exhaustive and finite-difference checks.",
                             "Elapsed time includes JSON decode and development joins in wall_seconds."]}
    if any(error > 1e-6 for error in errors.values()):
        raise ValueError("A numerical control disagrees beyond 1e-6")
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({key:result[key] for key in ("counts","max_absolute_errors","wall_seconds")},indent=2))


def main():
    cli = ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode",required=True)
    emit = sub.add_parser("capture")
    emit.add_argument("--prompts",nargs="+",type=Path,required=True)
    emit.add_argument("--output",type=Path,required=True)
    emit.add_argument("--source",type=Path)
    emit.add_argument("--overlay",type=Path)
    emit.add_argument("--context-overlay",type=Path)
    emit.add_argument("--budget",type=int,default=512)
    emit.add_argument("--layout-cap",type=int,default=5)
    emit.add_argument("--min-eligible",type=int,default=1050)
    emit.add_argument("--max-inputs",type=int,default=4004)
    check = sub.add_parser("audit")
    check.add_argument("--capture",type=Path,required=True)
    check.add_argument("--references",nargs="+",type=Path,required=True)
    check.add_argument("--report",type=Path,required=True)
    check.add_argument("--checks",type=int,default=180)
    args = cli.parse_args()
    (capture if args.mode=="capture" else audit)(args)


if __name__ == "__main__":
    main()
