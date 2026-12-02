"""Codex, 2026-12-02. Check source-witness partition and exact read-only lookup."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sqlite3
import unittest

from fda2.knowledge import deactivate, partition_witnesses, read_normalized


class SourceBoundary(unittest.TestCase):
    def test_withholding_one_witness_keeps_neighbor_and_frozen_values(self):
        compiled = {"contracts": {"main": {"documents": 2, "witnesses": ["x"]},
                                  "other": {"documents": 1, "witnesses": ["y"]}}}
        changed = partition_witnesses(compiled, "main")
        self.assertEqual(compiled["contracts"]["main"]["witnesses"], ["x"])
        self.assertEqual(changed["contracts"]["main"], {"documents": 2, "witnesses": []})
        self.assertEqual(changed["contracts"]["other"], compiled["contracts"]["other"])

    def test_only_selected_engine_mapping_changes(self):
        e = SimpleNamespace(sl02_source_contracts={("here", "有"): (1,), ("has", "有"): (2,)})
        self.assertEqual(deactivate(e, "here", "有", replacement=(3,)), (1,))
        self.assertEqual(e.sl02_source_contracts, {("here", "有"): (3,), ("has", "有"): (2,)})
        self.assertEqual(deactivate(e, "here", "有"), (3,))
        self.assertEqual(e.sl02_source_contracts, {("has", "有"): (2,)})

    def test_primary_key_requires_source_and_kind(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "release.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE knowledge(id TEXT PRIMARY KEY, source TEXT, kind TEXT, body TEXT)")
                db.executemany("INSERT INTO knowledge VALUES(?,?,?,?)", [
                    ("right", "AS-SRL", "PREDICATE_OCCURRENCE", json.dumps({"id": "right"})),
                    ("other", "AS-SRL", "LEXEME", "{}"),
                ])
                db.commit()
            finally:
                db.close()
            self.assertEqual(read_normalized(path, "right")[0], {"id": "right"})
            for key in ("other", "' OR 1=1 --", "missing"):
                result, audit = read_normalized(path, key)
                self.assertIsNone(result)
                self.assertTrue(audit["read_only"])
                self.assertEqual(audit["hits"], 0)


if __name__ == "__main__":
    unittest.main()
