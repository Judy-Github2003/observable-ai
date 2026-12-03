"""Codex, 2026-12-03. Reuse the frozen STCN, E3 and FDA search assets."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
PARENT = REPO / "research/standard-chinese-01"
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

from stcn.io import digest, local_assets, read, rows, save, sha
from stcn.lexical import Lexicon
from stcn.runtime import open_runtime


@contextmanager
def open_student(build=None, *, portable=False):
    if build is None and not portable:
        raise ValueError("The full arm requires --build; use --portable for disclosed seed-only smoke")
    weights = read(PARENT / "parameters/segmentation.fit1.json")
    with ExitStack() as stack:
        engine, assets, network, fda3 = None, {}, {}, False
        index = None
        if build is not None:
            loc = local_assets(build)
            if not portable:
                engine, assets, _, network = stack.enter_context(open_runtime(loc))
            else:
                sys.path.insert(0, str(loc["app"]))
                from sl02.runtime import deny_network
                network = deny_network()
            if loc["fda3"].is_dir():
                sys.path.insert(0, str(loc["fda3"]))
                fda3 = True
            index = build / "stcn01/private/lex/ud-train.lexicon.json"
        lex = stack.enter_context(Lexicon(engine=engine, ud_index=index))
        yield LexicalOverlay(lex), weights, {"source_hashes": assets,
                "lexical_scope": "PORTABLE_SEED" if portable else "LIVE_FROZEN_E3",
                "network_attempts": network, "fda3_available": fda3,
                "segmentation_weights_sha256": sha(PARENT / "parameters/segmentation.fit1.json"),
                "ud_train_sha256": sha(index) if index else None}


class LexicalOverlay:
    """Use the inherited candidate types without editing any frozen release."""
    def __init__(self, lex):
        self.lex = lex

    def prefetch(self, words):
        self.lex.prefetch(words)

    def lookup(self, word):
        from .grammar import lexical_senses
        from .reduction import action_senses
        reviewed = (*action_senses(word), *lexical_senses(word))
        return tuple({"frequency": 0, "semantic_type": None, "type": None} | s for s in reviewed) + self.lex.lookup(word)

    def annotated(self, item, senses, forced_pos=False):
        return self.lex.annotated(item, senses, forced_pos)

    def annotate(self, items, forced_pos=False):
        self.prefetch(item["text"] for item in items)
        return [self.annotated(item, self.lookup(item["text"]), forced_pos) for item in items]
