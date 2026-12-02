"""Codex, 2026-12-02. Regress measured gradients and half-open overlap."""
import unittest

from fda3.learning import conflict_panel, exact_source_theme_conflicts, observe_step, role_gradient


class LearningTests(unittest.TestCase):
    def test_pair_and_key_cancellation_are_separate(self):
        stats = conflict_panel({"a": {"role": 1}, "b": {"role": -1}, "c": {"other": 2}, "zero": {}})
        self.assertEqual(stats["nonzero_vectors"], 3)
        self.assertEqual(stats["pair_count"], 3)
        self.assertEqual(stats["negative_dot_pairs"], 1)
        self.assertEqual(stats["fully_cancelled_keys"], 1)
        self.assertEqual(stats["l1_cancellation_fraction"], .5)

    def test_false_missing_span_does_not_prove_all_pairs_overlap(self):
        src = {"id": "s", "span": [0, 1]}
        theme = {"id": "t", "span": [1, 2]}
        self.assertFalse(exact_source_theme_conflicts({"source": [src], "theme": [theme]}, {"t"})["every_pair_overlaps"])
        theme["span"] = [0, 2]
        self.assertTrue(exact_source_theme_conflicts({"source": [src], "theme": [theme]}, {"t"})["every_pair_overlaps"])
        self.assertFalse(exact_source_theme_conflicts({"source": [src], "theme": [theme]}, set())["every_pair_overlaps"])

    def test_optimizer_rejects_incomplete_provenance(self):
        with self.assertRaisesRegex(ValueError, "declared sample"):
            observe_step(object(), {"a": {"k": 1}}, ["a", "b"], 1)

    def test_role_gradient_does_not_silently_take_root_gradients(self):
        self.assertEqual(role_gradient({'["stage","role","k"]': 1, '["stage","root","k"]': 3}),
                         {'["stage","role","k"]': 1})
