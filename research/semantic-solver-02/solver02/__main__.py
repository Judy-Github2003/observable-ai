"""Codex, 2026-12-02. Explicit graded interpretation research CLI."""
from argparse import ArgumentParser
from json import dumps, loads
from pathlib import Path

from solver01.engine import SolverEngine
from .engine import GradedEngine, MODES


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("text", nargs="+")
    cli.add_argument("--route", choices=("a", "b", "joint"), default="b")
    cli.add_argument("--mode", choices=(*MODES, "strict"), default="hybrid")
    cli.add_argument("--budget", type=int, default=2048)
    cli.add_argument("--weights", type=Path)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--overlay", type=Path)
    cli.add_argument("--context-overlay", type=Path)
    cli.add_argument("--trace", action="store_true")
    args = cli.parse_args()
    settings = {"source_path": args.source, "overlay": args.overlay, "context_overlay": args.context_overlay}
    if args.mode == "strict":
        engine = SolverEngine(**settings)
    else:
        config = loads(args.weights.read_bytes()) if args.weights else {}
        engine = GradedEngine(mode=args.mode, **config, **settings)
    try:
        session = engine.session(args.route, args.budget)
        for text in args.text:
            result = (session.turn(text, trace=args.trace) if args.mode in {"strict","hybrid","memory-only"} else
                      engine.parse(text, args.route, args.budget, trace=args.trace))
            print(dumps(result, ensure_ascii=False))
    finally:
        if engine.sources:
            engine.sources.close()


if __name__ == "__main__":
    main()
