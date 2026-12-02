"""Codex, 2026-12-02: raw R02 controlled composition regression cases."""
import unittest

from scvc02.engine import Engine
from scvc02.realization import realize


class CompositionIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()

    def parse(self, sentence, arm):
        result = self.engine.parse(sentence, arm, trace=True, diagnostic=True)
        self.assertEqual(result["status"], "RESOLVED", sentence)
        return result["graph"]

    def test_negative_capacity_nonactual_and_uncertain_are_distinct(self):
        for arm in ("a", "b"):
            for text, operator in (("小明不能读书", "negation"), ("小明没能读书", "not_actual"),
                                   ("小明不一定能读书", "uncertain")):
                with self.subTest(arm=arm, text=text):
                    graph = self.parse(text, arm)
                    self.assertEqual(graph["operator"], operator)
                    self.assertEqual(graph["args"][0]["operator"], "able")
                    session = self.engine.session(arm)
                    self.assertEqual(session.turn(text)["state"]["revision_after"], 0)

    def test_quantified_reference_is_not_question(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                universal = self.parse("每个学生都读书", arm)
                negative = self.parse("并不是每个学生都读过这本书", arm)
                self.assertEqual(universal["operator"], "forall")
                self.assertEqual(negative["operator"], "negation")
                self.assertEqual(negative["args"][0]["operator"], "forall")
                self.assertTrue(realize(negative).startswith("并不是每"))
                scope = universal["args"][1]
                self.assertEqual(scope["roles"]["agent"]["variable_id"], universal["binder"]["variable_id"])

    def test_pivotal_nominal_controller(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                graph = self.parse("小王让小李买书", arm)
                self.assertEqual(graph["predicate"], "cause-action")
                self.assertEqual(graph["roles"]["content"]["roles"]["agent"], graph["roles"]["recipient"])
                self.assertEqual(realize(graph).count("小李"), 1)

    def test_attitude_does_not_assert_embedded_event(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                graph = self.parse("小明认为小红没读书", arm)
                self.assertEqual(graph["predicate"], "believe")
                self.assertEqual(graph["roles"]["content"]["operator"], "not_actual")
                session = self.engine.session(arm)
                session.turn("小明认为小红读书")
                self.assertIsNone(session.turn("小红读什么")["answer"])

    def test_relative_keeps_negation_and_head_gap(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                graph = self.parse("小红拿走了小明没读的书", arm)
                relative = graph["roles"]["theme"]["relative"]
                self.assertEqual(relative["head_role"], "theme")
                self.assertEqual(relative["scoped_body"]["operator"], "not_actual")
                self.assertIn("小明没读的书", realize(graph))

    def test_semantic_type_licensed_destination_and_credit_approver(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                going = self.parse("学生去学校", arm)
                self.assertEqual(going["roles"]["destination"]["type"], "venue")
                credit = self.parse("银行批准了贷款", arm)
                self.assertEqual(credit["predicate"], "approve-credit")
                self.assertEqual(credit["roles"]["authority"]["type"], "organization")
                self.assertEqual(credit["roles"]["theme"]["type"], "financial")

    def test_frame_specific_result_terms_and_weather(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                graph = self.parse("小王洗完杯子以后，小李倒入了水", arm)
                self.assertEqual(graph["operator"], "temporal_order")
                self.assertEqual([a["predicate"] for a in graph["args"]], ["wash-finish", "pour"])
                rain = self.parse("下雨", arm)
                self.assertEqual(rain["predicate"], "rain")
                self.assertEqual(realize(rain), "下雨。")

    def test_normalized_spans_preserve_source_offsets(self):
        result = self.engine.parse("  小 王买书？ ", "b", diagnostic=True)
        self.assertEqual(result["trace"]["normalized_to_input_offsets"], (2, 4, 5, 6))
