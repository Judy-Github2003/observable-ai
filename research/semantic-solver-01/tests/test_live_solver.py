"""Codex, 2026-12-02. Live SCVC02 adapter and semantics regressions."""
import json
import unittest

from solver01.engine import SolverEngine


class Integration(unittest.TestCase):
    def test_open_generator_is_separate_from_exhausted_search(self):
        row = SolverEngine(stage="proof").parse("小王买了书，接着送给了小李", route="b")
        self.assertNotEqual(row["status"], "RESOLVED")
        self.assertFalse(row["trace"]["coverage"]["candidate_generation_complete"])
        self.assertTrue(row["trace"]["coverage"]["search_exhaustive"])

    def test_budget_cannot_prove_resolution(self):
        answer = SolverEngine(stage="forest").parse("小王吃苹果", budget=1)
        self.assertEqual(answer["status"], "PARTIAL")
        self.assertFalse(answer["trace"]["coverage"]["search_exhaustive"])

    def test_ambiguity_survives_a_score_gap(self):
        answer = SolverEngine(stage="recursive").parse(
            "如果小王买书，那么小李看见书，而且小王交书给小李", route="b")
        self.assertEqual(answer["status"], "AMBIGUOUS")
        self.assertIsNone(answer["graph"])
        self.assertEqual({row["graph"]["operator"] for row in answer["candidates"][:2]}, {"and", "conditional"})

    def test_new_overt_trigger_creates_an_attested_root_in_both_arms(self):
        text = "一旦小王买了书，小李便看见了书"
        for route in ("a", "b"):
            with self.subTest(route=route):
                solver = SolverEngine(stage="recursive")
                answer = solver.parse(text, route=route, trace=True)
                self.assertEqual(answer["status"], "PARTIAL")
                self.assertEqual(answer["graph"]["operator"], "conditional")
                self.assertEqual(answer["graph"]["args"][1]["roles"]["experiencer"]["name"], "小李")
                proof = answer["trace"]["proof"]
                self.assertTrue(all(key in proof["steps"] for row in proof["steps"].values()
                                    for key in row["premises"]))
                self.assertIn("scoped_composition_contract", {item["rule"] for item in proof["steps"].values()})
                disabled = SolverEngine(stage="recursive", disabled=("recursion",))
                self.assertIsNone(disabled.parse(text, route=route)["graph"])

    def test_discourse_search_shares_only_supported_roles(self):
        engine = SolverEngine(stage="recursive")
        answer = engine.parse("小王买了书，而且交给了小李", route="b", trace=True)
        self.assertEqual(answer["graph"]["args"][1]["roles"]["agent"]["name"], "小王")
        self.assertEqual(answer["graph"]["args"][1]["roles"]["theme"]["name"], "书")
        search = answer["trace"]["branches"][0]["csp"]
        self.assertGreater(search["shared_searches"], 0)
        json.dumps(answer, ensure_ascii=False)

    def test_negated_prior_does_not_supply_a_confirmed_actor(self):
        engine = SolverEngine(stage="recursive")
        result = engine.parse("小王没有买书，而且交给了小李", route="b")
        self.assertFalse(any(row["complete"] for row in result["candidates"]))

    def test_ambiguous_or_open_interpretations_do_not_commit_claims(self):
        session = SolverEngine(stage="recursive").session("b")
        result = session.turn("如果小王买书，那么小李看见书，而且小王交书给小李")
        self.assertFalse(result["state"]["verified_world_write"])
        self.assertEqual(result["state"]["revision_before"], result["state"]["revision_after"])


if __name__ == "__main__":
    unittest.main()
