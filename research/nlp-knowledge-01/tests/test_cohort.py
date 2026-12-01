"""Cohort and external-provenance teaching contracts. Codex, 2026-12-01."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cohort
import teaching


class SelectionTests(unittest.TestCase):
    def test_native_edges_and_shared_spellings_keep_whole_cow_families(self):
        nodes = {"x": (0, {"relations": [{"target": "y"}]}),
                 "y": (1, {"relations": [{"target": "z"}]}),
                 "z": (2, {"relations": []})}
        senses = {"s1": (3, {"synset_id": "x", "lexical_entry_id": "l1", "relations": []}),
                  "s2": (4, {"synset_id": "y", "lexical_entry_id": "l2", "relations": []}),
                  "s3": (5, {"synset_id": "z", "lexical_entry_id": "l3", "relations": []})}
        lexical = {"l1": (6, {"lemma": "甲词", "forms": [], "senses": ["s1"]}),
                   "l2": (7, {"lemma": "甲词", "forms": [], "senses": ["s2"]}),
                   "l3": (8, {"lemma": "乙词", "forms": [], "senses": ["s3"]})}
        groups, excluded = cohort.cow_groups(
            {cohort.COW: {"lexical_entry": lexical, "lexical_sense": senses, "synset": nodes}},
            {"x": ["i42", "example"]},
        )
        self.assertFalse(excluded)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["synsets"], ["x", "y", "z"])
        self.assertEqual(group["senses"], ["s1", "s2", "s3"])
        self.assertIn("directed_two_hop", group["strata"])
        self.assertIn("polysemy", group["strata"])
        self.assertIn("non_alignment", group["strata"])
        self.assertEqual(cohort.hashed_split(group["id"]), group["split"])

    def test_exact_ili_requires_unique_source_ids_both_sides(self):
        def index(rows):
            return {"synset": {key: (n, {"ili": ili})
                               for n, (key, ili) in enumerate(rows)}}
        inputs = {cohort.COW: index([("a", "i1"), ("b", "i2"), ("c", "i2"), ("d", "i3")]),
                  cohort.OMW: index([("A", "i1"), ("B", "i2"), ("C", "i3"), ("D", "i3")])}
        self.assertEqual(cohort.linked_ilis(inputs), {"a": ("i1", "A")})

    def test_file_offset_read_is_source_bound(self):
        row = {"record_kind": "synset", "provenance": {"source_records": [{
            "source_id": cohort.COW, "record_id": "stub", "version": "1.1",
            "source_file_sha256": "a" * 64, "path": "stub.tar",
        }]}, "knowledge": {"ili": "i1"}}
        line = cohort.canonical(row) + b"\n"
        item = {"source_id": cohort.COW, "kind": "synset", "native_record_id": "stub", "offset": 0}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "test.jsonl"
            path.write_bytes(line)
            locked = {cohort.COW: {"path": path.name, "bytes": len(line)}}
            with self.assertRaisesRegex(ValueError, "missing frozen normalized line hash"):
                cohort.pick_rows(root, locked, [item], require_line_hash=True)
            self.assertEqual(cohort.pick_rows(root, locked, [item]), {(cohort.COW, "synset", "stub"): row})
            self.assertEqual(cohort.pick_rows(root, locked, [item], require_line_hash=True),
                             {(cohort.COW, "synset", "stub"): row})
            self.assertEqual(item["normalized_line_sha256"], cohort.sha(line))
            path.write_bytes(line.replace(b"i1", b"i2"))
            with self.assertRaisesRegex(ValueError, "bytes differ"):
                cohort.pick_rows(root, locked, [item])

    def test_sense_tree_keeps_group_and_edge_role(self):
        tree = [[{"name": "Sign|符号", "role": None, "children": [
            {"name": "Mark|记号", "role": "material", "children": []},
        ]}], [{"name": "Other|其他", "role": None, "children": []}]]
        self.assertTrue(cohort.tree_features(tree))
        self.assertEqual([n["role"] for n in cohort.tree_nodes(tree)], [None, "material", None])
        self.assertNotEqual(cohort.knowledge_id(cohort.COW, "1.1", "SURFACE_FORM", "stub", "形一"),
                            cohort.knowledge_id(cohort.COW, "1.1", "SURFACE_FORM", "stub", "形二"))

    def test_teaching_uses_only_train_facts_and_earlier_dependencies(self):
        def item(label, kind, sid, refs=()):
            return {"knowledge_id": label, "kind": kind, "dependencies": list(refs),
                    "source_identity": {"source_id": sid}, "source_lineage": [{
                        "source_id": sid, "version": "1", "record_id": label, "license_ref": "fixture",
                        "license_url": None, "redistribution_status": "synthetic",
                        "attribution": "test fixture",
                    }], "evidence_ids": [f"evidence:{label}"]}
        facts = [
            item("entry", "LEXICAL_ENTRY", cohort.COW),
            item("sense", "SENSE", cohort.COW, ["entry"]),
            item("edge", "RELATION", cohort.COW, ["sense"]),
            item("sememe", "SEMEME", cohort.HOW),
            item("walk", "CROSSWALK_CANDIDATE", cohort.COW, ["sense", "sememe"]),
            item("taxonomy", "RELATION", cohort.HOW, ["sememe"]),
        ]
        rows = [{"split": "TRAIN", "item": obj} for obj in facts]
        rows.append({"split": "HELDOUT", "item": item("withheld", "SENSE", cohort.HOW)})
        lessons = teaching.build_lessons({"items": rows})
        self.assertEqual(len(lessons), 6)
        self.assertNotIn("withheld", [x for lesson in lessons for x in lesson["knowledge_item_ids"]])
        self.assertTrue(all(lesson["activation_policy"] == "VALIDATE_THEN_ACTIVATE" for lesson in lessons))
        self.assertEqual(lessons[-1]["dependencies"], [teaching.unit_id("sememes")])

    def test_real_frozen_cohort(self):
        private = os.environ.get("NLPK_PRIVATE")
        if not private:
            self.skipTest("set NLPK_PRIVATE for both frozen local study artifacts")
        folder = Path(private)
        data = json.loads((folder / "cohort.json").read_bytes())
        lessons = json.loads((folder / "lessons.json").read_bytes())
        owners = {}
        for line in data["record_membership"]:
            key = line["source_id"], line["source_version"], line["native_record_id"]
            self.assertNotIn(key, owners)
            owners[key] = line["split"]
        self.assertGreaterEqual(data["stats"]["distinct_chinese_surface_forms"], 200)
        self.assertGreaterEqual(len(owners), 400)
        self.assertEqual(data["stats"]["silent_record_loss"], 0)
        study_items = {line["item"]["knowledge_id"]: line for line in data["items"]}
        for line in study_items.values():
            for dependency in line["item"]["dependencies"]:
                self.assertEqual(study_items[dependency]["split"], line["split"])
        teachable = [x for lesson in lessons for x in lesson["knowledge_item_ids"]]
        self.assertEqual(len(teachable), len(set(teachable)))
        self.assertEqual(set(teachable), {key for key, row in study_items.items() if row["split"] == "TRAIN"})


if __name__ == "__main__":
    unittest.main()
