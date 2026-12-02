"""Codex, 2026-12-02. FDA dialogue seam, authority, and observational invariants."""
from pathlib import Path
import os
import sys
import unittest


FDA_ROOT = Path(__file__).resolve().parents[1]
RESEARCH = Path(os.environ.get("FDA_RUNTIME_RESEARCH", FDA_ROOT.parent)).resolve()
sys.path.insert(0, str(FDA_ROOT))
for name in ("semantic-conversion-02", "semantic-solver-01", "semantic-solver-02", "semantic-learning-01"):
    sys.path.insert(0, str(RESEARCH / name))

from adapters.dialogue import capture_turn, start_session, stage_signals
from tools.run_dialogue import compose, locate_graph, typed_cards


TYPES = {"苹果": "artifact", "盒子": "container", "教室": "room"}
TURNS = ["苹果在盒子里。", "盒子在教室里。", "苹果在哪里？"]
CARDS = {
    0: {"kind": "premise", "graph": locate_graph("苹果", "盒子", TYPES)},
    1: {"kind": "premise", "graph": locate_graph("盒子", "教室", TYPES)},
    2: {"kind": "query", "graph": compose("question", locate_graph("苹果", None, TYPES))},
}


class SpanValidation(unittest.TestCase):
    def test_invalid_source_span_fails_closed(self):
        card = {"schema": 1, "kind": "query", "surface_rule": "fixture",
                "roles": {"theme": {"value": "苹果", "span": [1, 3]}}}
        with self.assertRaisesRegex(ValueError, "differs from source"):
            typed_cards(TURNS, {"query": card, "premises": []})


@unittest.skipUnless((RESEARCH / "semantic-learning-01/sl01/live.py").is_file(), "frozen sibling runtime required")
class LiveDialogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sl01.live import LearningEngine

        cls.engine = LearningEngine(knowledge=True)

    def test_joint_uses_real_memory_and_realization(self):
        trace = start_session(self.engine, TURNS, replacements=CARDS)
        evidence = trace[-1]["outcome"]["question"]["hypotheses"]
        self.assertEqual(trace[-1]["outcome"]["answer"], "盒子，进而在教室")
        self.assertEqual([edge["turn"] for edge in evidence[0]["support"]], ["turn-000001", "turn-000002"])
        for record in trace:
            self.assertFalse(record["outcome"]["state"]["verified_world_write"])

    def test_negated_surface_refuses_injected_positive(self):
        trace = start_session(self.engine, ["苹果不在盒子里。", TURNS[-1]], replacements={0: CARDS[0], 1: CARDS[2]})
        self.assertIsNone(trace[-1]["outcome"]["answer"])
        self.assertEqual(stage_signals(trace)["positive_claims_observed"], 0)
        self.assertTrue(trace[0]["counts"]["diagnostic_surface_blocked"])

    def test_capture_mode_invariants(self):
        private = {"runtime_commit": "fixture", "assets": {}}
        traces = {mode: start_session(self.engine, TURNS, replacements=CARDS, mode=mode,
                                      frozen=private, arm=mode, case_id="fixture")
                  for mode in ("off", "counters", "full")}
        hashes = {tuple(x["outcome_sha256"] for x in request) for request in traces.values()}
        self.assertEqual(len(hashes), 1)
        self.assertEqual(traces["off"][-1]["fda_trace"]["totals"], {})
        self.assertTrue(traces["counters"][-1]["fda_trace"]["totals"])
        self.assertEqual(traces["counters"][-1]["fda_trace"]["events"], [])
        self.assertTrue(traces["full"][-1]["fda_trace"]["events"])

    def test_failed_intervention_restores_candidates_method(self):
        session = self.engine.session("b", 2048)
        card = {"kind": "premise", "graph": {"kind": "event", "predicate": "not-existing-fixture"}}
        with self.assertRaisesRegex(ValueError, "requires a frozen frame"):
            capture_turn(session, TURNS[0], card=card)
        self.assertFalse(session.history)
        self.assertNotIn("_candidates", vars(session))
        self.assertEqual(capture_turn(session, TURNS[0])["outcome"]["state"]["revision_after"], 1)


if __name__ == "__main__":
    unittest.main()
