"""Codex, 2026-12-02. Structural and counterfactual native frame controls."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scvc02.engine import Engine
from solver01.native_frames import (
    NAMESPACE, PREDICATE_PROJECTIONS, SOURCE, TRAIN_SHA256, VERSION,
    SourceFrameContracts, SourceFrameMixin, native_attestation,
)


OCCUR = next(item for item in PREDICATE_PROJECTIONS if item.form == "发生")
ORIGIN = next(item for item in PREDICATE_PROJECTIONS if item.form == "来自")
ANNOUNCE = next(item for item in PREDICATE_PROJECTIONS if item.form == "宣布")


def span(lo, hi):
    return {"basis": "unicode-codepoint-0-half-open", "start": lo, "end": hi}


def synthetic_occurrence(form="发生", first="ARG1", second="ARG0", identifier="first"):
    return {
        "record_id": "fixture-predicate-" + identifier,
        "record_kind": "PREDICATE_OCCURRENCE",
        "content_origin": "SOURCE_NORMALIZED",
        "evidence_ids": ["OA:SC02:EVIDENCE:synthetic-" + identifier],
        "source_lineage": [{
            "source_id": SOURCE, "source_version": VERSION, "source_split": "train",
            "source_file_sha256": TRAIN_SHA256, "native_record_id": "fixture-native-" + identifier,
        }],
        "semantic_payload": {
            "predicate": form, "annotation_scheme": NAMESPACE, "predicate_span": span(3, 5),
            "roles": [{"native_role": first, "span": span(0, 3)},
                      {"native_role": second, "span": span(5, 7)}],
            "text_sha256": "fixture-text-" + identifier,
        },
    }


def make_fixture(db, items):
    db.execute("CREATE TABLE knowledge(id TEXT, query TEXT, source TEXT, kind TEXT, origin TEXT, body TEXT)")
    db.executemany("INSERT INTO knowledge VALUES(?, ?, ?, ?, ?, ?)", (
        (row["record_id"], row["semantic_payload"]["predicate"], SOURCE,
         row["record_kind"], row["content_origin"], json.dumps(row))
        for row in items
    ))


class SourceEngine(SourceFrameMixin, Engine):
    pass


class AttestationTests(unittest.TestCase):
    def test_occurrence_label_is_local(self):
        witness = native_attestation(OCCUR, synthetic_occurrence())
        self.assertIsNotNone(witness)
        self.assertEqual([role.semantic.name for role in OCCUR.role_projection], ["location", "theme"])
        self.assertEqual([role.semantic.name for role in ANNOUNCE.role_projection], ["speaker", "content"])

    def test_wrong_namespace_is_rejected(self):
        row = synthetic_occurrence()
        row["semantic_payload"]["annotation_scheme"] = "other/PropBank"
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_wrong_predicate_cannot_license_roles(self):
        row = synthetic_occurrence(form="发生", first="ARG0", second="ARG1")
        self.assertIsNone(native_attestation(OCCUR, row))
        self.assertIsNone(native_attestation(ORIGIN, row))
        row["semantic_payload"]["predicate"] = "来自"
        self.assertIsNotNone(native_attestation(ORIGIN, row))

    def test_wrong_release_hash_is_rejected(self):
        row = synthetic_occurrence()
        row["source_lineage"][0]["source_file_sha256"] = "0" * 64
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_wrong_release_version_is_rejected(self):
        row = synthetic_occurrence()
        row["source_lineage"][0]["source_version"] = "0" * 40
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_non_training_witness_is_rejected(self):
        row = synthetic_occurrence()
        row["source_lineage"][0]["source_split"] = "test"
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_overlapping_argument_does_not_license_topology(self):
        row = synthetic_occurrence()
        row["semantic_payload"]["roles"][1]["span"] = span(4, 7)
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_duplicate_core_role_is_rejected(self):
        row = synthetic_occurrence()
        row["semantic_payload"]["roles"].append({"native_role": "ARG0", "span": span(8, 10)})
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_missing_native_evidence_does_not_compile(self):
        row = synthetic_occurrence()
        row["evidence_ids"] = []
        self.assertIsNone(native_attestation(OCCUR, row))

    def test_repeated_same_native_document_does_not_activate_frame(self):
        first, second = synthetic_occurrence(), synthetic_occurrence(identifier="second")
        second["semantic_payload"]["text_sha256"] = first["semantic_payload"]["text_sha256"]
        with closing(sqlite3.connect(":memory:")) as db:
            make_fixture(db, [first, second])
            compiler = SourceFrameContracts(SimpleNamespace(parent=db, disabled=()))
            self.assertEqual(len(compiler.witnesses("发生")), 1)
            self.assertEqual(compiler.frames("发生"), ())

    def test_per_predicate_distinct_witnesses_activate(self):
        rows = [synthetic_occurrence(identifier=identifier) for identifier in ("first", "second")]
        with closing(sqlite3.connect(":memory:")) as db:
            make_fixture(db, rows)
            compiler = SourceFrameContracts(SimpleNamespace(parent=db, disabled=()))
            (frame,) = compiler.frames("发生")
            self.assertEqual(frame.evidence, (OCCUR.teacher_id,
                                              *(row["evidence_ids"][0] for row in rows)))
            self.assertIsNone(frame.effect)
            self.assertFalse(compiler.frames("来自"))


class NativeSourceIntegrationTests(unittest.TestCase):
    def test_immutable_fixture_drives_both_real_anchor_routes_and_rolls_back(self):
        rows = [synthetic_occurrence(identifier=identifier) for identifier in ("first", "second")]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "source.sqlite"
            with sqlite3.connect(path) as db:
                make_fixture(db, rows)
            db.close()
            baseline = SourceEngine(path, native_frames=False)
            candidate = SourceEngine(path)
            off = SourceEngine(path, disabled=("AS-SRL",))
            restored = SourceEngine(path)
            try:
                for route in ("a", "b"):
                    text = "教室发生了问题。"
                    for engine in (baseline, off):
                        self.assertEqual(engine.parse(text, route)["status"], "UNKNOWN")
                    positive = candidate.parse(text, route)
                    self.assertEqual(positive["status"], "RESOLVED")
                    graph = positive["graph"]
                    self.assertEqual(graph["predicate"], OCCUR.identity)
                    self.assertEqual(graph["roles"]["location"]["name"], "教室")
                    self.assertEqual(graph["roles"]["theme"]["name"], "问题")
                    self.assertEqual(positive["graph"], restored.parse(text, route)["graph"])
                    negative = candidate.parse("书发生了教室。", route)
                    self.assertFalse(any(option["complete"] for option in negative["candidates"]))
            finally:
                for engine in (baseline, candidate, off, restored):
                    engine.sources.close()

    def test_teacher_mapping_without_source_has_no_frame(self):
        engine = SourceEngine()
        self.assertNotIn("发生", engine.frame_source_forms)
        self.assertEqual(engine.source_frames("发生"), ())
