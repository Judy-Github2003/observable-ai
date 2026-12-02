"""Source contracts suite. Codex, 2026-12-02."""
from pathlib import Path
import tempfile
import unittest
import sqlite3

from compile_sources import DDL, contract_rows, stable
from scv2.sources import SourceContracts, _how_net


class SourceTests(unittest.TestCase):
    def test_sibling_senses_are_independent(self):
        def row(identity, pos, sememe):
            return {"semantic_payload": {"definition_tree": [[{"name": sememe}]], "pos": pos},
                    "record_id": identity, "evidence_ids": [f"witness:{identity}"]}

        thing = _how_net("枣", row("one", "noun", "fruit|水果"))
        coerced = _how_net("枣", row("two", "noun", "unmapped|未知"))
        self.assertEqual((thing.key, thing.semantic_type), ("one", "fruit"))
        self.assertEqual((coerced.key, coerced.semantic_type), ("two", "entity"))
        self.assertEqual(thing.evidence, ("witness:one",))

    def test_propbank_name_never_relabels_roles(self):
        clauses = list(contract_rows("AS-SRL", "PREDICATE_OCCURRENCE", {
            "predicate": "拿", "annotation_scheme": "fixture-PB",
            "roles": [{"native_role": "ARG0"}, {"native_role": "ARG1"}]}))
        self.assertEqual(clauses[0][2]["native_attested_roles"], ["ARG0", "ARG1"])
        self.assertNotIn("agent", clauses[0][2])

    def test_licensed_scope_and_status_native_state(self):
        event = {"event_type": "股权冻结", "domain": "weather",
                 "roles": [{"native_role": "公司"}], "annotation_scheme": "fixture"}
        self.assertFalse(list(contract_rows("DOCFEE", "EVENT_INSTANCE", event)))
        event["domain"] = "financial-disclosure"
        self.assertEqual(list(contract_rows("DOCFEE", "EVENT_INSTANCE", event))[0][1],
                         "financial-disclosure|冻结")
        transitions = list(contract_rows("CROSSWOZ", "DIALOGUE_STATE_UPDATE", {
            "domain": "酒店", "slot": "评分", "before_status": "fixture-before",
            "after_status": "fixture-after"}))
        self.assertEqual(transitions[0][2]["status_after"], "fixture-after")
        self.assertNotIn("filled_after", transitions[0][2])

    def test_new_context_marker_scope_and_disable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test-overlay.sqlite"
            db = sqlite3.connect(path)
            with db:
                db.executescript(DDL)
                records = [
                    ("micls_context", "农时|left|农民", "MICLS",
                     stable({"definition_sha256": "fixture-sense", "feature": "agricultural",
                             "native_supports": True}), stable(["source-1", "source-2"]), 2),
                    ("discourse", "condition", "GCDT", '{"kind":"rst"}', '["source-3"]', 1),
                ]
                db.executemany("INSERT INTO contract VALUES(?,?,?,?,?,?)", records)
            db.close()
            source = SourceContracts(overlay=path)
            off = SourceContracts(overlay=path, disabled=("GCDT", "MICLS"))
            try:
                self.assertEqual(source.support("discourse", "condition"), ("source-3",))
                self.assertFalse(off.support("discourse", "condition"))
                self.assertEqual(source.contextual_senses("农民并非不重视农时", 7, 9)["status"], "RESOLVED")
                self.assertEqual(source.contextual_senses("农时到了", 0, 2)["status"], "UNKNOWN")
                self.assertEqual(off.contextual_senses("农民并非不重视农时", 7, 9)["status"], "UNKNOWN")
            finally:
                source.close()
                off.close()
