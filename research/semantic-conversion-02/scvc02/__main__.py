"""Codex, 2026-12-02: local entry point for the SCVC02 research release."""
import argparse
import json
import sys

from .engine import Engine
from .realization import realize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", help="Path to the immutable SC02 database or its containing directory")
    parser.add_argument("--source-overlay", help="Path to the separate compiled V2 source contracts")
    parser.add_argument("--context-overlay", help="Opt in to the local train-only MiCLS diagnostic overlay")
    parser.add_argument("--route", choices=("a", "b", "joint"), default="joint")
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--beam", type=int, default=16)
    parser.add_argument("--display", type=int, default=12)
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--source-mode", choices=("off", "support", "proposal"), default="proposal")
    parser.add_argument("--disable", action="append", default=[])
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--ir", help="Read a JSON graph from this file and realize it")
    parser.add_argument("--style", default="neutral")
    parser.add_argument("--session", action="store_true", help="Read one turn per line until EOF")
    parser.add_argument("text", nargs="?")
    args = parser.parse_args()
    def emit(value):
        print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    if args.ir:
        with open(args.ir, encoding="utf-8") as stream:
            emit({"text": realize(json.load(stream), style=args.style)})
        return
    engine = Engine(args.source_db, args.disable, args.source_overlay, source_mode=args.source_mode,
                    context_overlay=args.context_overlay)
    if args.session:
        session = engine.session(args.route, args.budget)
        for line in sys.stdin:
            if line.strip():
                emit(session.turn(line, trace=args.trace))
    elif args.text:
        result = engine.parse(args.text, args.route, args.budget, trace=args.trace,
                              beam=args.beam, display=args.display, diagnostic=args.diagnostic)
        if result["status"] == "RESOLVED":
            result["realization"] = realize(result["graph"], style=args.style)
        emit(result)
    else:
        parser.error("provide text, --session, or --ir")


if __name__ == "__main__":
    main()
