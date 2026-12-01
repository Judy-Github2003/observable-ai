"""Span, native syntax and frame integrity checks. Codex, 2026-12-01."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from adapters import cfn, syntax
from nlpir import json_bytes, validate_semantics


SOURCE = {
    "source_id": "TEST-ONLY", "version": "0", "language": "zh-Hans",
    "data_license": "original author-created", "license_url": None,
}
FILE = {"path": "fixture.txt", "sha256": "a" * 64, "split": "test"}


def parse(loader, payload):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.txt"
        path.write_bytes(payload.encode("utf-8"))
        values = list(loader(path, SOURCE, FILE))
    for value in values:
        validate_semantics(value)
    return values


class SyntaxTests(unittest.TestCase):
    def test_exact_spans_with_repeated_forms_and_codepoints(self):
        rows = [
            "# sent_id = s1", "# text = 貓貓，𠀀 e\u0301",
            "1\t貓\t猫\tNOUN\tNN\tNumber=Sing\t2\tnsubj\t2:nsubj\tSpaceAfter=No",
            "2\t貓\t貓\tNOUN\tNN\t_\t0\troot\t0:root\tSpaceAfter=No",
            "3\t，\t_\tPUNCT\t_\t_\t2\tpunct\t2:punct\tSpaceAfter=No",
            "4\t𠀀\t_\tX\t_\t_\t2\tnmod\t2:nmod\t_",
            "5\te\u0301\t_\tX\t_\t_\t2\tnmod\t2:nmod\t_",
        ]
        fixture = "\r\n".join(rows) + "\r\n\r\n"
        result, = parse(syntax.load, fixture)
        self.assertEqual([x["span"]["start"] for x in result["tokens"]], [0, 1, 2, 3, 5])
        self.assertEqual(result["tokens"][-1]["span"]["end"], 7)
        self.assertEqual(result["tokens"][0]["feats"], {"Number": "Sing"})
        self.assertEqual(result["source_native"]["lines"], rows)
        self.assertEqual(len(result["dependencies"]), 10)
        self.assertEqual(result["arguments"], [])
        self.assertEqual(json_bytes(result), json_bytes(parse(syntax.load, fixture)[0]))

    def test_multiword_empty_and_enhanced_nodes(self):
        fixture = (
            "# sent_id = mwt\n# text = du chat\n"
            "1-2\tdu\t_\t_\t_\t_\t_\t_\t_\t_\n"
            "1\tde\tde\tADP\t_\t_\t3\tcase\t3:case\t_\n"
            "2\tle\tle\tDET\t_\t_\t3\tdet\t3:det\t_\n"
            "3\tchat\tchat\tNOUN\t_\t_\t0\troot\t0:root|3.1:conj\t_\n"
            "3.1\tchien\tchien\tNOUN\t_\t_\t_\t_\t3:conj\t_\n"
        )
        result, = parse(syntax.load, fixture)
        ids = {x["token_id"]: x for x in result["tokens"]}
        self.assertEqual(ids["1-2"]["span"]["end"], 2)
        self.assertIsNone(ids["1"]["span"])
        self.assertIsNone(ids["2"]["span"])
        self.assertEqual(ids["3"]["span"]["start"], 3)
        self.assertEqual(ids["3.1"]["alignment"], "EMPTY_NODE")
        self.assertTrue(any(a["head_id"] == "3.1" for a in result["dependencies"]))
        self.assertIn("UNALIGNED_MULTIWORD_COMPONENTS", {x["code"] for x in result["diagnostics"]})

    def test_partial_alignment_refuses_to_skip_an_unmatched_character(self):
        fixture = (
            "# sent_id = conflict\n# text = 错书书\n"
            "1\t书\t_\tNOUN\t_\t_\t0\troot\t_\t_\n"
            "2\t书\t_\tNOUN\t_\t_\t1\tdep\t_\t_\n"
        )
        result, = parse(syntax.load, fixture)
        self.assertEqual([t["span"] for t in result["tokens"]], [None, None])
        self.assertEqual(result["diagnostics"][0]["code"], "UNALIGNED_SURFACE_TAIL")
        self.assertEqual(len(result["dependencies"]), 2)

    def test_malformed_block_preserved_without_stopping_next_sentence(self):
        fixture = ("# sent_id = original\n# text = 字\n1\t字\n\n"
                   "# sent_id = original\n1\t字\t_\tNOUN\t_\t_\t0\troot\t_\t_\n")
        bad, good = parse(syntax.load, fixture)
        self.assertEqual(bad["status"], "ERROR")
        self.assertEqual(bad["source_native"]["lines"][-1], "1\t字")
        self.assertEqual(good["status"], "UNKNOWN")
        self.assertNotEqual(bad["document"]["document_id"], good["document"]["document_id"])
        self.assertIsNone(good["document"]["text"])
        self.assertEqual({x["code"] for x in good["diagnostics"]},
                         {"DUPLICATE_SENT_ID", "MISSING_SOURCE_TEXT"})


class FrameTests(unittest.TestCase):
    def test_inclusive_offsets_and_scoped_fe_reference(self):
        definition = [{"frame_name": "实验框架", "frame_ename": "Example", "frame_def": "原创定义",
                       "fes": [{"fe_abbr": "theme", "fe_name": "探测对象", "fe_def": "原创测试字段"}]}]
        fixture = [{"sentence_id": 9, "frame": "实验框架", "text": "苹😀苹。",
                    "target": {"start": 1, "end": 1, "pos": "v"},
                    "word": [{"start": 1, "end": 1, "pos": "v"}],
                    "cfn_spans": [{"start": 2, "end": 2, "fe_abbr": "theme",
                                   "fe_name": "探测对象", "extra": 8}]}]
        sentence, = parse(cfn.load_sentences, json.dumps(fixture))
        frame, = parse(cfn.load_frames, json.dumps(definition))
        self.assertEqual(sentence["tokens"][0]["form"], "😀")
        self.assertEqual(sentence["mentions"][1]["surface"], "苹")
        self.assertEqual(sentence["frames"][0]["elements"][0]["span"]["start"], 2)
        self.assertEqual(sentence["frames"][0]["elements"][0]["span"]["end"], 3)
        self.assertEqual(sentence["frames"][0]["elements"][0]["qualified_role_id"],
                         frame["knowledge"]["elements"][0]["qualified_role_id"])
        self.assertEqual(sentence["source_native"]["record"], fixture[0])
        self.assertEqual(sentence["goal_candidates"], [])

    def test_missing_frame_and_out_of_bounds_argument_are_unresolved(self):
        fixture = [{"sentence_id": "test-1", "frame": "实验框架", "text": "试😀",
                    "target": {"start": 1, "end": 1, "pos": "v"},
                    "cfn_spans": [{"start": 3, "end": 5, "fe_abbr": "role",
                                   "fe_name": "坏边界"}]},
                   {"sentence_id": "test-2", "text": "试😀",
                    "target": {"start": 1, "end": 1, "pos": "v"}}]
        first, second = parse(cfn.load_sentences, json.dumps(fixture))
        self.assertIsNone(first["frames"][0]["elements"][0]["span"])
        self.assertEqual(first["diagnostics"][0]["code"], "UNALIGNED_CFN_OFFSET")
        self.assertFalse(second["frames"])
        self.assertEqual(second["diagnostics"][0]["code"], "NO_LINKABLE_CFN_FRAME")


if __name__ == "__main__":
    unittest.main()
