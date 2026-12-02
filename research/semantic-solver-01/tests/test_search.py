"""Codex, 2026-12-02: verify frozen-graph packing and delayed role constraints."""

import unittest

from scvc02.engine import Nominal, entity, operator
from scvc02.teacher import Frame, Role
from solver01.constraints import Constraint, RoleChoice, delayed_bindings, solve
from solver01.forest import PackedForest


def nominal(name, typ="person"):
    return Nominal(entity(name, typ), 1, (f"T:test:{name}",))


def event(theme=None):
    roles = {"agent": entity("小王", "person")}
    if theme:
        roles["theme"] = entity(theme, "book")
    return {"kind": "event", "predicate": "read", "roles": roles, "aspect": None}


class ForestTests(unittest.TestCase):
    def test_routes_keep_individual_provenance_when_graphs_merge(self):
        forest = PackedForest()
        first = forest.add(event("书"), route="a", span=(0, 4), construction="active",
                           evidence=("T:a",), score=2, complete=True, premises=("a.child",))
        second = forest.add(dict(reversed(tuple(event("书").items()))),
                            route="b", span=(0, 4), construction="active",
                            evidence=("T:b",), score=4, complete=True, premises=("b.child",))
        self.assertIs(first, second)
        row, = forest.ranked((0, 4))
        self.assertEqual(row["routes"], ["a", "b"])
        self.assertEqual(row["evidence"], ["T:a", "T:b"])
        self.assertEqual([v["premises"] for v in row["derivations"]], [("a.child",), ("b.child",)])
        self.assertEqual(row["graph"], event("书"))
        self.assertEqual(list(row["graph"]["roles"]), ["agent", "theme"])
        self.assertEqual(forest.snapshot()["equivalent_derivations_packed"], 1)

    def test_distinct_operators_share_elements_without_merging_roots(self):
        forest = PackedForest()
        left, right = event("小说"), event("教材")
        for name, args in (("conditional", (left, right)), ("conditional", (right, left)),
                           ("cause", (left, right))):
            forest.add(operator(name, *args), route="a", span=(0, 9), construction="paired")
        self.assertEqual(len(forest.ranked((0, 9))), 3)
        self.assertGreater(forest.snapshot()["shared_nodes_reused"], 0)
        self.assertEqual({row["graph"]["args"][0]["roles"]["theme"]["name"]
                          for row in forest.ranked((0, 9))}, {"小说", "教材"})

    def test_root_and_subspan_can_share_payload_without_merging_occurrences(self):
        forest = PackedForest()
        g = event("书")
        first = forest.add(g, route="b", span=(0, 4), construction="active")
        other = forest.add(g, route="b", span=(6, 10), construction="active")
        self.assertEqual(first.graph_id, other.graph_id)
        self.assertNotEqual(first.span, other.span)
        self.assertEqual(forest.snapshot()["span_buckets"], 2)
        self.assertEqual(forest.snapshot()["alternatives"], 2)
        self.assertEqual(forest.snapshot()["interned_nodes"], 5)

    def test_alternative_cap_marks_loss_but_still_adds_equivalent_derivation(self):
        forest = PackedForest(max_alternatives=1)
        forest.add(event("教材"), route="a", span=(0, 5), construction="active")
        self.assertIsNone(forest.add(event("小说"), route="b", span=(0, 5), construction="active"))
        forest.add(event("教材"), route="b", span=(0, 5), construction="active")
        self.assertEqual(forest.ranked((0, 5))[0]["routes"], ["a", "b"])
        self.assertTrue(forest.truncated)
        omission, = forest.snapshot()["omissions"]
        self.assertEqual(omission["reason"], "forest_alternative_budget")
        self.assertEqual(omission["route"], "b")
        self.assertEqual(omission["span"], (0, 5))
        self.assertIsNotNone(omission["graph_id"])

    def test_node_budget_never_leaves_orphan_packing(self):
        forest = PackedForest(max_nodes=4)
        self.assertIsNone(forest.add(event("小说"), route="a", span=(0, 5), construction="active"))
        self.assertEqual(forest.snapshot()["interned_nodes"], 0)
        self.assertEqual(forest.snapshot()["omissions"][0]["reason"], "forest_node_budget")

    def test_distinct_span_generator_loss_is_visible_even_when_display_is_empty(self):
        forest = PackedForest()
        forest.note_omission("generator_budget", route="b", span=(3, 9))
        self.assertEqual(forest.ranked((0, 10)), [])
        self.assertTrue(forest.truncated)
        self.assertEqual(forest.snapshot()["omissions"][0]["span"], (3, 9))

    def test_cycle_rejection_visible_and_input_mutation_cannot_change_stored_graph(self):
        forest = PackedForest()
        g = event("书")
        packed = forest.add(g, route="a", span=(0, 4), construction="active")
        g["roles"]["theme"]["name"] = "被修改"
        self.assertEqual(forest.get_graph(packed.graph_id), event("书"))
        g["roles"]["bad"] = g
        self.assertIsNone(forest.add(g, route="b", span=(0, 4), construction="active"))
        self.assertEqual(forest.snapshot()["omissions"][0]["reason"], "unpackable_graph")
        self.assertFalse(forest.truncated)

    def test_depth_limit_is_budget_loss(self):
        forest = PackedForest()
        graph = event("书")
        for _ in range(60):
            graph = operator("negation", graph)
        self.assertIsNone(forest.add(graph, route="b", span=(0, 70), construction="unary"))
        self.assertTrue(forest.truncated)
        self.assertEqual(forest.snapshot()["omissions"][0]["reason"], "forest_depth_budget")


