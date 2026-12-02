"""Codex, 2026-12-03. Exercise token structure and cross-phrase grammar controls."""
import unittest

from stcn.grammar import parse, registry


def tokens(*terms):
    rows = []
    pos = 0
    for index, (text, *senses) in enumerate(terms):
        rows.append({"text":text,"start":pos,"end":pos+len(text),"id":f"t{index}",
                     "senses":[{"pos":tag} for tag in senses]})
        pos += len(text)
    return rows


class OvertGrammarTests(unittest.TestCase):
    def test_nested_quantifier_and_modifier_are_real_nodes(self):
        data = tokens(("三","NUM"),("个","NOUN"),("新的","ADJ"),("文件","NOUN"))
        forest = parse(data)
        root = forest["nodes"][forest["roots"][0]]
        self.assertEqual((root["category"],root["span"],root["head"]),("NP",[0,6],"t3"))
        self.assertIn("STCN01:quantified-np",{a["rule"] for a in forest["nodes"].values()})
        self.assertTrue(all(key in forest["nodes"] for key in root["children"]))

    def test_explicit_subject_and_wrong_pos_compete_before_role_binding(self):
        data = tokens(("老师","NOUN"),("购买","VERB"),("苹果","NOUN"),("。","PUNCT"))
        self.assertEqual(parse(data,("购买",))["status"],"COMPLETE_SYNTAX")
        data[1]["pos"]="NOUN"
        self.assertNotEqual(parse(data,("购买",))["status"],"COMPLETE_SYNTAX")

    def test_d_constraints_read_words_and_arcs_without_semantic_role(self):
        data = tokens(("老师","NOUN"),("阅读","VERB"),("课本","NOUN"))
        sound = [{"head":"t1","dependent":"t0","relation":"nsubj"}]
        wrong = [{"head":"t2","dependent":"t0","relation":"nsubj"}]
        a,b = parse(data,syntax_hint=sound),parse(data,syntax_hint=wrong)
        self.assertGreater(a["hint_receipt"]["matched"].get("nsubj",0),0)
        self.assertGreater(b["hint_receipt"]["rejected"].get("nsubj",0),0)
        self.assertEqual(a["status"],"COMPLETE_SYNTAX")
        self.assertNotEqual(b["status"],"COMPLETE_SYNTAX")

    def test_passive_clause_preserves_two_components(self):
        data = tokens(("花瓶","NOUN"),("被","ADP"),("学生","NOUN"),
                      ("移动","VERB"),("到","ADP"),("柜台","NOUN"),("。","PUNCT"))
        forest = parse(data)
        ops = {node["operation"] for node in forest["nodes"].values()}
        self.assertIn("passive",ops)
        self.assertIn("post-verbal-pp",ops)
        self.assertEqual(forest["status"],"COMPLETE_SYNTAX")

    def test_noun_phrase_ending_is_not_claim(self):
        data = tokens(("老师","NOUN"),("的","PART"),("书","NOUN"),("。","PUNCT"))
        forest = parse(data)
        self.assertEqual(forest["status"],"PHRASE")
        self.assertFalse(forest["clauses"])

    def test_budget_shaped_result_exposes_real_omission(self):
        data = tokens(("老师","NOUN"),("购买","VERB"),("苹果","NOUN"),("。","PUNCT"))
        limited = parse(data,max_nodes=2)
        self.assertLessEqual(len(limited["nodes"]),2)
        self.assertTrue(limited["limits"])

    def test_registry_keys_unique(self):
        rows = registry()
        self.assertEqual(len({row["id"] for row in rows}),len(rows))
        self.assertTrue(all(row["semantic_operations"] and row["negative_tests"] for row in rows))


if __name__ == "__main__":
    unittest.main()
