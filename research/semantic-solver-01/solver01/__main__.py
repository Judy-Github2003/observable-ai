"""Codex, 2026-12-02. Research-only command-line entry point."""
import argparse
import json

from .engine import STAGES, SolverEngine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="+", help="Each argument is one conversation turn")
    parser.add_argument("--route", choices=("a", "b", "joint"), default="joint")
    parser.add_argument("--budget", type=int, default=2048)
    parser.add_argument("--source")
    parser.add_argument("--overlay")
    parser.add_argument("--context-overlay")
    parser.add_argument("--stage", choices=STAGES, default="native")
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    engine = SolverEngine(args.source, overlay=args.overlay, context_overlay=args.context_overlay,
                          stage=args.stage)
    try:
        session = engine.session(args.route, args.budget)
        for text in args.text:
            print(json.dumps(session.turn(text, args.trace), ensure_ascii=False))
    finally:
        if engine.sources:
            engine.sources.close()


if __name__ == "__main__":
    main()
