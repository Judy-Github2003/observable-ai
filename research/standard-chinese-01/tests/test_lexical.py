"""Codex, 2026-12-03. Raw boundary, ambiguity, unknown and weight-search regressions."""
from pathlib import Path
import json
import tempfile
import unittest

from stcn.lexical import Lexicon
from stcn.segment import lattice, score, segment


class LexicalTests(unittest.TestCase):
    def setUp(self):
        self.lexicon = Lexicon()
        self.addCleanup(self.lexicon.close)

    def test_teacher_tokens_preserve_raw_coordinates_and_ambiguous_pos(self):
        tokens = [{"id":"t9","text":"在","start":2,"end":3}]
        seen, = self.lexicon.annotate(tokens)
        self.assertEqual({x["pos"] for x in seen["senses"]},{"ADP","VERB"})
        self.assertEqual({x["semantic_type"] for x in seen["senses"]},{None,"event"})
        self.assertNotIn("pos",seen)
        self.assertEqual((seen["id"],seen["start"],seen["end"]),("t9",2,3))

    def test_injected_pos_does_not_grant_semantic_type(self):
        word = {"id":"t1","text":"苹果","start":0,"end":2,"pos":"VERB"}
        forced, = self.lexicon.annotate([word],forced_pos=True)
        a, = self.lexicon.annotate([word])
        self.assertEqual(forced["senses"][0]["source"],"STCN01-TEACHER-POS")
        self.assertIsNone(forced["senses"][0]["semantic_type"])
        self.assertEqual(a["best_pos"],"NOUN")

    def test_unknown_proper_shape_is_not_an_authorized_entity(self):
        person, = self.lexicon.lookup("小周")
        self.assertEqual(person["confidence"],"provisional")
        self.assertEqual(self.lexicon.lookup("小苹果"),())
        self.assertEqual(self.lexicon.lookup("龘鱻"),())
        paths = segment("龘鱻",self.lexicon)
        self.assertTrue(all(t["senses"][0]["semantic_type"] is None for t in paths[0]["tokens"]))

    def test_raw_space_punctuation_and_decimal_arcs(self):
        text = " 购买 12．5元。 "
        paths = segment(text,self.lexicon)
        self.assertEqual([t["text"] for t in paths[0]["tokens"]],["购买","12．5","元","。"])
        for path in paths:
            self.assertEqual(set(i for t in path["tokens"] for i in range(t["start"],t["end"])),
                             {i for i,ch in enumerate(text) if not ch.isspace()})
            for t in path["tokens"]:
                self.assertEqual(t["text"],text[t["start"]:t["end"]])
        self.assertTrue(any(edge.text == "．" for edge in lattice(text,self.lexicon)[6]))

    def test_alternative_and_update_actually_change_regenerated_top_path(self):
        before = segment("正在阅读",self.lexicon,k=4)
        self.assertEqual([t["text"] for t in before[0]["tokens"]],["正在","阅读"])
        fitted = {"pair:ADV>ADP":3.}
        after = segment("正在阅读",self.lexicon,weights=fitted,k=4)
        self.assertEqual([t["text"] for t in after[0]["tokens"]],["正","在","阅读"])
        self.assertEqual(after[0]["score"],score(after[0]["features"],fitted))
        self.assertEqual(segment("正在阅读",self.lexicon,k=4),before)

    def test_ud_observations_cannot_be_mislabeled_test(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"sidecar.json"
            path.write_text(json.dumps({"schema":"stcn.ud-lex.v1","split":"test","forms":{}}),
                            encoding="utf8")
            with self.assertRaisesRegex(ValueError,"train-only"):
                Lexicon(ud_index=path)

    def test_declared_limits_are_reported_as_bounded(self):
        with self.assertRaisesRegex(ValueError,"declared"):
            segment("小河边散步",self.lexicon,max_chars=3)
        with self.assertRaisesRegex(ValueError,"beam"):
            segment("小河边散步",self.lexicon,k=9,beam=8)
        self.assertTrue(segment("小河边散步",self.lexicon)[0]["trace"]["bounded"])


if __name__ == "__main__":
    unittest.main()
