"""Codex, 2026-12-02. Retain the scope conditions needed for negative inference."""
import unittest

from fda3.finite import Constructor, closure
from fda3.execution import opportunities
from fda3.opportunities import Ledger, Scope, not_observed


class ScopeProofTests(unittest.TestCase):
    def test_scope_negative_requires_independent_completeness_bits(self):
        core = dict(declared=True, exhaustive=True, engine_exhausted=True,
                    capture_complete=True, reference_comparable=True)
        self.assertEqual("NO_MATCH_IN_DECLARED_DOMAIN", Scope("good", **core).negative())
        for key in core:
            self.assertNotEqual("NO_MATCH_IN_DECLARED_DOMAIN", Scope("hole", **(core | {key: False})).negative())

    def test_limiting_search_and_lost_capture_are_distinct(self):
        self.assertEqual("NOT_FOUND_WITHIN_BOUND", Scope(
            "bounded", reference_comparable=True, capture_complete=True, limit_reason="BUDGET"
        ).negative())
        self.assertEqual("TRACE_INCOMPLETE", Scope(
            "limited-and-dropped", reference_comparable=True, limit_reason="BUDGET", dropped=1
        ).negative())
        self.assertRaises(ValueError, Scope, "impossible", capture_complete=True, dropped=1)

    def test_absence_is_not_rejection_and_explicit_guard_is(self):
        self.assertEqual("UNKNOWN", not_observed(Scope("no witness", capture_complete=True))[0])
        self.assertEqual("PRECONDITION_REJECTED", not_observed(Scope("guard"), witnessed_guard="g1")[0])
        self.assertEqual("NOT_ENUMERATED", not_observed(
            Scope("finite", capture_complete=True, limit_reason="CAP"), limit_ref="observed-limit"
        )[0])

    def test_unavailability_requires_registry_and_evidence(self):
        ledger = Ledger("test")
        with self.assertRaises(ValueError):
            ledger.record("scope_compose", Scope("undeclared"), "OPERATION_UNAVAILABLE", "missing", ["x"])
        valid = ledger.record("scope_compose", Scope("scope", declared=True), "OPERATION_UNAVAILABLE",
                              "NOT_IN_OPERATION_REGISTRY", ["scoped-catalog"])
        self.assertEqual(valid["certainty"], "PROVEN_IN_DECLARED_DOMAIN")

    def test_finite_depth_boundary(self):
        symbols = [(("a",), "X"), (("b",), "X")]
        ops = (Constructor("f", ("X", "X"), "Y"),)
        want = ("f", ("b",), ("a",))
        self.assertEqual("NOT_FOUND_WITHIN_BOUND", closure(want, symbols, ops, depth=1, budget=1)["status"])
        self.assertEqual("WITNESS_FOUND_NOT_MINIMAL", closure(want, symbols, ops, depth=1, budget=100)["status"])
        wrong = ("g", ("a",), ("b",))
        result = closure(wrong, symbols, ops, depth=2, budget=4)
        self.assertEqual("UNEXPRESSIBLE_PROVEN_IN_DECLARED_DSL", result["status"])
        self.assertEqual(4, result["operations_attempted"])

    def test_empty_typed_slot_and_budget_guard_are_separately_witnessed(self):
        observation = {"recorder": {"events": [
            {"stage": "sl02_layout", "code": "ANCHOR_SLOTS", "event_id": "port1"},
            {"stage": "sl02_layout", "code": "SL02_LAYOUT_WORK_LIMIT", "event_id": "port2"}],
            "dropped": {"constraints": 1}}, "private_detail": {
            "port1": {"data": {"typed_counts": {"theme": 0}, "anchor": [1, 2],
                               "layout": "svo", "slots": [["theme", [2, 3]]]}},
            "port2": {"data": {"omitted": 3}},
        }}
        data = opportunities("one", observation, {"turns": []}, budget=5, beam=3, cap=4, mode="targeted", min_score=0.)
        states = {(r["operation_id"], r["status"], r["reason_code"]) for r in data["records"]}
        self.assertIn(("role_binding", "PRECONDITION_REJECTED", "EMPTY_TYPED_SLOT"), states)
        self.assertIn(("role_binding", "TRACE_INCOMPLETE", "OBSERVER_DROPPED_OR_SCOPE_UNWITNESSED"), states)
        self.assertIn(("layout_proposal", "NOT_ENUMERATED", "DECLARED_OFFERED_LAYOUTS_NOT_VISITED"), states)


if __name__ == "__main__":
    unittest.main()
