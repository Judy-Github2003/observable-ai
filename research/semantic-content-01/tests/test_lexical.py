"""Contracts for real Class behavior and directional source identity. Codex, 2026-12-01."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json
import sqlite3

from sco.lexical import COW_RELATION, ILI_RELATION, LEXICAL_MATERIALIZER, LexicalSense, Lexicon, class_identity, file_sha, typed_category


def fixture(path):
    import importlib.util
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("sc01_build_lexical", root / "tools" / "build_lexical.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixture_lexemes = {
        "fixture-lexeme-1": ("栖木", ["栖木", "棲木"], "lexeme-source-1", {
            "source_id": "COW-1.1", "version": "1.1", "record_id": "fixture-lexeme-1", "rights_status": "FIXTURE_ONLY"}),
        "fixture-lexeme-2": ("栖木", ["栖木"], "lexeme-source-2", {
            "source_id": "COW-1.1", "version": "1.1", "record_id": "fixture-lexeme-2", "rights_status": "FIXTURE_ONLY"}),
    }
    fixture_senses = {
        "fixture-sense-1": ({"lexical_entry_id": "fixture-lexeme-1", "synset_id": "fixture-concept-1", "pos": "n"},
                            "sense-source-1", {"source_id": "COW-1.1", "version": "1.1",
                                               "record_id": "fixture-sense-1", "rights_status": "FIXTURE_ONLY"}),
        "fixture-sense-2": ({"lexical_entry_id": "fixture-lexeme-2", "synset_id": "fixture-concept-2", "pos": "a"},
                            "sense-source-2", {"source_id": "COW-1.1", "version": "1.1",
                                               "record_id": "fixture-sense-2", "rights_status": "FIXTURE_ONLY"}),
    }
    concepts = {f"fixture-concept-{num}": (
        {"definitions": [{"text": f"合成定義 {num}"}], "examples": [], "pos": pos},
        f"concept-source-{num}", {"source_id": "COW-1.1", "version": "1.1",
                                  "record_id": f"fixture-concept-{num}", "rights_status": "FIXTURE_ONLY"},
    ) for num, pos in ((1, "n"), (2, "a"))}
    edges = {
        (COW_RELATION, "hypernym", "fixture-concept-1", "fixture-concept-2"): (
            ["a-evidence", "b-evidence"], "SYNTHETIC"),
        (ILI_RELATION, "exact_unique_ili_candidate", "fixture-concept-1", "fixture-omw-1"): (
            ["c-evidence", "d-evidence"], "SYNTHETIC"),
    }
    from collections import Counter
    db = sqlite3.connect(path / "lexicon.sqlite")
    module.populate(db, fixture_lexemes, fixture_senses, concepts, edges,
                    {"fixture-concept-1": {"thing": ["synthetic-type-proof"]}}, Counter(), None)
    db.close()
    fingerprint = file_sha(path / "lexicon.sqlite")
    (path / "manifest.json").write_text(json.dumps({
        "cohort_id": "synthetic-test-only", "database_sha256": fingerprint,
        "longest_form": 2, "materializer": LEXICAL_MATERIALIZER,
    }), encoding="utf-8")


class LexicalTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.path = Path(self.directory.name)
        fixture(self.path)
        self.lexicon = Lexicon.open(self.path)
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(self.lexicon.db.close)

    def test_lookup_uses_distinct_real_classes_and_preserves_ambiguity(self):
        first, second = self.lexicon.candidates("栖木")
        self.assertIsNot(first, second)
        self.assertTrue(issubclass(first, LexicalSense))
        self.assertIs(self.lexicon.by_id(first.CLASS_ID), first)
        self.assertEqual("AMBIGUOUS", self.lexicon.lookup("栖木")["status"])
        self.assertEqual(first.CLASS_ID, self.lexicon.lookup("栖木", pos="n")["selected_class_id"])
        self.assertEqual(first.CLASS_ID, self.lexicon.lookup("棲木")["selected_class_id"])
        self.assertEqual("UNKNOWN", self.lexicon.lookup("栖木", entity_type="person")["status"])

    def test_class_supplies_own_source_and_projected_span(self):
        sense, = self.lexicon.candidates("栖木", pos="n")
        reading = sense.analyze((2, 4), "栖木")
        self.assertEqual("thing", reading["entity_type"])
        self.assertEqual([2, 4], reading["span"])
        self.assertIn("synthetic-type-proof", reading["evidence_ids"])
        self.assertEqual("合成定義 1", sense.describe()["definition"])
        with self.assertRaises(ValueError):
            sense.analyze((1, 2), "栖木")
        self.assertIsNone(typed_category({"person": ["a"], "location": ["b"]}))

    def test_directed_edges_do_not_synthesize_reverse_or_transport_meaning(self):
        candidates = self.lexicon.relation_edges("fixture-concept-1")
        self.assertEqual("fixture-concept-2", candidates[0]["to_id"])
        self.assertEqual((), self.lexicon.relation_edges("fixture-concept-2"))
        self.assertEqual("RESOLVED", self.lexicon.align_ili("fixture-concept-1", "fixture-omw-1")["status"])
        self.assertEqual("QUARANTINED", self.lexicon.align_ili("fixture-omw-1", "fixture-concept-1")["status"])
        self.assertEqual("UNKNOWN", self.lexicon.align_ili("fixture-omw-1", "fixture-concept-2")["status"])

    def test_validation_refuses_unpinned_database_and_writes(self):
        with self.assertRaises(ValueError):
            Lexicon.open(self.path, "f" * 64)
        with self.assertRaises(sqlite3.OperationalError):
            self.lexicon.db.execute("DELETE FROM senses")

    def test_unknown_id_never_generates_empty_class(self):
        self.assertIsNone(self.lexicon.by_id(class_identity("missing-native-sense")))
        self.assertIsNone(self.lexicon.by_id("unscoped"))
