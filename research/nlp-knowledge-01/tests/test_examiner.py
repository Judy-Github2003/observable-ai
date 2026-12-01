"""Synthetic independent-examiner contracts. Codex, 2026-12-01."""

import json
from pathlib import Path
import tempfile
import unittest

from examiner.__main__ import check, generate, queries
from examiner.cases import affected_by, make, query
from examiner.grade import grade
from examiner.reference import Reference


HOWNET = "HOWNET-OPEN"
COW = "COW-1.1"
OMW = "OMW-EN-2.0"


def item(key, kind, source=COW, *, forms=(), targets=(), relation=None, attrs=None,
         dependencies=(), status="CANDIDATE"):
    return {
        "knowledge_id": key, "kind": kind, "source_identity": {"source_id": source},
        "surface_forms": list(forms), "target_ids": list(targets), "native_relation": relation,
        "attributes": attrs or {}, "status": status, "dependencies": list(dependencies),
    }


def node(name, role=None, children=()):
    return {"name": name, "role": role, "children": list(children), "notation": "braced"}


TREE = [[node("synthetic-head", children=[node("synthetic-mid", "agent",
                                              [node("synthetic-leaf", "patient")])])],
        [node("other-head", children=[node("alternate-branch", "agent")])]]


def rows():
    return [
        item("s1", "SYNSET", attrs={"ili": "i1000"}),
        item("s2", "SYNSET"),
        item("s3", "SYNSET"),
        item("m1", "SENSE", forms=["测试义"], targets=["s1"], dependencies=["s1"]),
        item("m2", "SENSE", forms=["测试义"], targets=["s2"], dependencies=["s2"]),
        item("m3", "SENSE", forms=["甲测试"], targets=["s1"], dependencies=["s1"]),
        item("a1", "RELATION", relation="synthetic_parent", targets=["s1", "s2"], dependencies=["s1", "s2"]),
        item("a2", "RELATION", relation="synthetic_parent", targets=["s2", "s3"], dependencies=["s2", "s3"]),
        item("se1", "SYNSET", OMW, attrs={"ili": "i1000"}),
        item("il1", "CROSSWALK_CANDIDATE", targets=["s1", "se1"], dependencies=["s1", "se1"],
             attrs={"match_method": "EXACT_UNIQUE_ILI", "ili": "i1000"}),
        item("il2", "CROSSWALK_CANDIDATE", targets=["s2", "se1"], dependencies=["s2", "se1"],
             attrs={"match_method": "EXACT_UNIQUE_ILI", "ili": "i1000"}),
        item("hn1", "SENSE", HOWNET, forms=["测试义"], attrs={"sememe_tree": TREE}),
        item("ol1", "CROSSWALK_CANDIDATE", targets=["m1", "hn1"], dependencies=["m1", "hn1"],
             attrs={"match_method": "SHARED_SPELLING"}, status="AMBIGUOUS"),
    ]


def cohort():
    source = [(row, "TRAIN") for row in rows()]
    source.extend([
        (item("hd", "SENSE", HOWNET, forms=["开发专用"], attrs={"sememe_tree": TREE}), "DEV"),
        (item("hh", "SENSE", HOWNET, forms=["留出专用"], attrs={"sememe_tree": TREE}), "HELDOUT"),
    ])
    return {"items": [{"item": row, "split": split, "family_id": row["knowledge_id"]}
                      for row, split in source]}


class TestExaminer(unittest.TestCase):
    def test_positive_direction_and_two_hop_candidate(self):
        model = Reference(rows())
        exact = query("TRACE_RELATION_PATH", start_id="s1", relation_sequence=["synthetic_parent"] * 2)
        self.assertEqual(model.answer(exact), ("ACCEPTED", [["s1", "s2", "s3"]]))
        self.assertEqual(model.answer(query("GET_RELATIONS", start_id="s2", relation="synthetic_parent")),
                         ("ACCEPTED", [{"relation_id": "a2", "target_id": "s3"}]))
        self.assertEqual(model.answer(query("GET_RELATIONS", start_id="s3", relation="synthetic_parent")),
                         ("UNKNOWN", None))

    def test_sememe_alternatives_paths_and_ambiguity(self):
        model = Reference(rows())
        got = query("GET_SEMEME_PATH", sense_id="hn1", edge_roles=["agent", "patient"])
        self.assertEqual(model.answer(got), ("ACCEPTED", [["synthetic-head", "synthetic-mid", "synthetic-leaf"]]))
        self.assertEqual(model.answer({**got, "edge_roles": ["patient", "agent"]}), ("UNKNOWN", None))
        form = query("LIST_SENSES", source_id=COW, surface_form="测试义")
        self.assertEqual(model.answer(form),
                         ("AMBIGUOUS", {"candidate_senses": ["m1", "m2"], "selected_sense": None}))

    def test_spelling_is_not_identity_and_ili_requires_two_sources(self):
        model = Reference(rows())
        exact = query("CROSSWALK", source_identity_a="s1", source_identity_b="se1")
        self.assertEqual(model.answer(exact), ("ACCEPTED", {"mapping_id": "il1", "method": "EXACT_UNIQUE_ILI"}))
        self.assertEqual(model.answer({**exact, "source_identity_a": "s2"}), ("UNKNOWN", None))
        uncertain = query("IS_IDENTITY_SUPPORTED", source_identity_a="m1", source_identity_b="hn1")
        self.assertEqual(model.answer(uncertain), ("AMBIGUOUS", None))

    def test_disjoint_query_split_and_visibility(self):
        config = cohort()
        one = make(config)
        self.assertEqual(one, make(config))
        dev, held, plan, states, _ = one
        self.assertFalse({q["case_id"] for q in dev} & {q["case_id"] for q in held})
        self.assertTrue(held)
        self.assertTrue(all(set(row) == {"case_id", "query"} for row in queries(dev + held)))
        withheld = [r for r in held if r["family"] == "WITHHELD_FACT"]
        self.assertTrue(withheld)
        self.assertTrue(all(r["expected_status"] == "UNKNOWN" for r in withheld))
        self.assertEqual(set(states), {"BASELINE", "REVOKED", "RESTORED"})
        self.assertEqual(states["REVOKED"][-1]["expected_status"], "ACCEPTED")
        self.assertGreater(len(affected_by(rows(), plan["revoke_item_id"])), 1)

    def test_exact_grade_and_critical_false_accept(self):
        correct = {"case_id": "x", "family": "CROSSWALK", "notes": "same_spelling_identity",
                   "expected_status": "AMBIGUOUS", "expected": None, "critical_control": True}
        scored, failures = grade([correct], [{"case_id": "x", "status": "ACCEPTED", "result": True}])
        self.assertEqual(scored["critical_false_accepts"], 1)
        self.assertEqual(scored["false_identity_merges"], 1)
        self.assertEqual(len(failures), 1)
        with self.assertRaisesRegex(ValueError, "coverage"):
            grade([correct], [])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            grade([correct, correct], [])

    def test_generate_validates_schema_and_refuses_modified_frozen_labels(self):
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            source = folder / "cohort.json"
            source.write_text(json.dumps(cohort(), ensure_ascii=False), encoding="utf-8")
            out = folder / "exam"
            generate(source, out)
            self.assertGreater(check(out)["case_counts"]["HELDOUT"], 0)
            with self.assertRaises(FileExistsError):
                generate(source, out)
            with (out / "gold.json").open("ab") as stream:
                stream.write(b" ")
            with self.assertRaisesRegex(ValueError, "differs"):
                check(out)


if __name__ == "__main__":
    unittest.main()
