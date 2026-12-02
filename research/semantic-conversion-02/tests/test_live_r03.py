"""Codex, 2026-12-02: R03 raw-input discourse/state integration controls."""
import unittest

from scvc02.engine import Engine
from scvc02.realization import realize


class DiscourseIntegration(unittest.TestCase):
    def test_actual_sequence_shares_only_typed_local_arguments(self):
        sentence = "小王买了书，接着送给了小李。"
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                engine = Engine()
                session = engine.session(arm)
                reply = session.turn(sentence, trace=True)
                self.assertEqual(reply["status"], "RESOLVED")
                first, second = reply["graph"]["args"]
                self.assertEqual(second["roles"]["agent"], first["roles"]["agent"])
                self.assertEqual(second["roles"]["theme"], first["roles"]["theme"])
                self.assertEqual(session.relations["holding", "书"].value, "小李")
                cut = Engine(disabled=("discourse-sharing",)).parse(sentence, arm)
                self.assertNotEqual(cut["status"], "RESOLVED")
                self.assertIn("小李", realize(reply["graph"]))

    def test_no_state_effect_from_negation_or_unconfirmed_recipient(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                session = Engine().session(arm)
                result = session.turn("小王买了书，接着没送给小李。")
                self.assertEqual(result["status"], "RESOLVED")
                self.assertNotIn(("holding", "书"), session.relations)
                self.assertEqual({event["predicate"] for event in session.assertions.values()}, {"buy"})
                fake = Engine().session(arm)
                result = fake.turn("小王买了书，接着送给了王子瑜。")
                self.assertNotEqual(result["status"], "RESOLVED")
                self.assertNotIn(("holding", "书"), fake.relations)

    def test_repair_propagates_and_preserves_unrelated_facts(self):
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                session = Engine().session(arm)
                for text in ("小王把苹果放进盒子。", "盒子在教室。", "书在教室。"):
                    self.assertEqual(session.turn(text)["status"], "RESOLVED")
                self.assertEqual(session.turn("苹果在哪里？")["answer"], "盒子，进而在教室")
                repair = session.turn("不对，盒子在办公室。")
                self.assertEqual(repair["trace"]["correction"]["previous_locations"], ("教室",))
                self.assertEqual(session.turn("苹果在哪里？")["answer"], "盒子，进而在办公室")
                self.assertEqual(session.turn("书在哪里？")["answer"], "教室")
                self.assertFalse(repair["state"]["verified_world_write"])

    def test_long_coverage_bounds_without_assertion(self):
        x = Engine()
        text = "小明吃苹果。" * 34
        answer = x.session("b", 8192).turn(text)
        self.assertEqual(answer["status"], "PARTIAL")
        self.assertEqual(answer["trace"]["segments"][-1]["normalized_span"][1], len(text))
        self.assertEqual(answer["trace"]["segments"][-1]["reason"], "document_budget")
        self.assertEqual(answer["state"]["revision_after"], 0)
        self.assertIsNone(realize(answer["graph"]))
        document = x.parse("小红在办公室。" * 30, "b", budget=8192)
        self.assertEqual(document["status"], "RESOLVED")
        self.assertEqual(len(document["graph"]["segments"]), 30)
        self.assertEqual(realize(document["graph"]).count("。"), 30)

    def test_reported_event_does_not_supply_local_series(self):
        for arm in ("a", "b"):
            session = Engine().session(arm)
            result = session.turn("据说小王买了书，接着送给了小李。")
            self.assertNotIn(("holding", "书"), session.relations)
            self.assertFalse(result["state"]["verified_world_write"])
