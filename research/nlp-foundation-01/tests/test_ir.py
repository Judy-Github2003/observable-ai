"""IR and project mapping contract tests. Codex, 2026-12-01."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from convert import new_output, pinned_path
from nlpir import convert_span, identity, record, span, validate_semantics
from oa_mapping import goal_candidate, lexical_facets, role_matches, syntax_observations, teaching_draft


HERE = Path(__file__).resolve().parents[1]


class IRTests(unittest.TestCase):
    def setUp(self):
        self.item = json.loads((HERE / "examples/synthetic_lending_ir.json").read_bytes())

    def test_schema_and_examples(self):
        from jsonschema import Draft202012Validator, FormatChecker
        inputs = {
            "nlp_ir": ["synthetic_lending_ir.json"],
            "resource_manifest": [],
            "role_crosswalk": ["role_crosswalk_candidate.json"],
        }
        for name, examples in inputs.items():
            with self.subTest(name=name):
                schema = json.loads((HERE / "schemas" / f"{name}.schema.json").read_bytes())
                Draft202012Validator.check_schema(schema)
                validator = Draft202012Validator(schema, format_checker=FormatChecker())
                for example in examples:
                    validator.validate(json.loads((HERE / "examples" / example).read_bytes()))
        validate_semantics(self.item)

    def test_offsets_do_not_split_unicode(self):
        text = "借借，😀e\u0301臺"
        cases = [
            (2, 2, "unicode_codepoint", 1, True, (1, 2)),
            (9, 13, "utf8_byte", 0, False, (3, 4)),
            (3, 4, "utf16_code_unit", 0, True, (3, 4)),
            (5, 7, "utf16_code_unit", 0, False, (4, 6)),
            (6, 7, "unicode_codepoint", 0, False, (6, 7)),
        ]
        for start, end, unit, base, inclusive, expected in cases:
            self.assertEqual(convert_span(text, start, end, unit=unit, base=base,
                                          inclusive_end=inclusive), span(*expected))
        with self.assertRaisesRegex(ValueError, "splits a Unicode"):
            convert_span(text, 3, 4, unit="utf16_code_unit")
        with self.assertRaises(ValueError):
            convert_span(text, 0, 100, unit="unicode_codepoint")

    def test_corrupt_references_or_alignment_fail(self):
        item = copy.deepcopy(self.item)
        item["dependencies"][0]["head_id"] = "not-in-tokens"
        with self.assertRaisesRegex(ValueError, "dangling"):
            validate_semantics(item)
        item = copy.deepcopy(self.item)
        item["tokens"][0]["span"] = span(1, 3)
        with self.assertRaisesRegex(ValueError, "surface"):
            validate_semantics(item)
        item = copy.deepcopy(self.item)
        item["predicates"][0]["argument_ids"].pop()
        with self.assertRaisesRegex(ValueError, "argument links"):
            validate_semantics(item)
        item = copy.deepcopy(self.item)
        item["provenance"]["license_lineage"].clear()
        with self.assertRaisesRegex(ValueError, "license lineage"):
            validate_semantics(item)

    def test_deterministic_namespaces_and_null_source_text(self):
        source = {"source_id": "TEST", "version": "21", "language": "zh", "data_license": "sample"}
        file = {"path": "test.txt", "sha256": "a" * 64}
        result = record(source, file, "a/b", "lexical_sense", {"fields": ["a", "b"]})
        self.assertIsNone(result["document"]["text"])
        self.assertIsNone(result["document"]["text_sha256"])
        self.assertNotEqual(identity("a", "b"), identity("a/b"))
        self.assertNotEqual(record(source, file, "a/b", "synset", {})["document"]["document_id"],
                            result["document"]["document_id"])
        validate_semantics(result)
        self.assertEqual(result, record(source, file, "a/b", "lexical_sense", {"fields": ["a", "b"]}))

    def test_goal_candidates_never_executable_and_check_scope(self):
        query_scope = {"intent": "QUERY", "commitment": "RESOLVED"}
        args = (self.item, "TestRead", "demo", {"subject": "a"})
        preview = goal_candidate(*args, scope=query_scope)
        self.assertEqual(preview["status"], "CANDIDATE")
        self.assertFalse(preview["executable"])
        self.assertEqual(goal_candidate(*args, scope=query_scope,
                                        semantic_alternatives=2)["status"], "AMBIGUOUS")
        self.assertEqual(goal_candidate(*args, scope={"intent": "ASSERT"})["status"], "REJECTED")
        self.assertEqual(goal_candidate(*args, scope={"intent": "QUERY"})["status"], "UNKNOWN")
        self.item["goal_candidates"].append(preview)
        validate_semantics(self.item)
        preview["executable"] = True
        with self.assertRaisesRegex(ValueError, "unexecutable"):
            validate_semantics(self.item)
        self.item["operators"].append({"type": "QUOTATION"})
        self.assertEqual(goal_candidate(*args, scope=query_scope)["status"], "REJECTED")

    def test_roles_are_contextual_and_ambiguous(self):
        one = json.loads((HERE / "examples/role_crosswalk_candidate.json").read_bytes())
        candidate = {"scheme": "PropBank", "source_role_id": "ARG0"}
        self.assertEqual(role_matches(candidate, {}, [one])["status"], "UNKNOWN")
        one["scope"] = {"roleset": "sample.01"}
        self.assertEqual(role_matches(candidate, {"roleset": "sample.01"}, [one])["status"], "CANDIDATE")
        self.assertEqual(role_matches(candidate, {"roleset": "sample.02"}, [one])["status"], "UNKNOWN")
        two = copy.deepcopy(one)
        two.update(mapping_id="another")
        self.assertEqual(role_matches(candidate, {"roleset": "sample.01"}, [one, two])["status"],
                         "AMBIGUOUS")
        self.assertEqual(role_matches({**candidate, "scheme": "UD"}, {"roleset": "sample.01"},
                                      [one])["status"], "UNKNOWN")

    def test_static_mappings_remain_review_only(self):
        self.item["record_kind"] = "frame_schema"
        candidate, = lexical_facets(self.item)
        self.assertFalse(candidate["executable"])
        self.assertEqual(candidate["family"], "event_frame")
        self.assertTrue(all(x["target"] == "GRAMMAR_OBSERVATION"
                            for x in syntax_observations(self.item)))
        self.assertEqual(teaching_draft([candidate])["def_mapping"]["status"], "UNMAPPED")
        draft = teaching_draft([candidate], reviewed_native_ref={"id": "def.sample"})
        self.assertEqual(draft["def_mapping"]["status"], "REUSE_REVIEW")
        self.assertFalse(draft["def_mapping"]["executable"])

    def test_atomic_output_requires_new_target_and_rolls_back_on_failure(self):
        with TemporaryDirectory() as name:
            out = Path(name) / "normalized"
            with self.assertRaisesRegex(ValueError, "test interruption"):
                with new_output(out) as staging:
                    (staging / "partial.jsonl").write_bytes(b"partial")
                    raise ValueError("test interruption")
            self.assertFalse(out.exists())
            with new_output(out) as staging:
                with self.assertRaises(FileExistsError):
                    with new_output(out):
                        self.fail("concurrent publisher entered")
                (staging / "receipt.json").write_bytes(b"{}")
            self.assertEqual((out / "receipt.json").read_bytes(), b"{}")
            with self.assertRaises(FileExistsError):
                with new_output(out):
                    self.fail("existing published output reopened")

    def test_alternative_entities_have_distinct_goal_ids(self):
        query_scope = {"intent": "QUERY", "commitment": "RESOLVED"}
        first = goal_candidate(self.item, "Test", "entity1", {"object": "x"}, scope=query_scope)
        second = goal_candidate(self.item, "Test", "entity2", {"object": "x"}, scope=query_scope)
        self.assertNotEqual(first["candidate_id"], second["candidate_id"])
        self.item["goal_candidates"].extend([first, second])
        validate_semantics(self.item)

    def test_reject_changed_input_and_traversal(self):
        with TemporaryDirectory() as name:
            raw = Path(name).resolve()
            (raw / "data").write_bytes(b"abc")
            with self.assertRaisesRegex(ValueError, "frozen manifest"):
                pinned_path(raw, {"path": "data", "bytes": 3, "sha256": "0" * 64})
            with self.assertRaisesRegex(ValueError, "escapes raw"):
                pinned_path(raw, {"path": "../other"})


if __name__ == "__main__":
    unittest.main()
