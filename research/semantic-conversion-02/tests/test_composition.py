"""Codex, 2026-12-02: R02 graph and role-control unit tests."""
import unittest

from scvc02.composition import (
    bind_slot, content_index, control_subject, controlled_content, has_free_query, open_slots,
    prefix_scopes, quantified_graphs, realizable_quantifier, suffix_scopes, well_bound,
)
from scvc02.teacher import Frame, Role


def noun(word, *, kind="person", determiner=None):
    return {"kind": "entity", "name": word, "type": kind, "determiner": determiner}


def event(predicate, roles, missing=()):
    result = {"kind": "event", "predicate": predicate, "roles": roles, "aspect": None}
    if missing:
        result["missing_roles"] = list(missing)
    return result


def operator(key, *args):
    return {"kind": "operator", "operator": key, "args": list(args)}


class CompositionTests(unittest.TestCase):
    def test_backward_scope_distinguishes_uncertainty_and_certainty_over_negation(self):
        positive = "小王不一定会去"
        negative = "小王一定不会去"
        uncertain = {item.operators for item in suffix_scopes(positive, 0, positive.index("去"))
                     if item.boundary == 2}
        certain = {item.operators for item in suffix_scopes(negative, 0, negative.index("去"))
                   if item.boundary == 2}
        self.assertEqual(uncertain, {("uncertain", "able"), ("uncertain", "future")})
        self.assertEqual(certain, {("certain", "negation", "able"), ("certain", "negation", "future")})

    def test_forward_scope_preserves_event_denial_and_modal_aliases(self):
        text = "没能读书"
        match = prefix_scopes(text, 0, len(text))
        result, = [item for item in match if item.boundary == text.index("读")]
        self.assertEqual(result.operators, ("not_actual", "able"))
        self.assertTrue(result.evidence[0].endswith("unsuccessful-capacity"))
        self.assertEqual(prefix_scopes("书能读", 0, 3), ())
        with self.assertRaises(ValueError):
            prefix_scopes(text, 1, 0)
        with self.assertRaises(ValueError):
            prefix_scopes(text, 0, len(text), 7)

    def test_content_role_is_declared_by_frame_contract(self):
        speaker = Role("speaker", ("person",))
        location = Role("theme", ("entity",))
        claim = Role("content", ("proposition", "information"))
        self.assertEqual(content_index(Frame("lexically-new", (), (speaker, claim))), 1)
        self.assertIsNone(content_index(Frame("connector", (), (speaker, location))))
        ambiguous = Frame("two-contents", (), (claim, Role("action", ("event",))))
        self.assertIsNone(content_index(ambiguous))

    def test_negated_content_can_bind_one_typed_subject(self):
        actor = noun("小王")
        book = noun("书", kind="book")
        child = operator("not_actual", event("read", {"theme": book}, ("agent",)))
        calls = []

        def accepts(inner, role, argument):
            calls.append((inner["predicate"], role, argument["type"]))
            return role == "agent" and argument["type"] == "person"

        valid = controlled_content("want", actor, child, accepts)
        self.assertEqual(calls, [("read", "agent", "person")])
        self.assertEqual(valid["operator"], "not_actual")
        self.assertEqual(valid["args"][0]["roles"]["agent"], actor)
        self.assertNotIn("missing_roles", valid["args"][0])
        self.assertEqual(child["args"][0]["missing_roles"], ["agent"])
        self.assertIsNone(controlled_content("believe", actor, child, accepts))
        self.assertIsNone(controlled_content("want", book, child, accepts))
        self.assertIsNone(controlled_content("want", actor, operator("quote", child), accepts))

    def test_nonunique_and_occupied_holes_are_not_filled(self):
        actor = noun("小王")
        empty = event("read", {}, ("agent", "theme"))
        allow = lambda inner, role, argument: True
        self.assertIsNone(control_subject(empty, actor, allow))
        particular = event("read", {"agent": actor}, ("agent",))
        stale, = open_slots(particular)
        self.assertIsNone(bind_slot(particular, stale, noun("小李")))
        self.assertIsNone(bind_slot(event("write", {}, ("agent",)), stale, actor))

    def test_quantifier_binding_is_distinct_from_interrogation(self):
        people = noun("学生", determiner="每个")
        book = noun("书", kind="book")
        read = event("read", {"agent": people, "theme": book})
        nested, = quantified_graphs(operator("not_actual", read))
        self.assertEqual(nested["operator"], "forall")
        domain, body = nested["args"]
        self.assertEqual(domain["name"], "学生")
        self.assertIsNone(domain["determiner"])
        self.assertEqual(body["operator"], "not_actual")
        variable = body["args"][0]["roles"]["agent"]
        self.assertEqual(variable["variable_id"], nested["binder"]["variable_id"])
        self.assertTrue(well_bound(nested))
        self.assertFalse(has_free_query(nested))
        self.assertFalse(well_bound(variable))
        restored = realizable_quantifier(nested)
        self.assertEqual(restored["operator"], "not_actual")
        self.assertEqual(restored["args"][0]["roles"]["agent"], people)
        denied_universal = operator("negation", nested)
        self.assertNotEqual(denied_universal["operator"], nested["operator"])

    def test_multiple_quantifier_orders_survive_without_claiming_rendering(self):
        people = noun("学生", determiner="所有")
        books = noun("书", kind="book", determiner="一些")
        graph = event("read", {"agent": people, "theme": books})
        alternatives = quantified_graphs(graph)
        self.assertEqual({item["operator"] for item in alternatives}, {"forall", "exists"})
        self.assertTrue(all(well_bound(item) for item in alternatives))
        self.assertTrue(all(realizable_quantifier(item) is None for item in alternatives))

    def test_quoted_wh_is_local_and_partial_graph_does_not_bind_domain(self):
        query = {"kind": "variable", "name": "谁", "type": "person"}
        graph = event("arrive", {"agent": query})
        self.assertTrue(has_free_query(graph))
        self.assertFalse(has_free_query(operator("question", graph)))
        self.assertFalse(has_free_query(operator("quote", graph)))
        incomplete = event("read", {"agent": noun("学生", determiner="每")}, ("theme",))
        self.assertEqual(quantified_graphs(incomplete), (incomplete,))
        self.assertIsNone(realizable_quantifier({"operator": "forall", "args": [noun("学生"), graph]}))


if __name__ == "__main__":
    unittest.main()
