"""Codex, 2026-12-02. Regression checks for offline graph evidence semantics."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.graph import feature_collision, graph_outcome, local_evidence, stable_select


class GraphAdapterTests(unittest.TestCase):
    def setUp(self):
        self.expected = {"predicate": "eat", "roles": {"theme": "桃"}}
        self.rival = {"predicate": "eat", "roles": {"theme": "梨"}}
        self.match = lambda left, right: left == right

    def test_missing_trace_is_unknown(self):
        outcome = graph_outcome({"accepted": False, "retained": []}, [self.expected], self.match)
        self.assertIsNone(outcome["generated"])
        self.assertEqual(outcome["stage"], "ROOT_NOT_OBSERVED")

    def test_empty_observed_pool_is_an_observation(self):
        outcome = graph_outcome({"generated": [], "retained": [], "accepted": False},
                                [self.expected], self.match)
        self.assertFalse(outcome["generated"])
        self.assertEqual(outcome["stage"], "EMPTY_OBSERVED_ROOT_POOL")
        self.assertEqual(outcome["primary_cause"], "UNLOCALIZED")

    def test_retention_and_validation_are_not_distinguished_by_root_arrays(self):
        outcome = graph_outcome({"generated": [self.expected], "retained": [self.rival], "accepted": True,
                                 "top1": self.rival, "graph": self.rival}, [self.expected], self.match)
        self.assertTrue(outcome["generated"])
        self.assertFalse(outcome["retained"])
        self.assertTrue(outcome["accepted_wrong"])
        self.assertEqual(outcome["stage"], "RETENTION_OR_VALIDATION_MISS")

    def test_top_rival_must_match_features_and_offset(self):
        def row(graph, offset):
            return {"graph": graph, "features": {"frame": 1}, "offset": offset}
        view = {"rows": [row(self.rival, .1), row(self.expected, .2)]}
        self.assertEqual(feature_collision(view, [self.expected], self.match)["same_vector_and_offset"], 0)
        view["rows"][1]["offset"] = .1
        self.assertEqual(feature_collision(view, [self.expected], self.match)["same_vector_and_offset"], 1)

    def test_anchor_observation_does_not_assert_correct_predicate(self):
        def facet(graph, _fold, _normalize):
            return {"predicates": {((), graph["predicate"])}}
        result = local_evidence({"generated": []}, [self.expected], facet, lambda *_a, **_b: {(0, 1)},
                                str, str)
        self.assertTrue(result["any_anchor_span_recorded"])
        self.assertFalse(result["expected_predicate_any_path_seen_in_root"])
        self.assertEqual(result["local_layout"], "NOT_CAPTURED")

    def test_sample_balances_two_case_families(self):
        rows = [{"id": str(index), "primary_stage": "missing", "family": "f" if index < 4 else "g"}
                for index in range(5)]
        self.assertEqual({r["family"] for r in stable_select(rows, 2)}, {"f", "g"})
        self.assertEqual(stable_select(rows, 2), stable_select(reversed(rows), 2))


if __name__ == "__main__":
    unittest.main()
