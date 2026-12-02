"""Codex, 2026-12-02. Weighted search and live SCVC02 construction controls."""
import unittest

from scvc02.engine import Candidate, Nominal, entity, operator
from scvc02.teacher import Role
from solver01.constraints import RoleChoice
from solver01.engine import SolverEngine

from solver02.construction import ConstructionAnalysis, attach_knowledge, graded_pairs, scope_drafts
from solver02.search import GradedAnalysis, diverse_rank, role_grade, weighted_bind


def choices(*specs):
    return tuple(RoleChoice(Nominal(entity(name, genre), 4, ()), span)
                 for name, genre, span in specs)


class WeightedDomains(unittest.TestCase):
    def test_typed_support_has_distinct_values(self):
        role = Role("theme", ("food",))
        self.assertEqual(role_grade(role, entity("面包", "food"))[0], "EXACT")
        self.assertEqual(role_grade(role, entity("苹果", "fruit"))[0], "SUBTYPE")
        self.assertEqual(role_grade(role, entity("不详", "entity"))[0], "UNKNOWN")
        self.assertEqual(role_grade(role, entity("书", "book"))[0], "CONFLICT")

    def test_late_lexical_candidate_wins_under_cap(self):
        domain = choices(("书", "book", (0, 1)), ("苹果", "fruit", (0, 1)))
        role = Role("theme", ("food",))
        result = weighted_bind({0: domain}, lambda _, v: role_grade(role, v.graph)[1], max_nodes=3, top_k=1)
        self.assertEqual(result.assignments[0][0].graph["name"], "苹果")
        self.assertEqual(result.limits, ("ASSIGNMENT_CAPACITY",))
        self.assertLess(result.frontier_upper_bound, 0)

    def test_scope_score_selects_child_pairs_first(self):
        a, b = (("a", 0.4), ("b", 0.9)), (("c", 0.8), ("d", -0.3))
        self.assertEqual(list(graded_pairs(a, b, lambda row: row[1], limit=2)),
                         [(("b", 0.9), ("c", 0.8)), (("a", 0.4), ("c", 0.8))])

    def test_invalid_span_rejected_before_solution(self):
        domains = {0: choices(("前", "person", (0, 2))),
                   2: choices(("重叠", "person", (1, 3)), ("后", "person", (2, 3)))}
        result = weighted_bind(domains, lambda _, choice: float(choice.graph["name"] == "重叠"),
                               max_nodes=10, top_k=8)
        self.assertEqual(result.structural_rejections, 1)
        self.assertEqual(result.assignments[0][2].graph["name"], "后")

    def test_node_budget_is_marked(self):
        domains = {0: choices(("甲", "person", (0, 1)), ("乙", "person", (0, 1)))}
        result = weighted_bind(domains, lambda *_: 1.0, max_nodes=1, top_k=6)
        self.assertEqual(result.assignments, ())
        self.assertEqual(result.limits, ("NODE_BUDGET",))
        self.assertEqual(result.frontier, 2)

    def test_diversity_slot_retains_distinct_operator(self):
        def row(name, score):
            return Candidate(operator(name), score, (), "test", True, "b")
        source = (("a", row("cause", 8)), ("b", row("cause", 7)),
                  ("c", row("cause", 6)), ("d", row("contrast", 5)))
        self.assertEqual([key for key, _ in diverse_rank(source, 3)], ["a", "b", "d"])


class LiveEngine(SolverEngine):
    def __init__(self, analysis=GradedAnalysis, disabled=()):
        super().__init__(disabled=("recovery", *disabled))
        self.cls = analysis
        if analysis is ConstructionAnalysis:
            attach_knowledge(self)

    def _work(self, args, forest):
        return self.cls(*args, forest=forest)

    def _capacity(self, beam, budget):
        return beam


def parsed(text, analysis=GradedAnalysis, route="b", disabled=(), beam=16):
    runtime = LiveEngine(analysis, disabled)
    return runtime.parse(text, route=route, trace=True, diagnostic=True, beam=beam)


def graphs(result):
    return [row["graph"] for row in result["trace"]["pre_display"]]


def root(result, operation):
    return [g for g in graphs(result) if g.get("operator") == operation]


