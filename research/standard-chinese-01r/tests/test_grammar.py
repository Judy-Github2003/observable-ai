"""Codex, 2026-12-03. Strict grammar, replay and retention regression tests."""
from copy import deepcopy
import unittest

from stcn.lexical import Lexicon

from sse.grammar import analyze, make_reference, rule_registry, validate_syntax


def tokens(words, competing=None):
    lex = Lexicon()
    start = 0
    output = []
    for word in words.split():
        senses = list(lex.lookup(word))
        senses.extend({"pos": pos, "type": typ, "source": "test-ambiguous-source"}
                      for pos, typ in (competing or {}).get(word, ()))
        output.append({"surface": word, "span": [start, start + len(word)], "sense_candidates": senses})
        start += len(word)
    return output


def root(result):
    syntax = result["syntax"]
    return next(n for n in syntax["nodes"] if n["id"] == syntax["root"])


class GrammarTest(unittest.TestCase):
    def test_claims_and_rejects_missing_mandatory_arguments(self):
        for phrase, expected in (
            ("小王 的 苹果", "REJECT"), ("吃 了 小王 的 苹果", "REJECT"),
            ("我 吃 了 小王 的 苹果", "ACCEPT"), ("这 是 小王 的 苹果", "ACCEPT"),
            ("小王 睡觉", "ACCEPT"), ("小王 购买 了", "REJECT"), ("石头 购买 了 苹果", "ACCEPT"),
            ("小王 把 购买 了", "REJECT"), ("小王 了 苹果 购买", "REJECT"),
            ("小王 购买 然后 苹果", "REJECT"), ("小王 购买 苹果 却", "REJECT"),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(analyze(tokens(phrase))["admission"]["status"], expected)

    def test_no_predicate_after_irrelevant_nominal_source_hint(self):
        row = analyze(tokens("床 前 明月 光", {"光": (("ADJ", None),), "前": (("ADV", "time"),)}))
        self.assertEqual(row["admission"]["reason_codes"], ["NO_OVERT_PREDICATE"])

    def test_existential_localizer_under_ambiguous_source_hint(self):
        row = analyze(tokens("床 前 有 明月 的 光", {"前": (("ADV", "time"),), "光": (("ADJ", None),)}))
        self.assertEqual(root(row)["features"]["frame"], "existential")
        self.assertIn("localizer", row["syntax"]["rule_ids"])
        self.assertNotIn("predicate-time", row["syntax"]["rule_ids"])

    def test_unknown_information_can_have_real_grammar(self):
        row = analyze(tokens("小李 在 归属 未知 的 家 里",
                             {"在": (("ADV", "time"),), "归属": (("ADV", None),)}))
        self.assertEqual(row["admission"]["status"], "ACCEPT")
        self.assertEqual(root(row)["features"]["frame"], "locative")
        self.assertIn("unknown-ownership", row["syntax"]["rule_ids"])

    def test_active_passive_and_disposal_roles(self):
        for sentence, expected in (
            ("我 殴打 了 小张", "active"), ("小张 被 我 打 了", "passive"), ("我 把 小张 打 了", "ba"),
        ):
            row = analyze(tokens(sentence))
            node = root(row)
            self.assertEqual(node["features"]["voice"], expected)
            nmap = {n["id"]: n for n in row["syntax"]["nodes"]}
            self.assertEqual(row["pos_selected"][nmap[node["bindings"]["agent"]]["head"]], "PRON")
            self.assertEqual(row["pos_selected"][nmap[node["bindings"]["theme"]]["head"]], "PROPN")

    def test_shared_relative_with_explicit_placement(self):
        row = analyze(tokens("小王 昨天 购买 的 两 个 红色 苹果 被 小李 放置 在 了 桌子 上"))
        self.assertTrue(row["syntax"]["coverage"]["complete"])
        self.assertEqual(row["admission"]["status"], "ACCEPT")
        self.assertEqual(root(row)["features"]["frame"], "placement")
        self.assertIn("relative-gap", row["syntax"]["rule_ids"])

    def test_negation_and_modal_are_not_accidentally_asserted_even_when_narrow(self):
        for sentence, scope in (("我 没 买 桂花", "negated"), ("我 想 买 桂花", "volition"),
                                ("小王 会 购买 苹果", "modal"), ("小王 不是 老师", "negated")):
            for retain in ("first", "ranked"):
                row = analyze(tokens(sentence, {"会": (("ADV", "time"),), "想": (("ADV", None),)}),
                              width=1, retention=retain)
                self.assertEqual(row["admission"]["status"], "ACCEPT")
                self.assertEqual(root(row)["features"]["scope"], scope)

    def test_scope_wrap_for_quote_and_condition(self):
        conditional = analyze(tokens("如果 我 买 桂花 ， 那么 小李 会 收到 桂花"))
        self.assertEqual(root(conditional)["kind"], "CONDITION")
        self.assertIn("antecedent", root(conditional)["bindings"])
        quoted = analyze(tokens("老师 说 ： “ 他 看 书 。 ”"))
        self.assertEqual(root(quoted)["kind"], "QUOTE")
        unmatched = analyze(tokens("老师 说 ： “ 他 看 书 。 ’"))
        self.assertEqual(unmatched["admission"]["reason_codes"], ["UNBALANCED_QUOTATION"])

    def test_candidate_replacement_is_a_real_retention_operation(self):
        row = tokens("厨房 里 有 水壶 。", {
            "厨房": (("ADJ", "property"), ("NOUN", "location")),
            "里": (("NOUN", "location"),),
        })
        first = analyze(row, width=1, retention="first")
        ranked = analyze(row, width=1, retention="ranked")
        self.assertEqual(first["admission"]["status"], ranked["admission"]["status"])
        self.assertNotIn("localizer", first["syntax"]["rule_ids"])
        self.assertIn("localizer", ranked["syntax"]["rule_ids"])
        self.assertGreater(ranked["diagnostic"]["replaced"], 0)

    def test_d_direct_object_replay_and_negative_controls(self):
        tok = tokens("我 吃 苹果")
        ref = make_reference(tok, ("nominal-vp", ("nominal", (0, "N", "PRON")),
                                   ("object", ("verbal", (1, "VERB", "VERB")),
                                    ("nominal", (2, "N", "NOUN")))))
        self.assertEqual(validate_syntax(tok, ref), (True, None))
        direct = analyze(tok, syntax_object=ref, budget=1)
        self.assertEqual(direct["admission"]["status"], "ACCEPT")
        self.assertTrue(direct["diagnostic"]["bypassed_search"])
        mutation = deepcopy(ref)
        mutation["coverage"]["covered"].append(4)
        self.assertEqual(validate_syntax(tok, mutation)[1], "DERIVATION_METADATA_REPLAY_MISMATCH")
        mutation = deepcopy(ref)
        mutation["edges"].pop()
        self.assertEqual(validate_syntax(tok, mutation)[1], "EDGE_REPLAY_MISMATCH")
        mutation = deepcopy(ref)
        root({"syntax": mutation})["bindings"]["subject"] = root({"syntax": mutation})["bindings"]["object"]
        self.assertEqual(validate_syntax(tok, mutation)[1], "BINDING_REPLAY_MISMATCH")
        self.assertEqual(validate_syntax(tok, ref, disabled={"object"})[1], "DISABLED_REVIEWED_RULE")

    def test_budget_and_negative_rule_registry(self):
        row = analyze(tokens("我 吃 小王 的 苹果"), budget=1)
        self.assertTrue(row["diagnostic"]["exhausted"])
        self.assertEqual(row["admission"]["status"], "UNRESOLVED")
        registry = rule_registry()
        self.assertGreater(len(registry), 50)
        self.assertTrue(all(row["examples"]["positive"] and row["examples"]["negative"] for row in registry))


if __name__ == "__main__":
    unittest.main()
