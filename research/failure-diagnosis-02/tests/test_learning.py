"""Codex, 2026-12-02. Check diagnostic target identity and half-open role matching."""
import unittest

from fda2.learning import Target, exact_roles, role_rows


class TargetIntegrity(unittest.TestCase):
    def setUp(self):
        self.target = Target("f", (2, 3), "active", "b", "constraint", {"agent": ("小李", (0, 2))})
        self.layout = {"predicate": "f", "anchor": [2, 3], "construction": "active", "route": "b",
                       "lane": "constraint", "domains": {"agent": [
                           {"id": "grounded", "span": [0, 2], "graph": {"name": "小李"}},
                           {"id": "later", "span": [5, 7], "graph": {"name": "小李"}},
                           {"id": "wrong-name", "span": [0, 2], "graph": {"name": "小周"}},
                           {"id": "implicit", "span": None, "graph": {"name": "小李"}},
                       ]}}

    def test_full_overt_span_matches_one_occurrence(self):
        self.assertEqual(exact_roles(self.layout, self.target), {"agent": {"grounded"}})

    def test_candidate_from_other_layout_is_not_interchangeable(self):
        self.assertTrue(self.target.selects(self.layout))
        for key, value in (("anchor", (6, 7)), ("predicate", "g"), ("construction", "passive"),
                           ("route", "a"), ("lane", "chart")):
            self.assertFalse(self.target.selects({**self.layout, key: value}))

    def test_capture_must_be_after_filter(self):
        self.assertEqual(role_rows({"training": {"local": [
            {"event": "constraints", "code": "AFTER_CONSTRAINT_FILTER", "data": self.layout},
            {"event": "argument", "code": "BEFORE_CONSTRAINT_FILTER", "data": None},
        ]}}), [self.layout])


if __name__ == "__main__":
    unittest.main()
