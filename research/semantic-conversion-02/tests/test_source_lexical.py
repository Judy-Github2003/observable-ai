"""Codex, 2026-12-02. Scope and identity controls for source lexical contracts."""
import json
import sqlite3
from unittest import TestCase

from scvc02.source_lexical import contextual_weight, cow_projection, cow_upward_index, hownet_projection


def head(name, children=()):
    return {"name": name, "children": children}


def native_sense(*heads, pos="noun"):
    return {"native_sense_id": "source-sense", "pos": pos, "definition_tree": [(root,) for root in heads]}


class LexicalProjectionTests(TestCase):
    def test_child_role_contributes_only_on_exact_parent_and_child(self):
        liquid = {"name": "StateLiquid|液态", "role": "modifier", "children": ()}
        other_role = {**liquid, "role": "domain"}
        refined, proof = hownet_projection(native_sense(head("food|食品", (liquid,))), {})
        unrefined, _ = hownet_projection(native_sense(head("food|食品", (other_role,))), {})
        self.assertEqual(refined, "liquid-food")
        self.assertEqual(unrefined, "food")
        self.assertIn(("modifier", "StateLiquid|液态"), proof.native_roles)
        self.assertEqual(contextual_weight(proof, "小明喝了", "")[0], 1)
        self.assertEqual(contextual_weight(proof, "小明修理", "")[0], 0)

    def test_mixed_branches_and_pos_do_not_get_forced_types(self):
        food, uncertain = head("food|食品"), head("untagged")
        projected, features = hownet_projection(native_sense(food, uncertain), {})
        self.assertIsNone(projected)
        self.assertEqual(features.type_contracts, ())
        projected, _ = hownet_projection(native_sense(food, pos="verb"), {})
        self.assertIsNone(projected)

    def test_part_in_organization_keeps_relation_instead_of_inheriting_type(self):
        whole = {"name": "organization|组织", "role": "whole"}
        projected, features = hownet_projection(native_sense(head("part|部件", (whole,))), {})
        self.assertIsNone(projected)
        self.assertEqual(features.native_roles, (("whole", "organization|组织"),))

    def test_cow_upward_only_for_the_native_synset(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE contract(kind, source, key, pattern, examples)")
        child, parent = "cow-80000001-n", "cow-07557434-n"
        def add(relation, row_source, row_target, direction):
            row = {"native_relation": relation, "source_synset": row_source,
                   "target": row_target, "direction": direction}
            db.execute("INSERT INTO contract VALUES(?,?,?,?,?)", ("lexical_relation", "COW-1.1",
                        f"{relation}|{row_source}", json.dumps(row), json.dumps(["source-witness"])))
        add("hypernym", child, parent, "native_from_to")
        add("hyponym", parent, child, "native_from_to")
        add("hypernym", "cow-80000002-n", parent, "reverse")
        proj = cow_upward_index(db)
        active = cow_projection(proj, f"OA:SCV2:SENSE:COW-1.1:{child}-w123")
        self.assertEqual(active[0], "food")
        self.assertEqual(active[2], ("source-witness",))
        self.assertEqual(cow_projection(proj, f"OA:SCV2:SENSE:COW-1.1:{parent}-w123"), (None, None, ()))
        self.assertNotIn("cow-80000002-n", proj)
