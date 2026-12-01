"""Codex, 2026-12-01: OA-AES lifecycle, source projection and teacher boundary regression."""

from copy import deepcopy
import unittest

from sfo.aes import EvidenceLedger, digest
from sfo.catalogue import HISTORICAL_ID, TRAIN_HASH, TRAIN_PATH, build_catalogue, collect, historical_source
from sfo.teacher import build, ingest_model_proposal


DATE = "2026-12-01"
HASH = "0" * 64


def source(ident=HISTORICAL_ID):
    return historical_source() | {"source_id": ident}


def reviewer(group, record_kinds, *, native_sources=(), independent=False):
    return {"group": group, "record_kinds": list(record_kinds), "independent": independent,
            "native_sources": list(native_sources), "may_review": True}


def record(ident, kind, status, actor, source_id=HISTORICAL_ID, **extras):
    return {
        "evidence_id": ident, "evidence_kind": kind, "status": status,
        "claim_id": "claim", "created_by": actor, "created_at": DATE,
        "source_refs": [{"source_id": source_id, "version": "2.17", "record_id": "native-1",
                         "file_sha256": TRAIN_HASH}],
        "independence": {"reviewer_type": actor, "correlation_risks": []},
        "scope": {"language_profile": "cmn-Hans-written-wiki", "domain": "Wikipedia syntax",
                  "annotation_scheme": "UD-v2"},
    } | extras


def audit(actor):
    return {"actor": actor, "reason": "fixture of the review lifecycle", "timestamp": DATE,
            "affected_items": ["grammar:test"]}


