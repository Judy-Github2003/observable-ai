"""GSC-01-PILOT registry check (read-only).

Author: Antigravity (Claude Opus 5.5), 2026-12-03.
Reason: the exam stratifies predicates into "registered" (legacy FRAMES or a frozen SSE-02
open-mode valency licence exists) and "unregistered" (neither exists).  This tool computes
that label mechanically from frozen assets so that neither annotator nor developer decides it
by hand.  It never writes to any frozen asset.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parents[1]
RESEARCH = HERE.parent
sys.path.insert(0, str(RESEARCH / "sse-02-lexical"))
import sse02.runtime  # noqa: E402,F401  (side effect: adds frozen SSE-01 parent to sys.path)
from sse02.valency import ValencyProvider  # noqa: E402
from sse.grammar_rules import FRAMES  # noqa: E402


class Registry:
    """Frozen predicate registry view: legacy FRAMES + SSE-02 open-mode valency sidecar."""

    def __init__(self, valency_path=None):
        # mode="open" is the mode the frozen L5 route uses; with no sidecar only legacy frames apply.
        self.provider = ValencyProvider(valency_path, mode="open") if valency_path else ValencyProvider(None, mode="legacy")
        self.sidecar = bool(valency_path)

    def check(self, surface):
        frames = self.provider.lookup(surface)
        legacy = surface in FRAMES
        return {"surface": surface, "legacy_frames": legacy,
                "license_families": sorted({f.family for f in frames}),
                "license_authorities": sorted({f.authority for f in frames}),
                "registered": bool(legacy or frames),
                "sidecar_loaded": self.sidecar}


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--valency", type=Path, help="frozen SSE-02 valency.json (read-only)")
    cli.add_argument("words", nargs="+")
    args = cli.parse_args()
    registry = Registry(args.valency)
    for word in args.words:
        print(json.dumps(registry.check(word), ensure_ascii=False))


if __name__ == "__main__":
    main()
