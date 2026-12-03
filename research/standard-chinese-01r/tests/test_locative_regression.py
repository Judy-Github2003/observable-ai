"""Codex, 2026-12-03. Regression for arguments lost by post-object locative attachment."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sse.assets import open_student
from sse.runtime import predict


class PostObjectLocationTest(unittest.TestCase):
    def test_location_extension_preserves_prior_bindings(self):
        words = ["我", "放", "书", "在", "桌子", "上", "。"]
        with open_student(portable=True) as (lexicon, weights, _):
            result = predict({"id": "post-object-location", "text": "".join(words), "tokens": words},
                             lexicon, weights)
        self.assertEqual(result["admission"]["status"], "ACCEPT")
        self.assertIn("post-object-location", result["syntax"]["rule_ids"])
        core = result["cores"][0]
        self.assertEqual(core["predicate"]["head"], "放")
        self.assertEqual(core["role_mentions"]["theme"]["head"], "书")
        self.assertEqual(core["role_mentions"]["location"]["text"], "桌子上")
        self.assertTrue(result["realization"]["valid"])
