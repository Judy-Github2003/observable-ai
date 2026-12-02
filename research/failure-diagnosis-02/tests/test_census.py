"""Codex, 2026-12-02. Bound historical and diagnostic evidence interpretation."""
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from fda2.census import compare_functional, first_boundary
from capability_grade import graph_matches


class CensusCases(TestCase):
    def test_observation_absence_does_not_turn_into_cause(self):
        self.assertEqual(first_boundary({"graph_N":1},{"generated":[]}),"COMPLETE_ROOT_NOT_OBSERVED")
        self.assertEqual(first_boundary({"graph_N":1},{"generated":None}),"EARLY_CANDIDATE_CAPTURE_UNAVAILABLE")
        self.assertEqual(first_boundary({"graph_N":1},{"generated":[{}]}),"CORRECT_ROOT_NOT_OBSERVED_OTHER_ROOTS_PRESENT")

    def test_top_rank_and_corresponding_adoption_have_distinct_labels(self):
        self.assertEqual(first_boundary({"graph_N":1,"correct_top1":1},{"generated":[{}]}),
                         "FIRST_CORRECT_NOT_ACCEPTED")
        self.assertEqual(first_boundary({"graph_N":1,"wrong_accepted":1},{"generated":[{}]}),
                         "WRONG_ACCEPTANCE")

    def test_functional_comparison_checks_known_fields(self):
        a={"turns":[{"graph":None,"generated":None,"budget":17}],"memory":{}}
        b={"turns":[{"graph":None,"generated":[],"budget":17}],"memory":{}}
        self.assertEqual(compare_functional(a,b),["generated"])

    def test_scope_direction_is_not_alias_equivalence(self):
        a={"predicate":"buy","roles":{}}
        b={"predicate":"read","roles":{}}
        self.assertTrue(graph_matches({"operator":"before","args":[a,b]},
                                      {"operator":"sequence","args":[a,b]}))
        self.assertFalse(graph_matches({"operator":"before","args":[a,b]},
                                       {"operator":"sequence","args":[b,a]}))
