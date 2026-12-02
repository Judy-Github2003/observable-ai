"""Teacher contract and independently specified expression controls. Codex, 2026-12-02."""

import unittest

from scv2.realization import realize, realize_detailed
from scv2.teacher import FRAMES_BY_KEY, LEXEMES, is_a, validate_teacher


def entity(name, semantic_type, **features):
    return {"kind": "entity", "name": name, "type": semantic_type, **features}


def event(predicate, **roles):
    return {"kind": "event", "predicate": predicate, "roles": roles}


def scoped(operator, *args):
    return {"kind": "operator", "operator": operator, "args": list(args)}


class TeacherContractTests(unittest.TestCase):
    def test_inventory_and_distinct_senses(self):
        validate_teacher()
        phone = {sense.semantic_type for sense in LEXEMES if sense.surface == "电话"}
        kai = {sense.key for sense in LEXEMES if sense.surface == "开" and sense.category == "V"}
        self.assertEqual(phone, {"device", "information"})
        self.assertEqual(kai, {"drive", "open-container", "open-venue"})
        self.assertTrue(is_a("ticket", "information"))
        self.assertFalse(is_a("institution", "organization"))

    def test_role_selection_is_sense_specific(self):
        apple = entity("苹果", "fruit")
        cat = entity("猫", "animal")
        self.assertIsNone(FRAMES_BY_KEY["eat"].binding_issue({"agent": cat, "theme": apple}))
        self.assertEqual(FRAMES_BY_KEY["read"].binding_issue({"agent": cat, "theme": apple}),
                         "role_type:agent")
        financial_asset = entity("股份", "financial")
        company = entity("公司", "organization")
        self.assertIsNone(FRAMES_BY_KEY["pledge"].binding_issue(
            {"pledgor": company, "pledged_asset": financial_asset}
        ))
        self.assertEqual(FRAMES_BY_KEY["pledge"].binding_issue(
            {"pledgor": apple, "pledged_asset": company}
        ), "role_type:pledgor")

    def test_completed_lexical_result_is_distinct(self):
        self.assertIsNone(FRAMES_BY_KEY["eat"].effect)
        self.assertEqual(FRAMES_BY_KEY["eat-up"].effect, "consumed")
        self.assertEqual(FRAMES_BY_KEY["finish-writing"].effect, "written")


class RealizationTests(unittest.TestCase):
    def setUp(self):
        self.actor = entity("小明", "person")
        self.other = entity("小红", "person")
        self.book = entity("小说", "book", quantity=2, modifiers=["new"])
        self.apple = entity("苹果", "fruit")

    def test_transfer_preserves_bindings_across_voices(self):
        graph = event("give", agent=self.actor, theme=self.book, recipient=self.other)
        self.assertEqual(realize(graph), "小明给小红两本新小说。")
        self.assertEqual(realize(graph, "ba"), "小明把两本新小说交给小红。")
        self.assertEqual(realize(graph, "passive"), "两本新小说被小明交给小红。")
        reversed_graph = event("give", agent=self.other, theme=self.book, recipient=self.actor)
        self.assertEqual(realize(reversed_graph), "小红给小明两本新小说。")

    def test_disposal_and_material_role_guard(self):
        box = entity("纸盒", "container", region="inside")
        self.assertEqual(realize(event("place", agent=self.actor, theme=self.book, location=box)),
                         "小明把两本新小说放在纸盒里。")
        malformed = event("place", agent=self.actor, theme=self.book, location=self.other)
        self.assertEqual(realize_detailed(malformed).reason, "role_type:location")
        self.assertEqual(realize_detailed(event("give", agent=self.actor, theme=self.book)).reason,
                         "missing_role:recipient")

    def test_scope_order_remains_visible(self):
        eating = event("eat", agent=self.actor, theme=self.apple)
        negation_wide = scoped("negation", scoped("possible", eating))
        possibility_wide = scoped("possible", scoped("negation", eating))
        self.assertEqual(realize(negation_wide), "小明不可能吃苹果。")
        self.assertEqual(realize(possibility_wide), "小明可能不吃苹果。")
        report = realize_detailed(negation_wide)
        self.assertIn("OA:SCV2:DEF:REALIZE:scope-possible", report.operations)
        self.assertIn("OA:SCV2:DEF:REALIZE:scope-negation", report.operations)

    def test_condition_and_quote_preserve_relation(self):
        assumption = event("eat", agent=self.actor, theme=self.apple)
        consequence = event("read", agent=self.actor, theme=self.book)
        self.assertEqual(realize(scoped("conditional", assumption, consequence)),
                         "如果小明吃苹果，小明就读两本新小说。")
        self.assertEqual(realize(scoped("quote", self.other, scoped("negation", consequence))),
                         "小红说：“小明不读两本新小说。”")

    def test_question_preserves_variable_type_and_bound_arguments(self):
        unknown = {"kind": "variable", "name": "x", "type": "person"}
        delivery = event("give", agent=self.actor, theme=self.book, recipient=unknown)
        self.assertEqual(realize(scoped("question", delivery)), "小明给谁两本新小说？")
        eating = event("eat", agent=self.actor, theme=self.apple)
        self.assertEqual(realize(scoped("question", eating)), "小明吃苹果吗？")

    def test_nominal_association_and_relative_clause_preserve_adverbial(self):
        associated = entity("报告", "document", attributed_to=self.other)
        graph = {**event("read", agent=self.actor, theme=associated), "adverbial": "正在"}
        self.assertEqual(realize(graph), "小明正在读小红的报告。")
        relative = entity("报告", "document", relative={"predicate": "read", "head_role": "theme",
                          "roles": {"agent": self.actor}, "aspect": None, "adverbial": "正在"})
        self.assertEqual(realize(relative), "小明正在读的报告")

    def test_declines_to_drop_aspect_or_unrecognized_meaning(self):
        complete = {**event("eat", agent=self.actor, theme=self.apple), "aspect": "perfective"}
        self.assertEqual(realize(complete), "小明吃了苹果。")
        self.assertIsNone(realize(scoped("not_actual", complete)))
        self.assertIsNone(realize(scoped("mystery", complete)))


if __name__ == "__main__":
    unittest.main()
