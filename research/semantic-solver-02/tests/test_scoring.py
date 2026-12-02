"""Codex, 2026-12-02. Continuous terms, proof independence and runtime regressions."""
import json
import unittest

from solver01.validator import Issue, Validation
from solver02.aliases import ExactSenseKeys
from solver02.engine import GradedEngine
from solver02.scoring import DEFAULT_WEIGHTS, choose, measure, score, valid_weights


class IntegratedScoring(unittest.TestCase):
    def setUp(self):
        self.engine = GradedEngine(mode="hybrid")

    def test_source_free_ordinary_preference(self):
        row = self.engine.parse("小王吃梨", route="b", trace=True)
        self.assertEqual(row["status"], "PREFERRED")
        self.assertEqual(row["decision"]["proof"], "UNCERTIFIED_GENERATOR_CHANGE")
        self.assertTrue(row["decision"]["accepted"])
        self.assertEqual(row["graph"]["predicate"], "eat")
        self.assertIsNone(row["decision"]["reliability"])

    def test_validated_factors_sum_to_reported_value(self):
        row = self.engine.parse("小王吃梨", route="b", trace=True)["best"]
        actual = sum(item["contribution"] or 0 for item in row["factor_trace"])
        self.assertAlmostEqual(actual, row["score"])

    def test_tracing_preserves_selected_semantics(self):
        text = "小王买了书，而且交给了小李"
        a = self.engine.parse(text, route="b")
        b = self.engine.parse(text, route="b", trace=True)
        self.assertEqual(a["status"], b["status"])
        self.assertEqual(a["graph"], b["graph"])
        json.dumps(b, ensure_ascii=False)

    def test_role_mismatch_has_finite_negative_support(self):
        graph = {"kind":"event","predicate":"eat","roles":{"agent":{"kind":"entity","type":"thing","name":"盒子"}}}
        view = Validation(False,False,(Issue("ROLE_TYPE_MISMATCH",("roles","agent")),),())
        terms,_,rejected,_ = measure({"graph":graph,"score":2},view)
        self.assertFalse(rejected)
        self.assertLess(terms["roles"],0)
        self.assertIsInstance(score(DEFAULT_WEIGHTS,terms),float)

    def test_bad_scope_arity_cannot_be_covered_by_weight(self):
        view = Validation(False,False,(Issue("OPERATOR_ARITY",()),),())
        _,_,hard,_ = measure({"graph":{"kind":"operator","args":[]},"score":100},view)
        self.assertEqual(hard,("OPERATOR_ARITY",))

    def test_close_scores_keep_alternatives_while_exposing_best(self):
        a = {"score":1.2,"complete":True,"graph":{"kind":"event","predicate":"eat"}}
        b = {"score":1.19,"complete":True,"graph":{"kind":"event","predicate":"buy"}}
        answer = choose([a,b],"UNCERTIFIED_GENERATOR_CHANGE",None,limited=True,min_margin=.04)
        self.assertEqual(answer["status"],"AMBIGUOUS")
        self.assertFalse(answer["accepted"])

    def test_missing_scope_is_not_a_word_identity_alias(self):
        aliases = ExactSenseKeys(lambda _: [])
        left = {"kind":"operator","operator":"negation","args":[{"kind":"event","predicate":"eat"}]}
        right = left["args"][0]
        self.assertNotEqual(aliases.graph(left)[0],aliases.graph(right)[0])
        self.assertEqual(aliases.graph(left)[1],[])

    def test_nonfinite_weight_fails(self):
        with self.assertRaises(ValueError):
            valid_weights(dict(DEFAULT_WEIGHTS, local=float("nan")))

    def test_lower_budget_keeps_external_authority_false(self):
        answer = self.engine.parse("小王吃梨",route="b",budget=1)
        self.assertEqual(answer["status"],"PARTIAL")
        self.assertFalse(answer["decision"]["use_permissions"]["external_actions"])


if __name__ == "__main__":
    unittest.main()
