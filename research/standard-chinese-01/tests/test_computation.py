"""Codex, 2026-12-03. Reject span corruption and unfrozen computation sources."""
from pathlib import Path
import sys
import tempfile
import unittest

from stcn.computation import _ordered_words, compute, load_backend


class ComputationTests(unittest.TestCase):
    def test_raw_spans_preserved_under_unicode_normalization(self):
        left = {"id":"t0","text":"２","start":1,"end":2}
        right = {"id":"t1","text":"？","start":4,"end":5}
        tokens = _ordered_words([left,right])
        self.assertEqual([x["word"] for x in tokens],["2","?"])
        self.assertEqual([x["span"] for x in tokens],[[1,2],[4,5]])
        self.assertEqual(_ordered_words([right,left]),())

    def test_loader_never_executes_mismatched_source(self):
        with tempfile.TemporaryDirectory() as out:
            root = Path(out)
            (root/"core.py").write_text("raise AssertionError('must never execute')",encoding="utf8")
            (root/"computations05.py").write_text("",encoding="utf8")
            before = {x:sys.modules.get(x) for x in ("core","engine","computations05")}
            with self.assertRaisesRegex(ValueError,"pinned"):
                load_backend(root)
            self.assertEqual({x:sys.modules.get(x) for x in before},before)

    def test_missing_backend_keeps_computation_disabled(self):
        self.assertIsNone(compute(["2","+","3"]))


if __name__ == "__main__":
    unittest.main()