def register(ledger, item):
    fields = audit(item["created_by"])
    del fields["timestamp"]
    return ledger.register(item, **fields)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        first = source()
        other = source("OTHER")
        third = source("THIRD")
        self.ledger = EvidenceLedger([first, other, third], {
            "teacher": reviewer("teacher-team", ["TEACHER_CURATED", "MODEL_PROPOSAL"]),
            "teacher-copy": reviewer("teacher-team", ["MODEL_PROPOSAL"], independent=True),
            "publisher": reviewer("source-team", ["SOURCE_ANNOTATION"],
                                  native_sources=[[HISTORICAL_ID, "2.17"]], independent=True),
            "reviewer": reviewer("external-review", ["INDEPENDENT_ADJUDICATION"], independent=True),
            "annotator": reviewer("other-annotation", ["INDEPENDENT_ADJUDICATION"], independent=True),
            "annotator-copy": reviewer("other-annotation", ["INDEPENDENT_ADJUDICATION"], independent=True),
        })
        self.teacher = record("teacher-item", "TEACHER_CURATED", "TEACHER_CURATED", "teacher")
        self.native = record("native-item", "SOURCE_ANNOTATION", "SOURCE_GOLD", "publisher")

    def test_gold_requires_pinned_native_annotator_and_scheme(self):
        with self.assertRaisesRegex(ValueError, "invalid initial status"):
            register(self.ledger, dict(self.teacher, status="SOURCE_GOLD"))
        with self.assertRaisesRegex(ValueError, "actor cannot"):
            register(self.ledger, dict(self.native, created_by="teacher"))
        with self.assertRaisesRegex(ValueError, "scheme and importer"):
            register(self.ledger, dict(self.native, scope=dict(self.native["scope"], annotation_scheme="PropBank")))
        with self.assertRaisesRegex(ValueError, "pinned release"):
            register(self.ledger, dict(self.native, source_refs=[
                {**self.native["source_refs"][0], "file_sha256": HASH}]))
        register(self.ledger, self.native)
        with self.assertRaises(ValueError):
            self.ledger.review("native-item", "TEACHER_CURATED", **audit("teacher"))

    def test_models_cannot_self_certify_or_double_count_shared_reviewer(self):
        register(self.ledger, self.teacher)
        register(self.ledger, record("copied", "MODEL_PROPOSAL", "MODEL_PROPOSED", "teacher-copy"))
        with self.assertRaisesRegex(ValueError, "qualified independent"):
            self.ledger.review("teacher-item", "INDEPENDENTLY_VERIFIED", **audit("teacher"))
        with self.assertRaisesRegex(ValueError, "shared independence group"):
            self.ledger.review("teacher-item", "INDEPENDENTLY_VERIFIED", **audit("teacher-copy"))
        with self.assertRaisesRegex(ValueError, "scope, claim, independence"):
            self.ledger.review("teacher-item", "INDEPENDENTLY_VERIFIED",
                               evidence_ids=["copied"], **audit("reviewer"))
        for actor in ("annotator", "annotator-copy"):
            register(self.ledger, record(actor, "INDEPENDENT_ADJUDICATION", "HYPOTHESIS", actor, "OTHER"))
        with self.assertRaisesRegex(ValueError, "insufficient independent support"):
            self.ledger.review("teacher-item", "MULTI_SOURCE_SUPPORTED",
                               evidence_ids=["annotator", "annotator-copy"], **audit("reviewer"))
        register(self.ledger, self.native)
        event = self.ledger.review("teacher-item", "MULTI_SOURCE_SUPPORTED",
                                   evidence_ids=["annotator", "native-item"], **audit("reviewer"))
        self.assertEqual(event["source_versions"], [
            {"source_id": "OTHER", "version": "2.17"}, {"source_id": HISTORICAL_ID, "version": "2.17"}])

    def test_project_correction_does_not_overwrite_source_and_replay_checks_tampering(self):
        register(self.ledger, self.native)
        register(self.ledger, self.teacher)
        self.ledger.correct("native-item", "teacher-item", **audit("reviewer"))
        self.assertEqual(self.ledger.status("native-item"), "SOURCE_GOLD")
        event = self.ledger.revoke("teacher-item", **audit("reviewer"))
        self.assertEqual((event["previous_status"], event["new_status"]), ("TEACHER_CURATED", "REVOKED"))
        frozen = self.ledger.snapshot()
        accepted = EvidenceLedger.replay(frozen, policy_sha256=frozen["policy_sha256"])
        self.assertEqual(accepted.snapshot(), frozen)
        self.assertEqual(frozen["records"][0], self.native)
        self.assertEqual(frozen["records"][1], self.teacher)
        damaged = deepcopy(frozen)
        damaged["events"][2]["replacement_id"] = "native-item"
        with self.assertRaises(ValueError):
            EvidenceLedger.replay(damaged, policy_sha256=frozen["policy_sha256"])
        with self.assertRaisesRegex(ValueError, "policy hash"):
            EvidenceLedger.replay(frozen, policy_sha256=HASH)

    def test_revoked_items_are_excluded_from_support(self):
        register(self.ledger, self.teacher)
        support = record("review", "INDEPENDENT_ADJUDICATION", "HYPOTHESIS", "annotator", "OTHER")
        register(self.ledger, support)
        self.ledger.revoke("review", **audit("reviewer"))
        with self.assertRaisesRegex(ValueError, "scope, claim, independence"):
            self.ledger.review("teacher-item", "INDEPENDENTLY_VERIFIED",
                               evidence_ids=["review"], **audit("reviewer"))

    def test_shared_source_group_cannot_pass_multiple_source_support(self):
        sources = [source(), source("DERIVATIVE")]
        ledger = EvidenceLedger(sources, {
            "teacher": reviewer("teacher-team", ["TEACHER_CURATED"]),
            "reviewer": reviewer("external-review", [], independent=True),
            "a": reviewer("first-annotator", ["INDEPENDENT_ADJUDICATION"], independent=True),
            "b": reviewer("second-annotator", ["INDEPENDENT_ADJUDICATION"], independent=True),
        }, source_groups={HISTORICAL_ID: "common-upstream", "DERIVATIVE": "common-upstream"})
        register(ledger, self.teacher)
        register(ledger, record("review-a", "INDEPENDENT_ADJUDICATION", "HYPOTHESIS", "a"))
        register(ledger, record("review-b", "INDEPENDENT_ADJUDICATION", "HYPOTHESIS", "b", "DERIVATIVE"))
        with self.assertRaisesRegex(ValueError, "insufficient independent support"):
            ledger.review("teacher-item", "MULTI_SOURCE_SUPPORTED",
                          evidence_ids=["review-a", "review-b"], **audit("reviewer"))

    def test_external_head_pin_detects_complete_snapshot_replacement(self):
        register(self.ledger, self.teacher)
        original = self.ledger.snapshot()
        self.ledger.revoke("teacher-item", **audit("reviewer"))
        current = self.ledger.snapshot()
        with self.assertRaisesRegex(ValueError, "trusted evidence head"):
            EvidenceLedger.replay(original, policy_sha256=current["policy_sha256"],
                                  head_sha256=current["head_sha256"])