class ConstraintTests(unittest.TestCase):
    def test_pair_rules_must_share_a_witness(self):
        rules = (Constraint("same", ("l", "r"), lambda left, right: left == right),
                 Constraint("different", ("r", "l"), lambda right, left: right != left))
        result = solve({"l": [1, 2], "r": [1, 2]}, rules, max_nodes=1, trace=True)
        self.assertEqual(result.status, "UNSAT")
        self.assertEqual(result.visited_nodes, 1)
        self.assertEqual(result.trace[0]["rules"], ("same", "different"))

    def test_mrv_and_rollback_keep_both_valid_assignments(self):
        domains = {"three": [1, 2, 3], "two": [1, 2]}
        rules = (Constraint("equal", ("three", "two"), lambda a, b: a == b),)
        respective = solve(domains, rules, trace=True)
        self.assertEqual(respective.solutions, ({"three": 1, "two": 1}, {"three": 2, "two": 2}))
        self.assertEqual(respective.trace, solve(domains, rules, trace=True).trace)
        steps = [t for t in respective.trace if t["event"] == "backtrack"]
        self.assertEqual([t["solutions_added"] for t in steps], [1, 1])
        self.assertEqual(domains["three"], [1, 2, 3])

    def test_node_and_check_limits_are_never_unsat(self):
        result = solve({"role": [1, 2]}, (), max_nodes=1)
        self.assertEqual(result.status, "BUDGET_EXHAUSTED")
        self.assertIn(("constraint_node_budget",), result.reasons)
        result = solve({"role": [1, 2]}, (Constraint("test", ("role",), bool),), max_checks=1)
        self.assertEqual(result.status, "BUDGET_EXHAUSTED")
        self.assertIn(("constraint_check_budget",), result.reasons)

    def test_solution_limit_exhaustive_only_if_no_remaining_branch(self):
        only = solve({"role": [1]}, (), max_solutions=1)
        more = solve({"role": [1, 2]}, (), max_solutions=1)
        self.assertTrue(only.exhaustive)
        self.assertFalse(more.exhaustive)
        self.assertEqual(more.solutions, ({"role": 1},))

    def test_propagation_ablation_matches_solutions_and_uses_more_branches(self):
        constraints = (
            Constraint("one", ("a",), lambda value: value == 1),
            Constraint("same", ("a", "b"), lambda a, b: a == b),
            Constraint("same", ("b", "c"), lambda b, c: b == c),
        )
        domains = dict.fromkeys("abc", range(1, 5))
        fast = solve(domains, constraints, max_nodes=512)
        slow = solve(domains, iter(constraints), max_nodes=512, propagate=False)
        self.assertEqual(fast.solutions, slow.solutions)
        self.assertLess(fast.visited_nodes, slow.visited_nodes)
        self.assertEqual(fast.visited_nodes, 1)

    def test_typed_frame_and_directed_span_select_a_real_binding(self):
        frame = Frame("read", ("读",), (Role("agent", ("person",)), Role("theme", ("document",))))
        result = delayed_bindings(frame, {
            0: (RoleChoice(nominal("小王"), (0, 2)), RoleChoice(nominal("陌生", "unknown"), (0, 2))),
            1: (RoleChoice(nominal("小说", "book"), (3, 5)), RoleChoice(nominal("教材", "book"), (1, 3))),
        }, order=(0, 1), trace=True)
        binding, = result.bindings
        self.assertEqual([binding[i].graph["name"] for i in (0, 1)], ["小王", "小说"])
        self.assertEqual(result.status, "SAT")
        self.assertEqual(result.pruned_values, 2)
        self.assertEqual({t["rules"][0] for t in result.trace if t["event"] == "propagated"},
                         {"role_type:agent", "directed_span_order"})

    def test_scope_and_identity_constraints_are_independent(self):
        frame = Frame("transfer", ("给",), (Role("agent", ("person",)), Role("recipient", ("person",))))
        alice = nominal("小李")
        result = delayed_bindings(frame, {
            0: (RoleChoice(alice, scope=("assertion",)),),
            1: (RoleChoice(alice, scope=("quote",)), RoleChoice(alice, scope=("assertion", "nested")),
                RoleChoice(nominal("小王"), scope=("assertion",))),
        }, scope=((0, 1),), equal=((0, 1),), trace=True)
        binding, = result.bindings
        self.assertIs(binding[0], alice)
        self.assertIs(binding[1], alice)
        self.assertEqual(result.pruned_values, 2)

    def test_bound_variables_and_undeclared_role_are_not_positive_matches(self):
        frame = Frame("sleep", ("睡",), (Role("agent", ("person",)),))
        variable = Nominal({"kind": "variable", "variable_id": "binder:agent",
                            "type": "person", "name": "agent"}, 1, ("T:test:bound",))
        domains = {0: (RoleChoice(variable),)}
        self.assertEqual(delayed_bindings(frame, domains, bound_variables=("binder:agent",)).status, "SAT")
        self.assertEqual(delayed_bindings(frame, domains, bound_variables=()).status, "UNSAT")
        self.assertEqual(delayed_bindings(frame, {1: domains[0]}).reasons, (("undeclared_role", "sleep"),))


if __name__ == "__main__":
    unittest.main()
