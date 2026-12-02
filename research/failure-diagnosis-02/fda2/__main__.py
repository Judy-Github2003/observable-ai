"""Codex, 2026-12-02. Inspect local FDA-02 evidence and repeat an explicit registered probe."""
from argparse import ArgumentParser
import json
from pathlib import Path

from .core import explain, walk, walk_linked
from .stream import check_file, load_run, traces


def main():
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("trace-check")
    check.add_argument("path", type=Path)
    check.add_argument("--sha256")
    check.add_argument("--schema", type=Path)
    for command in ("trace-back", "impact", "explain"):
        item = sub.add_parser(command)
        item.add_argument("path", type=Path)
        item.add_argument("id")
        item.add_argument("--run-id")
        item.add_argument("--related", type=Path, action="append", default=[])
    for command, default in (("coverage", "COVERAGE_MATRIX.json"), ("census", "FAILURE_CENSUS.json")):
        report = sub.add_parser(command)
        report.add_argument("path", type=Path, nargs="?", default=Path("evidence") / default)
    replay = sub.add_parser("replay")
    replay.add_argument("path", type=Path)
    replay.add_argument("--fda", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "trace-check":
        schema = json.loads(args.schema.read_bytes()) if args.schema else None
        result = check_file(args.path, expected_sha256=args.sha256, schema=schema)
    elif args.command in {"coverage", "census"}:
        result = json.loads(args.path.read_bytes())
    elif args.command == "replay":
        from .cross_domain import repeat
        result = repeat(args.fda, json.loads(args.path.read_bytes()))
    else:
        trace = load_run(args.path, args.run_id)
        if args.command == "explain":
            result = explain(trace, args.id)
        elif not args.related:
            result = walk(trace, args.id, forward=args.command == "impact")
        if args.related:
            runs = [trace, *(row for path in args.related for row in traces(path))]
            linked = walk_linked(runs, trace["context"]["run_id"], args.id, forward=args.command == "impact")
            if args.command == "explain":
                result["linked_dependencies"] = linked
            else:
                result = linked
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
