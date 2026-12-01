"""Controls for student admission, native dependency invocation, and replay."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from student.contracts import validate_item
from student.query import QueryEngine
from student.state import StudentStore


def item(identity, kind, *, source="COW-1.1", forms=(), targets=(), deps=(), attrs=None,
         relation=None, status="CANDIDATE", version="1.1"):
    return {
        "knowledge_id": identity,
        "kind": kind,
        "source_identity": {"source_id": source, "version": version, "native_record_id": identity},
        "content_origin": "synthetic_original",
        "status": status,
        "surface_forms": list(forms),
        "target_ids": list(targets),
        "dependencies": list(deps),
        "native_relation": relation,
        "attributes": attrs or {},
        "source_lineage": [{"source_id": source, "version": version, "record_id": identity,
                            "license_ref": "original_author_created"}],
        "evidence_ids": ["E:" + identity],
    }


def curriculum(rows):
    ids = [r["knowledge_id"] for r in rows]
    return [{
        "research_elu_id": f"TEST-LESSON-{index}", "version": "1", "learning_objective": "synthetic",
        "content_origin": "synthetic_original", "knowledge_item_ids": members,
        "examples": [{"synthetic": True}], "counterexamples": [{"synthetic": True}],
        "checks": [{"check_id": "synthetic-validation"}],
        "source_lineage": [{"source_id": "SYN", "version": "1", "record_id": "synthetic"}],
        "license_lineage": [{"source_id": "SYN", "license_ref": "original_author_created",
                             "redistribution_status": "ALLOWED"}],
        "dependencies": [f"TEST-LESSON-{index-1}"] if index else [],
        "activation_policy": "VALIDATE_THEN_ACTIVATE",
    } for index, members in enumerate([ids, ids[:1], ids[:1], ids[:1]])]


def query(engine, operation, **values):
    return engine.answer({"case_id": "SYN-CASE", "query": {"type": operation, **values}})


def fixture():
    english = item("syn-en", "SYNSET", source="OMW-EN-2.0", version="2.0", attrs={"ili": "i-test"})
    cow = item("syn-a", "SYNSET", attrs={"ili": "i-test"})
    atom = item("syn-b", "SYNSET")
    c = item("syn-c", "SYNSET")
    sense = item("sense-a", "SENSE", forms=("例",), targets=("syn-a",))
    other = item("sense-b", "SENSE", forms=("例",), targets=("syn-b",))
    rel_a = item("rel-a", "RELATION", targets=("syn-a", "syn-b"), relation="hypernym")
    rel_b = item("rel-b", "RELATION", targets=("syn-b", "syn-c"), relation="hypernym")
    map_exact = item("map-exact", "CROSSWALK_CANDIDATE", targets=("syn-a", "syn-en"),
                     relation="ILI", attrs={"match_method": "EXACT_UNIQUE_ILI", "ili": "i-test"})
    map_exact["source_lineage"].extend(cow["source_lineage"] + english["source_lineage"])
    shared = item("map-shared", "CROSSWALK_CANDIDATE", targets=("sense-a", "hownet"),
                  relation="spelling", status="AMBIGUOUS", attrs={"match_method": "SHARED_SPELLING"})
    tree = [[{"name": "event|事件", "role": None,
              "children": [{"name": "entity|实体", "role": "agent", "children": []}]}]]
    hownet = item("hownet", "SENSE", source="HOWNET-OPEN", version="synthetic", forms=("例",),
                  attrs={"sememe_tree": tree})
    unsupported = item("unbound", "RELATION", targets=("syn-c", "missing"), relation="hypernym")
    return [cow, atom, c, english, sense, other, rel_a, rel_b, map_exact, hownet, shared, unsupported]


class QueryContractTests(unittest.TestCase):
    def test_ambiguity_and_direction_stays_native(self):
        engine = QueryEngine(fixture())
        outcome = query(engine, "LIST_SENSES", surface_form="例", source_id="COW-1.1")
        self.assertEqual(outcome["status"], "AMBIGUOUS")
        self.assertEqual(outcome["result"], {"candidate_senses": ["sense-a", "sense-b"], "selected_sense": None})
        self.assertEqual(query(engine, "GET_RELATIONS", start_id="syn-b", relation="hyponym")["status"], "UNKNOWN")
        self.assertEqual(query(engine, "TRACE_RELATION_PATH", start_id="syn-a",
                               relation_sequence=["hypernym", "hypernym"])["result"],
                         [["syn-a", "syn-b", "syn-c"]])
        self.assertEqual(query(engine, "GET_SEMEME_PATH", sense_id="hownet", edge_roles=["agent"])["result"],
                         [["event|事件", "entity|实体"]])

    def test_wrongly_original_external_provenance_is_rejected(self):
        row = item("identity1", "SYNSET")
        row["content_origin"] = "external_source_record"
        row["source_lineage"][0].update(attribution="synthetic copyright", transformation="test")
        row["source_identity"].update(file_path="data/file.xml", file_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "incorrect_original_label"):
            validate_item(row)

    def test_missing_or_invalid_typed_input_fails_cleanly(self):
        engine = QueryEngine([])
        self.assertEqual(query(engine, "CROSSWALK", source_identity_a={}, source_identity_b="b")["status"],
                         "ERROR")
        self.assertEqual(query(engine, "LIST_SENSES", surface_form="unknown", source_id="COW-1.1")["status"],
                         "UNKNOWN")


@unittest.skipUnless(os.getenv("NLPK_NATIVE_ROOT"), "set NLPK_NATIVE_ROOT to frozen EM01 runtime files")
class NativeStudentTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        directory = Path(self.temp.name)
        self.store = StudentStore(directory / "state", os.environ["NLPK_NATIVE_ROOT"])
        self.rows = fixture()
        self.learned = self.store.teach(self.rows, curriculum(self.rows))

    def test_native_admission_queries_and_exact_alignment(self):
        self.assertEqual(self.learned.audit["dispositions"]["unbound"]["status"], "REJECTED")
        self.assertNotIn("map-shared", self.learned.active)
        self.assertEqual(self.learned.audit["dispositions"]["map-shared"]["status"], "AMBIGUOUS")
        self.assertEqual(self.store.load().identity, self.learned.identity)
        engine = QueryEngine.from_release(self.store.load())
        observed = query(engine, "CROSSWALK", source_identity_a="syn-a", source_identity_b="syn-en")
        self.assertEqual(observed["result"], {"mapping_id": "map-exact", "method": "EXACT_UNIQUE_ILI"})
        self.assertIn("E:map-exact", observed["evidence_ids"])
        self.assertGreater(len(engine.last_trace), 0)
        self.assertTrue(all(event["kind"] in {"method_start", "method_result"} for event in engine.last_trace))
        candidate = query(engine, "IS_IDENTITY_SUPPORTED", source_identity_a="sense-a", source_identity_b="hownet")
        self.assertEqual((candidate["status"], candidate["result"]), ("AMBIGUOUS", None))

    def test_revoke_dependency_restore_and_full_ablation(self):
        premise = query(QueryEngine.from_release(self.learned), "LIST_SENSES", surface_form="例", source_id="COW-1.1")
        revoked = self.store.revoke_knowledge("syn-a")
        self.assertIn(("syn-a", "MISSING"), revoked.inactive["sense-a"])
        self.assertIn("hownet", revoked.active)
        self.assertNotIn("map-exact", revoked.active)
        engine = QueryEngine.from_release(revoked)
        self.assertEqual(query(engine, "GET_SYNSET_MEMBERS", synset_id="syn-a")["status"], "UNKNOWN")
        self.assertEqual(self.store.restore(self.learned.identity).identity, self.learned.identity)
        empty = self.store.ablate_all()
        self.assertEqual(len(empty.active), 0)
        self.assertNotEqual(empty.native.identity, self.learned.native.identity)
        engine = QueryEngine.from_release(empty)
        self.assertEqual(query(engine, "LIST_SENSES", surface_form="例", source_id="COW-1.1")["status"],
                         "UNKNOWN")
        reloaded = self.store.restore(self.learned.identity)
        self.assertEqual(query(QueryEngine.from_release(reloaded), "LIST_SENSES", surface_form="例",
                               source_id="COW-1.1"), premise)

    def test_correction_versions_and_native_dependency_pins(self):
        original = next(row for row in self.rows if row["knowledge_id"] == "syn-a")
        improved = {**original, "evidence_ids": [*original["evidence_ids"], "E:additional"]}
        revised = self.store.correct(improved)
        self.assertEqual(revised.versions["syn-a"], 2)
        self.assertIn(("syn-a", "VERSION_MISMATCH"), revised.inactive["sense-a"])
        self.assertEqual(self.store.restore(self.learned.identity).identity, self.learned.identity)
        with self.assertRaisesRegex(ValueError, "additional_evidence"):
            self.store.correct(original)

    def test_snapshot_tampering_is_detected(self):
        target = self.store.objects / (self.learned.identity + ".json")
        old = target.read_text(encoding="utf-8")
        target.write_text(old.replace('"ili":"i-test"', '"ili":"i-tamper"', 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "fingerprint_mismatch"):
            self.store.load()
