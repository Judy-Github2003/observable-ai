"""Codex, 2026-12-02. Meta-evidence regression tests on independent controls."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

from fda3.meta import CaptureWitness, audit_capture, diagnose, qualify


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from meta_exam import PANELS, graph_for, reseal, run_panel


class MetaTests(unittest.TestCase):
    def setUp(self):
        self.graph = graph_for(PANELS[0], {"single": {"observed": True}})
        self.witness = CaptureWitness.issue(self.graph)

    def test_valid_preexport_and_missing_witness_behave_differently(self):
        self.assertEqual(audit_capture(self.graph, self.witness)["status"], "CAPTURE_WITNESS_MATCHED")
        self.assertIn("INDEPENDENT_WITNESS_UNAVAILABLE", audit_capture(self.graph)["flags"])

    def test_valid_sha_cannot_promote_a_relation(self):
        changed = deepcopy(self.graph)
        changed["edges"][0]["relation"] = "CAUSAL_LOCAL"
        reseal(changed)
        report = audit_capture(changed, self.witness)
        self.assertEqual(report["status"], "TRACE_INCOMPLETE")
        self.assertEqual(report["flags"], ("PORT_COMMITMENT_CHANGED",))

    def test_forged_scope_with_same_core_counts(self):
        changed = deepcopy(self.graph)
        changed["scopes"][0]["definition"] = {"per_symbol_quota": 3}
        reseal(changed)
        self.assertIn("SCOPE_DECLARATION_CHANGED", audit_capture(changed, self.witness)["flags"])

    def test_repeated_event_id_is_not_validated_by_resealing(self):
        changed = deepcopy(self.graph)
        changed["events"].append(changed["events"][0].copy())
        reseal(changed)
        self.assertIn("REPEATED_OPERATION", audit_capture(changed, self.witness)["flags"])

    def test_known_incomplete_cannot_gain_a_causal_claim(self):
        good = run_panel(PANELS[0], "capture_loss", 0, "baseline")["judgment"]
        fault = run_panel(PANELS[0], "capture_loss", 0, "treatment")["judgment"]
        self.assertEqual(fault["evidence_status"], "TRACE_INCOMPLETE")
        self.assertIsNone(good["first_failing_boundary"])
        grade = qualify([good, fault, good, good, good], conditions_match=True, restores=True,
                        sham_equivalent=True, negative_equivalent=True, observed_integrity=True)
        self.assertEqual(grade, "TRACE_INCOMPLETE")
        gap = diagnose({}, audit_capture(self.graph))
        self.assertEqual(gap["confidence"], "UNKNOWN")
        self.assertFalse(gap["findings"])

    def test_joint_fault_keeps_both_local_findings(self):
        outcome = run_panel(PANELS[0], "joint", 0, "treatment")["judgment"]
        self.assertEqual(outcome["findings"], ("catalog", "alignment"))

    def test_observer_functional_fingerprint_is_separate_from_integrity(self):
        altered = audit_capture(self.graph, self.witness, functional_off="a", functional_observed="b")
        self.assertEqual(altered["flags"], ("OBSERVER_EFFECT",))
        self.assertTrue(altered["observer_effect"])


if __name__ == "__main__":
    unittest.main()
