"""Auditable SC01 grammar controls on the native GE03 chart. Codex, 2026-12-01."""

from itertools import chain
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.with_name("semantic-foundation-01")) not in sys.path:
    sys.path.insert(0, str(ROOT.with_name("semantic-foundation-01")))

from sfo.inject import chart_module
from sfo.runtime_lexicon import LexicalClasses
from sco.grammar import compile_grammar, entries, install_lexical


class GrammarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = next((parent for parent in ROOT.parents if parent.name == "build"), Path("."))
        fallback = root / "grammar-engine-03/worktree/experiments/grammar-engine-03/student"
        native = Path(os.environ.get("SC01_GE03_ROOT", fallback))
        if not (native / "chart.py").is_file():
            raise RuntimeError("SC01_GE03_ROOT is required to execute the pinned GE03 Chart")
        cls.chart = chart_module(native)
        cls.lexicon = LexicalClasses(cls.chart)
        cls.entries = entries()
        cls.grammar = compile_grammar(cls.chart, cls.entries)

    @classmethod
    def parse(cls, text, grammar=None):
        lattice = chain(cls.lexicon.lattice(text), install_lexical(cls.chart, text))
        rules = cls.grammar if grammar is None else grammar
        return cls.chart.parse(text, lattice, rules, roots=("S", "NP", "VP", "MORPH", "R"))

    def parse_value(self, text):
        row = self.parse(text)
        self.assertEqual("OK", row["status"], text)
        return row["semantic_ir"]["data"]

    def test_real_class_contract_provenance(self):
        keys = [row["grammar_id"] for row in self.entries]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({item.DEFINITION.id for item in self.grammar}, set(keys))
        authored = [row for row in self.entries if row["origin"] == "SC01"]
        fingerprints = {(row["lhs"], tuple(row["slots"]), row["def_id"], repr(sorted(row["params"].items())))
                        for row in authored}
        self.assertEqual(len(fingerprints), len(authored))
        self.assertGreaterEqual(len(self.grammar), 200)

    def test_calendar_precision_invalid_date_and_scope(self):
        row = self.parse_value("2032年2月29日李四读书")
        self.assertEqual("2032年2月29日", row["time"])
        self.assertEqual("李四", row["body"]["roles"]["reader"]["id"])
        self.assertEqual("day", row["anchor"]["precision"])
        self.assertNotEqual("OK", self.parse("2031年2月29日李四读书")["status"])
        self.assertEqual("year", self.parse_value("2031年李四读书")["anchor"]["precision"])

    def test_negation_preserves_proposition_and_scope(self):
        row = self.parse_value("张三不是老师")
        self.assertEqual("NEGATION", row["operator"])
        self.assertEqual("CLASSIFY", row["body"]["relation"])
        self.assertEqual("老师", row["body"]["roles"]["class_description"]["id"])
        rhetoric = self.parse_value("张三不知道李四打开盒子")
        self.assertEqual("ATTITUDE_NOT_COMPLEMENT", rhetoric["scope"])
        self.assertEqual("张三", rhetoric["body"]["holder"]["id"])

    def test_role_constraints_in_real_chart(self):
        row = self.parse_value("信由小红写")
        self.assertEqual("小红", row["roles"]["writer"]["id"])
        self.assertEqual("信", row["roles"]["theme"]["id"])
        self.assertNotEqual("OK", self.parse("信由盒子写")["status"])
        row = self.parse_value("张三替小红买书")
        self.assertEqual("小红", row["adjuncts"]["beneficiary"]["id"])
        self.assertNotEqual("OK", self.parse("张三替杯子买书")["status"])

    def test_placement_aspect_does_not_compete_with_stative_sentence_particle(self):
        row = self.parse_value("小王把书放在桌上了")
        self.assertEqual("EVENT", row["kind"])
        self.assertEqual("PERFECTIVE", row["aspect"])
        self.assertEqual("CHANGE_OF_STATE", self.parse_value("盒子很大了")["operator"])

    def test_partial_reference_rigorous_location(self):
        row = self.parse_value("杯子在木匣旁边")
        self.assertEqual("木匣", row["roles"]["location"]["anchor_id"])
        self.assertEqual("BESIDE", row["roles"]["location"]["region"])
        self.assertEqual("杯子", row["roles"]["entity"]["id"])
        self.assertNotEqual("OK", self.parse("杯子在小明里面")["status"])

    def test_phrase_identity_retains_modifying_phrase(self):
        row = self.parse_value("张三喜欢红苹果")
        self.assertEqual("苹果", row["roles"]["stimulus"]["head"])
        self.assertEqual("红苹果", row["roles"]["stimulus"]["id"])

    def test_distinct_surfaces_do_not_manufacture_two_readings(self):
        self.assertNotEqual("OK", self.parse("小李是学生还是学生")["status"])
        row = self.parse_value("小李打开盒子还是张三读书")
        self.assertEqual("ALTERNATIVE", row["operator"])
        self.assertEqual("ALTERNATIVE", row["body"]["relation"])

    def test_deictic_role_is_indexical_not_guessed_referent(self):
        row = self.parse_value("我打开盒子")
        self.assertEqual("SPEAKER", row["roles"]["actor"]["id"])
        self.assertEqual("speaker", row["roles"]["actor"]["deixis"])
        row = self.parse_value("你打开盒子")
        self.assertEqual("ADDRESSEE", row["roles"]["actor"]["id"])

    def test_revoke_changes_only_matching_construction(self):
        copy = tuple(rule for rule in self.grammar if rule.DEFINITION.id != "OA:SC01:G:dated-full-clause")
        text = "2032年2月29日李四读书"
        self.assertEqual("OK", self.parse(text)["status"])
        self.assertNotEqual("OK", self.parse(text, copy)["status"])
        self.assertEqual(self.parse("李四读书")["semantic_ir"], self.parse("李四读书", copy)["semantic_ir"])


if __name__ == "__main__":
    unittest.main()

