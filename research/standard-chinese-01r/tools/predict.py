"""Codex, 2026-12-03. Standalone prediction. No reference or scoring interface."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sse.assets import open_student, read, rows, save, sha
from sse.runtime import predict


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--seg-weights", type=Path)
    parser.add_argument("--portable", action="store_true")
    parser.add_argument("--observe", action="store_true")
    parser.add_argument("--feedback", action="store_true")
    parser.add_argument("--arm", choices=["A", "B"], required=True)
    args = parser.parse_args()
    started = perf_counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    weights = read(args.weights)["weights"] if args.weights else None
    counts = Counter()
    with open_student(args.build, portable=args.portable) as (lex, segmentation, meta):
        if args.seg_weights:
            segmentation = read(args.seg_weights)
            meta["segmentation_weights_sha256"] = sha(args.seg_weights)
        with gzip.open(args.out, "xt", encoding="utf8", compresslevel=3) as out:
            for row in rows(args.input):
                candidate = predict(row, lex, segmentation, arm=args.arm, observe=args.observe,
                                    weights=weights, feedback=args.feedback)
                counts[candidate["admission"]["status"]] += 1
                out.write(json.dumps(candidate, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n")
        if meta["network_attempts"]:
            raise RuntimeError("runtime attempted network access")
        here = Path(__file__).resolve().parents[1]
        metadata = meta | {"runtime_sha256": {p.name:sha(p) for p in (here/"sse").glob("*.py")},
                          "cases": sum(counts.values()), "decisions": counts, "arm": args.arm,
                          "input_sha256": sha(args.input), "prediction_sha256": sha(args.out),
                          "grammar_weights_sha256": sha(args.weights) if args.weights else None,
                          "elapsed_seconds": perf_counter()-started, "teacher_access": False,
                          "lexical_statistics": lex.lex.statistics, "trace_enabled": args.observe,
                          "network_evidence": ("SL02 Python audit denies socket events" if args.build
                                               else "portable seed smoke, no network capable imports")}
    save(args.out.with_suffix(".receipt.json"), metadata)


if __name__ == "__main__":
    main()