def dependency_fixture(i, split):
    tokens = [{"token_id": index, "node_kind": "word", "upos": pos}
              for index, pos in enumerate(["PROPN", "VERB", "NOUN", "NOUN", "PUNCT"])]
    edges = [{"relation_scheme": "UD-v2", "head_id": head, "dependent_id": child,
              "source_relation": label} for head, child, label in
             [(1, 0, "nsubj"), (1, 2, "obj"), (2, 3, "nmod"), (1, 4, "punct")]]
    ref = {"source_id": "UD-ZH-GSDSIMP", "source_file_sha256": TRAIN_HASH, "path": TRAIN_PATH,
           "version": "2.17", "record_id": f"{split}-{i}", "locator": {"first_line": 5 * i}}
    return {"document": {"split": split, "text": f"小王{i}看书包。"}, "tokens": tokens,
            "dependencies": edges, "provenance": {"source_records": [ref]}}


class CatalogueTests(unittest.TestCase):
    def test_uses_distinct_train_witnesses_and_preserves_arcs(self):
        rows = [dependency_fixture(i, "train") for i in range(3)]
        rows += [rows[0], dependency_fixture(3, "test"), dependency_fixture(4, "dev")]
        counts, samples, receipt = collect(rows)
        entries, aes = build_catalogue(counts, samples, 200)
        self.assertEqual(receipt["unique_train_texts"], 3)
        self.assertEqual(receipt["observed_splits"], {"train": 4, "test": 1, "dev": 1})
        self.assertEqual({entry["form"]["shape"] for entry in entries}, {"arc", "siblings", "chain"})
        for entry in entries:
            self.assertEqual(entry["status"], "CANDIDATE")
            self.assertEqual(entry["student_mapping"]["activation"], "NEVER_AUTO_ACTIVATE")
            self.assertEqual(entry["form"]["support_sentences"], 3)
            self.assertEqual({w["split"] for w in entry["examples"]}, {"train"})
            self.assertEqual(entry["meaning"]["semantic_interpretation"], "UNASSESSED")
        binds = [record for record in aes["records"] if record["evidence_kind"] == "DETERMINISTIC_DERIVATION"]
        self.assertEqual(len(binds), len(entries))

    def test_bad_source_hash_rejected_before_selection(self):
        row = dependency_fixture(1, "train")
        row["provenance"]["source_records"][0]["source_file_sha256"] = HASH
        with self.assertRaises(ValueError):
            collect([row])


class TeacherTests(unittest.TestCase):
    def test_proposals_never_become_authority_or_automatic_release(self):
        ref = record("one", "MODEL_PROPOSAL", "MODEL_PROPOSED", "teacher")["source_refs"][0]
        candidate = {"candidate_id": "c1", "source_refs": [ref]}
        receipt = ingest_model_proposal({"provider": "local teacher fixture", "proposals": [candidate]},
                                        [source()])
        self.assertEqual(receipt["activation"], "NEVER_AUTO_ACTIVATE")
        with self.assertRaisesRegex(ValueError, "cannot set"):
            ingest_model_proposal({"provider": "local", "proposals": [dict(candidate, status="SOURCE_GOLD")]},
                                  [source()])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            ingest_model_proposal({"provider": "local", "proposals": [candidate]}, [])

    def test_curated_pipeline_preserves_generation_and_release_boundary(self):
        grammars, snapshot, receipt, units = build(HASH)
        self.assertEqual(receipt["outputs"]["catalogue_canonical_sha256"], digest(grammars))
        self.assertEqual(receipt["independence"]["verdict"], "PENDING")
        self.assertTrue(all(unit["activation_policy"] == "REVIEW_REQUIRED" for unit in units))
        records = {r["evidence_id"]: r for r in snapshot["records"]}
        self.assertTrue(all(records[i]["status"] in {"SYNTHETIC", "TEACHER_CURATED"}
                            for g in grammars for i in g["evidence_ids"]))
        self.assertTrue(all(g["minimal_pairs"] for g in grammars))


if __name__ == "__main__":
    unittest.main()
