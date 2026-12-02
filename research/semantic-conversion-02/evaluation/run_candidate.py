"""Codex, 2026-12-02: label-free B/A runner for fixed and candidate snapshots."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from importlib import import_module
from inspect import signature
import json
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve()
LEGACY = (HERE.parents[2] / "semantic-conversion-01" if len(HERE.parents) > 2
          else HERE.parent / "legacy")


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def records(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def parser_arguments(fn, values, required=()):
    parameters = signature(fn).parameters
    absent = set(required) - parameters.keys()
    if absent:
        raise ValueError("engine does not accept requested intervention: " + ", ".join(sorted(absent)))
    return {key: value for key, value in values.items() if key in parameters}


def prepare(options):
    sys.path.insert(0, str(options.candidate_module))
    sys.path.insert(0, str(options.legacy_module))
    sys.path.insert(0, str(options.legacy_module / "benchmark"))
    network_attempts = Counter()

    def audit(event, args):
        if event.startswith("socket."):
            network_attempts[event] += 1
            raise RuntimeError(f"network audit denied {event}")

    sys.addaudithook(audit)
    legacy = import_module("run")
    package = "scv2" if options.engine == "baseline" else "scvc02"
    construct = import_module(package + ".engine").Engine
    settings = {"source_path": options.source, "disabled": options.disable, "overlay": options.overlay}
    if options.engine == "candidate":
        settings["source_mode"] = getattr(options, "source_mode", "proposal")
        if context := getattr(options, "context_overlay", None):
            settings["context_overlay"] = context
    engine = construct(**parser_arguments(construct, settings,
                                          required={"context_overlay"} & settings.keys()))
    realize = import_module(package + ".realization").realize
    return legacy, engine, realize, network_attempts


def graph_list(entries, *, retained_only=False):
    return [item["graph"] for item in entries if isinstance(item.get("graph"), dict)
            and (not retained_only or item.get("retained", False))]


def capture(result, elapsed, legacy, realize, diagnostic):
    response = legacy.result_record(result, elapsed, None)
    if result.get("graph") and realize:
        try:
            response["expression"] = realize(result["graph"])
        except (IndexError, KeyError, TypeError, ValueError) as error:
            # Preserve the parse and report the failed expression subtask explicitly.
            response["expression_error"] = type(error).__name__
    if not diagnostic:
        return response
    trace = result.get("trace") or {}
    branches = trace.get("branches", ())
    prepared = [b for b in branches if "root_before_beam" in b]
    if prepared:
        response["pre_beam"] = [
            graph for branch in prepared for graph in graph_list(branch["root_before_beam"])
        ]
        response["post_beam"] = [
            graph for branch in prepared for graph in graph_list(branch["root_before_beam"], retained_only=True)
        ]
        response["pre_display"] = graph_list(trace.get("pre_display", ()))
        response["candidate_accounting"] = [b.get("clause_candidates") for b in prepared]
    return response


def run(options):
    package = ("scv2" if options.engine == "baseline" else "scvc02")
    root = (options.legacy_module if options.engine == "baseline" else options.candidate_module)
    runtime = root / package
    assets = {str(file.relative_to(runtime)): digest(file) for file in sorted(runtime.rglob("*"))
              if file.is_file() and "__pycache__" not in file.parts}
    legacy, engine, realize, network_attempts = prepare(options)
    totals = Counter()
    expression_errors = Counter()
    values = {"beam": options.beam, "display": options.display, "diagnostic": options.diagnostic,
              "trace": True}
    requested = {"beam"} if options.beam != 16 else set()
    requested |= {"display"} if options.display != 12 else set()
    requested |= {"diagnostic"} if options.diagnostic else set()
    parse_values = parser_arguments(engine.parse, values, requested)
    output = options.output
    done = set()
    started = perf_counter()

    with output.open("x", encoding="utf-8", newline="\n") as handle:
        for index, case in enumerate(records(options.input)):
            if index < options.start:
                continue
            if options.count is not None and index >= options.start + options.count:
                break
            if case["id"] in done:
                raise ValueError("duplicate input ID")
            done.add(case["id"])
            turns = case["turns"]
            if len(turns) > 1:
                session = engine.session(route=options.route, budget=options.budget)
                session_values = parser_arguments(session.turn, values)
                calls = (lambda text: session.turn(text, **session_values))
            else:
                calls = (lambda text: engine.parse(text, route=options.route, budget=options.budget,
                                                  **parse_values))
            responses = []
            for turn in turns:
                sample_time = perf_counter()
                result = calls(turn)
                elapsed = round((perf_counter() - sample_time) * 1000, 6)
                recorded = capture(result, elapsed, legacy, realize, options.diagnostic)
                responses.append(recorded)
                if failure := recorded.get("expression_error"):
                    expression_errors[failure] += 1
                totals[result["status"]] += 1
            encoded = {"id": case["id"], "arm": options.route, "turns": responses}
            handle.write(json.dumps(encoded, ensure_ascii=False, separators=(",", ":")) + "\n")

    return {
        "engine": options.engine, "route": options.route, "budget": options.budget,
        "beam": options.beam, "display": options.display, "diagnostic": options.diagnostic,
        "requested_disabled": options.disable, "items": len(done), "turns": sum(totals.values()),
        "statuses": dict(totals), "seconds": round(perf_counter() - started, 3),
        "expression_errors": dict(expression_errors),
        "input_sha256": digest(options.input), "answers_sha256": digest(output),
        "runtime_files_sha256": assets, "source_overlay_sha256": digest(options.overlay),
        "context_overlay_sha256": digest(options.context_overlay) if getattr(options, "context_overlay", None) else None,
        "source_mode": getattr(options, "source_mode", None) if options.engine == "candidate" else None,
        "python_socket_audit": {"scope": "process audit hook (this command does not assert OS isolation)",
                                  "denied_events": dict(network_attempts)},
    }


def main():
    legacy_module = LEGACY
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-module", type=Path, default=legacy_module)
    parser.add_argument("--candidate-module", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--engine", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--context-overlay", type=Path)
    parser.add_argument("--source-mode", choices=("off", "support", "proposal"), default="proposal")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--route", choices=("a", "b", "joint"), default="b")
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--beam", type=int, default=16)
    parser.add_argument("--display", type=int, default=12)
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--disable", nargs="*", default=[])
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int)
    args = parser.parse_args()
    receipt = run(args)
    with args.receipt.open("x", encoding="utf-8") as out:
        json.dump(receipt, out, ensure_ascii=False, indent=2)
    print(json.dumps({k: receipt[k] for k in ("items", "turns", "statuses", "seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
