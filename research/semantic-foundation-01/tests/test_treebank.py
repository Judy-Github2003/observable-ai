"""Offset and provenance regression tests for the OA-Treebank adapter. Codex, 2026-12-01."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sfo.treebank import file_record, load_syntax, split_collisions, ud_records, validate_sentence


def node(number, form, head="0", relation="root", misc="_", enhanced="_"):
    return f"{number}\t{form}\t_\tX\t_\t_\t{head}\t{relation}\t{enhanced}\t{misc}"


def sentence(identifier, text, *rows, metadata=()):
    return "\n".join([f"# sent_id = {identifier}", f"# text = {text}", *metadata, *rows]) + "\n\n"


class TreebankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load_syntax()

    def convert(self, contents, identifier="SYNTHETIC-FIXTURE", split="DEV", name="test.conllu"):
        with TemporaryDirectory() as root:
            path = Path(root) / name
            path.write_text(contents, encoding="utf-8")
            source = {"source_id": identifier, "version": "fixture-1", "language_profiles": ["zh-Hans"],
                      "rights": {"attribution": ["Codex synthetic adapter fixture"]}, "genres": []}
            return list(ud_records(path, source, file_record(path), split, self.adapter))

    def test_exact_half_open_offsets_and_no_normalization(self):
        raw = "𠮷红红🧪e\u0301Ａ"
        units = ["𠮷", "红", "红", "🧪", "e\u0301", "Ａ"]
        tokens = [node(i, form) for i, form in enumerate(units, 1)]
        row, error = self.convert(sentence("unicode", raw, *tokens))[0]
        self.assertIsNone(error)
        self.assertEqual(raw, row["raw_text"])
        self.assertEqual([(0, 1), (1, 2), (2, 3), (3, 4), (4, 6), (6, 7)],
                         [(entry["span"]["start"], entry["span"]["end"]) for entry in row["views"]["tokens"]])
        self.assertEqual("NOT_ANNOTATED", row["views"]["view_status"]["frames"])
        self.assertIsNone(row["views"]["frames"])
        validate_sentence(row)
        row["views"]["tokens"][1]["span"]["end"] = 3
        with self.assertRaisesRegex(ValueError, "span surface differs"):
            validate_sentence(row)

    def test_unalignable_mwt_children_and_empty_node(self):
        rows = ["1-2\t不可\t_\t_\t_\t_\t_\t_\t_\t_", node(1, "不", "2", "advmod"), node(2, "能"),
                node("2.1", "去", "_", "_", enhanced="2:dep:subtype")]
        observation, error = self.convert(sentence("graph", "不可", *rows))[0]
        self.assertIsNone(error)
        tokens = observation["views"]["tokens"]
        self.assertEqual(["multiword_token", "word", "word", "empty_node"], [token["node_kind"] for token in tokens])
        self.assertTrue(all(token["span"] is None for token in tokens[1:]))
        edge = observation["views"]["dependencies"][-1]
        self.assertEqual(("2.1", "2", "dep:subtype", "HEAD_TO_DEPENDENT"),
                         (edge["dependent_id"], edge["head_id"], edge["source_relation"], edge["origin"]["native_direction"]))
        validate_sentence(observation)

    def test_native_document_and_source_id_collision(self):
        first = sentence("same", "字", node(1, "字"), metadata=("# newdoc id = doc-A",))
        second = sentence("same", "句", node(1, "句"))
        third = sentence("seq", "后", node(1, "后"), metadata=("# newdoc",))
        emitted = [row for row, _ in self.convert(first + second + third)]
        self.assertEqual(emitted[0]["document_id"], emitted[1]["document_id"])
        self.assertNotEqual(emitted[2]["document_id"], emitted[1]["document_id"])
        self.assertNotEqual(emitted[0]["sentence_id"], emitted[1]["sentence_id"])
        self.assertIn("DUPLICATE_SENT_ID", emitted[1]["notes"])
        self.assertEqual("same", emitted[1]["views"]["source_native"]["native_sentence_id"])

    def test_invalid_head_quarantines_without_merging_sentences(self):
        contents = sentence("err", "试", node(1, "试", "9", "dep")) + sentence("ok", "好", node(1, "好"))
        (bad, error), (good, second_error) = self.convert(contents)
        self.assertIsNone(bad)
        self.assertRegex(error["error"], "missing or incompatible head")
        self.assertIsNone(second_error)
        self.assertEqual("好", good["raw_text"])

    def test_folded_collision_flags_both_without_editing_native_splits(self):
        first = self.convert(sentence("a", "Ａ？", node(1, "Ａ？")), split="TRAIN", name="training.conllu")[0][0]
        second = self.convert(sentence("b", "a", node(1, "a")), split="TEST")[0][0]
        summary = split_collisions([first, second])
        self.assertEqual(1, summary["FOLDED_TEXT"]["cross_split_groups"])
        self.assertEqual(0, summary["EXACT_TEXT"]["cross_split_groups"])
        self.assertEqual(2, summary["excluded_from_mixed_split_evaluation"])
        self.assertEqual(["TRAIN", "TEST"], [first["split"], second["split"]])

    def test_pedagogical_construction_projects_only_native_span(self):
        contents = sentence("sample", "大树", node(1, "大", 2, "amod", "Grammar_Target=Yes"), node(2, "树"),
                            metadata=("# structure = ATTRIBUTE + HEAD", "# level = A1", "# url = https://example.org/chapter"))
        row, error = self.convert(contents, identifier="UD-CHINESE-BEGINNER", split="TEST")[0]
        self.assertIsNone(error)
        construction = row["views"]["constructions"][0]
        self.assertEqual("NATIVE_CHAPTER_URI", row["source_refs"][0]["document_basis"])
        self.assertEqual("ATTRIBUTE + HEAD", construction["origin"]["native_label"])
        self.assertEqual(["1"], [token["token_id"] for token in construction["targets"]])
        self.assertIsNone(row["views"]["operators"])
        validate_sentence(row)


if __name__ == "__main__":
    unittest.main()