class IntegratedSearch(unittest.TestCase):
    def test_b_soft_factor_actually_proposes_conflict_graph(self):
        text = "小王吃书"
        with_soft = parsed(text)
        hard = parsed(text, disabled=("soft-role",))
        self.assertTrue(any(g.get("predicate") == "eat" for g in graphs(with_soft)))
        self.assertFalse(any(g.get("predicate") == "eat" for g in graphs(hard)))
        self.assertGreater(with_soft["trace"]["branches"][0]["graded"]["binding_expansions"], 0)

    def test_a_finish_retains_conflict_but_does_not_prove_it(self):
        result = parsed("小王吃书", route="a")
        self.assertTrue(any(g.get("predicate") == "eat" for g in graphs(result)))
        self.assertNotEqual(result["trace"]["proof_status"], "RESOLVED")
        self.assertTrue(any(any(issue["code"] == "ROLE_TYPE_MISMATCH" for issue in view["issues"])
                            for view in result["trace"]["validations"]))

    def test_missing_roles_visible_and_separate_from_conflicts(self):
        result = parsed("送给小李")
        self.assertTrue(any(g.get("missing_roles") for g in graphs(result)))
        events = result["trace"]["branches"][0]["trace"]
        factors = [entry["factors"] for entry in events if entry["stage"] == "graded_finish"]
        self.assertTrue(any(term["feature"] == "open" for observation in factors for term in observation))

    def test_score_provenance_has_actual_contributions(self):
        result = parsed("小王吃苹果")
        grades = [entry for entry in result["trace"]["branches"][0]["trace"] if entry["stage"] == "graded_finish"]
        self.assertTrue(grades)
        score = grades[0]
        self.assertTrue(score["contract_ids"])
        self.assertAlmostEqual(score["local_score"], sum(term["contribution"] for term in score["factors"]))

    def test_ordinary_transfer_roles_survive(self):
        result = parsed("小王把苹果放进盒子")
        expected = {"agent": "小王", "theme": "苹果", "location": "盒子"}
        self.assertTrue(any(g.get("predicate") == "place"
                            and {role: val["name"] for role, val in g["roles"].items()} == expected
                            for g in graphs(result)))

    def test_retention_reports_removed_reachable_graphs(self):
        result = parsed("先小王买书，再小李去学校", beam=1)
        branch = result["trace"]["branches"][0]
        self.assertEqual(sum(row["retained"] for row in branch["root_before_beam"]), 1)
        losses = [entry for entry in branch["pruning"] if entry["reason"] == "GRADED_SPAN_CAPACITY"]
        self.assertTrue(losses)
        self.assertTrue(all(len(item["omitted_graph_ids"]) == item["discarded"] for item in losses))


class IntegratedConstructions(unittest.TestCase):
    def test_later_generates_complete_shared_arguments(self):
        text = "小王买了一本书，后来送给小李"
        baseline = parsed(text)
        changed = parsed(text, ConstructionAnalysis)
        self.assertFalse(root(baseline, "sequence"))
        rows = root(changed, "sequence")
        self.assertTrue(any(g["args"][1]["roles"].get("agent", {}).get("name") == "小王"
                            and g["args"][1]["roles"].get("theme", {}).get("name") == "书"
                            and g["args"][1]["roles"].get("recipient", {}).get("name") == "小李"
                            for g in rows))

    def test_later_shell_preserves_explicit_second_actor(self):
        answer = parsed("小王买了书，后来小张把书送给小李", ConstructionAnalysis)
        self.assertTrue(any(row["args"][1]["roles"].get("agent", {}).get("name") == "小张"
                            for row in root(answer, "sequence")))
        self.assertFalse(any(row["args"][1]["roles"].get("agent", {}).get("name") == "小王"
                             for row in root(answer, "sequence")))

    def test_negated_antecedent_does_not_share_confirmed_actor(self):
        answer = parsed("小王没买书，后来送给小李", ConstructionAnalysis)
        self.assertFalse(any(row["args"][1]["roles"].get("agent", {}).get("name") == "小王"
                             for row in root(answer, "sequence")))

    def test_rectification_scopes_only_first_operand(self):
        answer = parsed("不是小王买书，而是小李买书", ConstructionAnalysis)
        rows = root(answer, "contrast")
        self.assertTrue(any(row["args"][0].get("operator") == "negation"
                            and row["args"][1]["roles"]["agent"]["name"] == "小李" for row in rows))

    def test_conjoined_disposal_keeps_theme_and_recipient(self):
        answer = parsed("小王不仅买了书，而且把书给了小李", ConstructionAnalysis)
        self.assertTrue(any(row["args"][1]["roles"].get("recipient", {}).get("name") == "小李"
                            and row["args"][1]["roles"].get("agent", {}).get("name") == "小王"
                            for row in root(answer, "and")))

    def test_transfer_relay_requires_same_explicit_actor(self):
        licensed = parsed("小王把书交给老师，老师转给学生", ConstructionAnalysis)
        mismatched = parsed("小王把书交给老师，小张转给学生", ConstructionAnalysis)
        self.assertTrue(any(row["args"][1]["roles"].get("theme", {}).get("name") == "书"
                            for row in root(licensed, "sequence")))
        self.assertFalse(root(mismatched, "sequence"))

    def test_complement_holding_retains_inner_actor(self):
        result = parsed("小王看见小李拿着书", ConstructionAnalysis)
        rows = [g for g in graphs(result) if g.get("predicate") == "see-event"]
        self.assertTrue(any(g["roles"]["experiencer"]["name"] == "小王"
                            and g["roles"]["content"]["predicate"] == "hold-in-hand"
                            and g["roles"]["content"]["roles"]["agent"]["name"] == "小李" for g in rows))

    def test_quote_markers_do_not_split_outer_clause(self):
        text = "小王说“我吃梨，后来喝牛奶”"
        self.assertFalse(scope_drafts(text, 0, len(text)))

    def test_combination_weight_effect_is_auditable(self):
        answer = parsed("小王买了书，后来送给小李", ConstructionAnalysis)
        events = [event for event in answer["trace"]["branches"][0]["trace"]
                  if event["stage"] == "graded_scope_join"]
        self.assertTrue(events)
        self.assertAlmostEqual(sum(events[0]["child_scores"]) / 2 + .06 * len(events[0]["shared"]),
                               events[0]["propagated_score"])

    def test_construction_ablation_restores_no_relay(self):
        result = parsed("小王把书交给老师，老师转给学生", ConstructionAnalysis, disabled=("new-construction",))
        self.assertFalse(root(result, "sequence"))


if __name__ == "__main__":
    unittest.main()
