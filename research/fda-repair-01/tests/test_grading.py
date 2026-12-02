"""Codex, 2026-12-02. Guard evaluation against missing roles and wrong commitment."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from grade_native import matched_options
from grade_sealed import compact_span, events, matches_graph


class GradingTests(unittest.TestCase):
    def test_an_exact_theme_cannot_substitute_for_missing_source(self):
        option = {"id": "theme", "span": [2, 4], "graph": {"name": "部件"}}
        wanted = {"theme": {("部件", (2,4))}, "source": {("单位", (0,2))}}
        got = matched_options({"theme":[option]}, wanted)
        self.assertEqual(got, {"theme":{"theme"}, "source":set()})
        self.assertFalse(all(got.values()))

    def test_quoted_event_does_not_match_asserted_forbidden_condition(self):
        child = {"kind":"event","predicate":"buy","roles":{"theme":{"name":"外套","type":"artifact"}}}
        root = {"kind":"operator","operator":"quote","args":[child]}
        target = {"predicate":"buy","scope":"asserted","polarity":"positive",
                  "roles":{"theme":{"text":"外套","types":["thing"]}}}
        actual, scope, negated = next(events(root))
        self.assertFalse(matches_graph(actual, target, lambda a,b: (a,b)==("artifact","thing"), scope, negated))
        target["scope"] = "quoted"
        self.assertTrue(matches_graph(actual, target, lambda a,b: (a,b)==("artifact","thing"), scope, negated))

    def test_unicode_offsets_preserve_exact_character_alignment(self):
        self.assertEqual(compact_span("甲　拿 乙。", [4,5], {}), (2,3))


if __name__ == "__main__":
    unittest.main()
