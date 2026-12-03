"""Codex, 2026-12-03. Public acceptance probes and intervention controls for SSE structure."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sse.assets import open_student
from sse.cores import realize, structure_fingerprint
from sse.reduction import action_senses, reduce_concepts
from sse.runtime import predict


def case(text):
    words = text.split()
    return {"id": "core-test", "text": "".join(words), "tokens": words}


class StudentCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        cls.addClassCleanup(cls.stack.close)
        cls.lex, cls.weights, _ = cls.stack.enter_context(open_student(portable=True))

    def answer(self, words, **settings):
        return predict(case(words), self.lex, self.weights, **settings)

    def test_inherited_hit_projection_for_active_and_passive(self):
        variants = ["我 殴打 了 小张", "我 击打 了 小张", "我 暴打 了 小张", "我 狠狠 地 打 了 小张", "小张 被 我 打 了"]
        for sentence in variants:
            with self.subTest(sentence=sentence):
                result = self.answer(sentence)
                self.assertEqual(result["admission"]["status"], "ACCEPT")
                core = result["cores"][0]
                action, = result["abstractions"]
                self.assertEqual(action["base_concept"], "打")
                self.assertEqual(core["role_mentions"]["agent"]["head"], "我")
                self.assertEqual(core["role_mentions"]["theme"]["head"], "小张")
                self.assertTrue(action["evidence"])
                self.assertTrue(result["realization"]["valid"])
        self.assertEqual(core["subject"]["head"], "小张")
        self.assertEqual(core["objects"], [])
        self.assertEqual(action["residual"]["voice"], "passive")
        own = self.answer("我 狠狠 地 打 了 小张")["abstractions"][0]
        self.assertEqual(own["residual"]["overt_degree"], ["狠狠地"])

    def test_role_negative_and_interventional_reduction(self):
        source = self.answer("我 暴打 了 小张")
        core = deepcopy(source["cores"][0])
        variant = self.answer("我 暴打 了 小张", disabled=("sse.reduce.hit-person.暴打",))
        restored = self.answer("我 暴打 了 小张")
        self.assertEqual(variant["admission"], source["admission"])
        self.assertEqual(variant["cores"], source["cores"])
        self.assertIsNone(variant["abstractions"][0]["base_concept"])
        self.assertEqual(variant["abstractions"][0]["candidates"][0]["reason"], "CONTRACT_DISABLED")
        self.assertEqual(restored["abstractions"], source["abstractions"])
        core["predicate"]["head"] = "打"
        core["predicate"]["sense_candidates"] = action_senses("打")
        core["role_mentions"]["theme"].update(head="电话", text="电话", semantic_types=["device"])
        # Explicit phone meaning control uses hand-authored reduction inputs. It
        # does not supply a parsing answer to the student arm above.
        decision, = reduce_concepts([], [core], [])
        self.assertIsNone(decision["base_concept"])
        self.assertEqual(decision["candidates"][0]["reason"], "THEME_NOT_LICENSED_FOR_SENSE")

    def test_scopes_and_explicit_owner_unknown(self):
        condition = self.answer("如果 我 买 桂花 ， 那么 小李 会 收到 桂花")
        self.assertEqual(condition["admission"]["status"], "ACCEPT")
        self.assertEqual({core["scope"] for core in condition["cores"]}, {"conditional"})
        self.assertTrue(all(core["commitment"] == "non_asserted" and not core["verified_fact"]
                            for core in condition["cores"]))
        scopes = {node["id"]: node for node in condition["scopes"]}
        self.assertIn("modal", {scopes[ref]["kind"] for ref in condition["cores"][1]["scope_ids"]})
        for phrase, expected in [("我 想 买 桂花", "volition"), ("我 没 买 桂花", "negated")]:
            core, = self.answer(phrase)["cores"]
            self.assertEqual((core["scope"], core["commitment"]), (expected, "non_asserted"))
        unknown = self.answer("小李 在 归属 未知 的 家 里")
        self.assertEqual(unknown["admission"]["status"], "ACCEPT")
        item, = [item for item in unknown["unknowns"] if item.get("slot") == "owner"]
        self.assertIsNone(item["value"])
        self.assertTrue(item["explicit"])
        self.assertEqual(unknown["cores"][0]["role_mentions"]["location"]["head"], "家")

    def test_relative_attachment_and_reparse(self):
        row = case("小王 昨天 购买 的 两 个 红色 苹果 被 小李 放置 在 了 桌子 上")
        result = predict(row, self.lex, self.weights)
        self.assertEqual(result["admission"]["status"], "ACCEPT")
        placement, purchase = result["cores"]
        self.assertEqual(placement["role_mapping"]["theme"], purchase["role_mapping"]["theme"])
        self.assertEqual(purchase["scope"], "embedded_relative")
        self.assertEqual(placement["role_mentions"]["agent"]["head"], "小李")
        self.assertIn(("苹果", "quantity", "两个"), {(m["target_head"], m["kind"], m["value"]) for m in result["modifiers"]})
        self.assertIn(("购买", "time", "昨天"), {(m["target_head"], m["kind"], m["value"]) for m in result["modifiers"]})
        recomposition = result["realization"]
        self.assertEqual(recomposition["normalized_sentence"], row["text"])
        rebuilt = {"text": recomposition["normalized_sentence"], "id": "rebuild",
                   "tokens": [piece["literal"] for piece in recomposition["pieces"] if piece["kind"] == "token"]}
        reparse = predict(rebuilt, self.lex, self.weights)
        self.assertEqual(structure_fingerprint(reparse), recomposition["structure_fingerprint"])
        corrupt = deepcopy(result["tokens"])
        corrupt[1]["surface"] = "明天"
        self.assertFalse(realize(result["raw_text"], corrupt, result["syntax"], result)["valid"])


if __name__ == "__main__":
    unittest.main()
