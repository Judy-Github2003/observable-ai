"""Codex, 2026-12-02. Label-free candidate capture and separate score command."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from json import dumps, loads
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "semantic-conversion-02"))


def read(path):
    with path.open(encoding="utf-8-sig") as handle:
        return [loads(line) for line in handle if line.strip()]


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def json_line(row):
    return dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def run(options):
    blocked = Counter()

    def deny(event, _):
        if event.startswith("socket."):
            blocked[event] += 1
            raise RuntimeError(f"Network disabled for research replay: {event}")

    sys.addaudithook(deny)
    from scvc02.engine import Engine
    from solver01.engine import SolverEngine
    from scvc02.realization import realize
    settings = dict(source_path=options.source, overlay=options.overlay,
                    context_overlay=options.context_overlay, disabled=tuple(options.disable))
    if options.mode == "baseline":
        engine = Engine(**settings)
    else:
        engine = SolverEngine(**settings, stage=("proof" if options.mode == "shadow" else options.mode),
                              shadow=options.mode == "shadow")
    totals = Counter()
    started = perf_counter()
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open("x", encoding="utf-8", newline="\n") as output:
        for case in read(options.input):
            turns = []
            session = engine.session(options.route, options.budget)
            for text in case["turns"]:
                tick = perf_counter()
                if len(case["turns"]) == 1:
                    result = engine.parse(text, options.route, options.budget,
                                          trace=options.full_trace, diagnostic=True)
                else:
                    result = session.turn(text, trace=options.full_trace)
                trace = result["trace"]
                prepared = [branch for branch in trace.get("branches", ()) if "root_before_beam" in branch]
                rows = trace.get("pre_display", result["candidates"])
                entry = {"status": result["status"], "graph": result["graph"],
                         "candidates": [row["graph"] for row in result["candidates"]],
                         "retained": [row["graph"] for row in rows],
                         "generated": [item["graph"] for branch in prepared
                                       for item in branch["root_before_beam"]],
                         "input_length": len(text),
                         "coverage": trace.get("coverage"), "budget_exhausted": trace.get("budget_exhausted"),
                         "solver_reason": trace.get("solver_reason"), "state": result.get("state"),
                         "answer": result.get("answer"), "forest": trace.get("forest"),
                         "work": trace.get("used", 0),
                         "constraint_totals": [x.get("csp") for x in trace.get("branches", ()) if x.get("csp")],
                         "top_validation": (trace.get("validations") or [None])[0],
                         "elapsed_ms": (perf_counter() - tick) * 1000}
                if options.full_trace:
                    entry["trace"] = trace
                    entry["rows"] = rows
                if result["graph"] is not None:
                    try:
                        entry["realized"] = realize(result["graph"])
                    except (ValueError, IndexError, TypeError, KeyError):
                        totals["realization_error"] += 1
                totals[result["status"]] += 1
                turns.append(entry)
            output.write(json_line({"id": case["id"], "turns": turns}) + "\n")
    if engine.sources:
        engine.sources.close()
    resources = None
    try:
        from resource import getrusage, RUSAGE_SELF
        resources = getrusage(RUSAGE_SELF).ru_maxrss
    except ImportError:
        pass
    receipt = {"mode": options.mode, "route": options.route, "disabled": options.disable,
               "statuses": totals, "input_sha256": digest(options.input),
               "answers_sha256": digest(options.output), "blocked_socket_events": blocked,
               "elapsed_seconds": perf_counter() - started, "maxrss_host_units": resources}
    options.output.with_suffix(".run.json").write_text(json_line(receipt) + "\n", encoding="utf-8")


def score(options):
    sys.path.insert(0, str(HERE.parents[2] / "semantic-conversion-01" / "benchmark"))
    from score import full
    from score import normalize_operator

    def matches(expected, actual):
        if not isinstance(actual, dict):
            return False
        if "operator" in expected:
            children = actual.get("args", [])
            return (normalize_operator(expected["operator"]) == normalize_operator(actual.get("operator"))
                    and len(children) == len(expected["args"])
                    and all(matches(a, b) for a, b in zip(expected["args"], children)))
        if "name" in expected and "predicate" not in expected:
            return expected["name"] == actual.get("name")
        return full(expected, actual)
    gold = {case["id"]: case for case in read(options.reference)}
    answers = read(options.answers)
    if len(gold) != len(answers) or set(gold) != {row["id"] for row in answers}:
        raise ValueError("prediction/reference membership differs")
    groups = {}
    cases = []
    durations = []
    stage_summary = Counter()
    for case in answers:
        expected = gold[case["id"]]
        spec = expected["reference"]
        facts = spec.get("turns", [spec])
        if len(facts) != len(case["turns"]):
            raise ValueError("prediction/reference turn counts differ")
        totals = groups.setdefault(expected["group"], Counter())
        for index, (target, actual) in enumerate(zip(facts, case["turns"])):
            status = actual["status"]
            durations.append(actual["elapsed_ms"])
            totals["units"] += 1
            totals[status] += 1
            totals["non_unknown"] += status != "UNKNOWN"
            totals["budget_exhausted"] += bool(actual["budget_exhausted"])
            totals["search_work"] += actual["work"]
            if forest := actual.get("forest"):
                for name in ("interned_nodes", "shared_nodes_reused", "alternatives", "truncated"):
                    stage_summary[name] += forest[name]
                stage_summary["forest_omissions"] += len(forest["omissions"])
            for csp in actual.get("constraint_totals", []):
                stage_summary.update(csp)
            mark = target.get("status", "RESOLVED")
            if mark == "AMBIGUOUS":
                totals["ambiguity_cases"] += 1
                totals["ambiguity_correct"] += status == "AMBIGUOUS"
                want = target.get("graphs", [])
                totals["ambiguity_witnesses_complete"] += bool(want) and all(
                    any(matches(w, graph) for graph in actual["retained"]) for w in want)
            if "graph" not in target:
                if mark != "RESOLVED":
                    totals["status_control"] += 1
                    totals["status_correct"] += mark == status
                    totals["control_false_resolved"] += status == "RESOLVED"
                continue
            want = target["graph"]
            totals["reference_graphs"] += 1
            totals["generated_candidates"] += len(actual["generated"])
            totals["retained_candidates"] += len(actual["retained"])
            totals["generated_correct_candidates"] += sum(matches(want, graph) for graph in actual["generated"])
            hits = {key: any(matches(want, graph) for graph in actual[field])
                    for key, field in (("root_recall", "generated"), ("retention_recall", "retained"),
                                       ("display_topk", "candidates"))}
            totals.update(hits)
            exact = matches(want, actual["graph"])
            totals["resolved_graphs"] += status == "RESOLVED"
            totals["exact_resolved"] += status == "RESOLVED" and exact
            totals["top_graph_exact"] += exact
            totals["false_resolved"] += status == "RESOLVED" and not exact
            if status == "RESOLVED" or any(hits.values()):
                cases.append({"id": case["id"], "turn": index, "status": status, "exact": exact, **hits})
    durations.sort()
    result = {"reference_sha256": digest(options.reference), "answers_sha256": digest(options.answers),
              "by_group": groups, "work_and_retention": stage_summary, "case_items": cases,
              "latency_ms": {str(q): durations[min(len(durations) - 1, int(q * len(durations)))]
                             for q in (.5, .95, .99)}}
    options.output.write_text(dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    replay = sub.add_parser("run")
    for name in ("input", "output", "source", "overlay", "context-overlay"):
        replay.add_argument("--" + name, type=Path, required=name in ("input", "output"))
    replay.add_argument("--mode", default="proof")
    replay.add_argument("--route", choices=("a", "b", "joint"), default="b")
    replay.add_argument("--budget", type=int, default=2048)
    replay.add_argument("--disable", action="append", default=[])
    replay.add_argument("--full-trace", action="store_true")
    scorer = sub.add_parser("score")
    for name in ("reference", "answers", "output"):
        scorer.add_argument("--" + name, type=Path, required=True)
    options = cli.parse_args()
    (run if options.command == "run" else score)(options)
