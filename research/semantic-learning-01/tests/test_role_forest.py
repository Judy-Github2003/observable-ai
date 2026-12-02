"""Codex, 2026-12-02. Controls for the role-forest compiler and its gradient."""
from itertools import product
from math import exp, log
from unittest import TestCase

from sl01.packed import numerical
from sl01.role_forest import BASE_OFFSET, compile_role_forest, UnfactorableRoleForest


def option(identity, span, offset, factor=1.0):
    return {"id":identity, "span":span, "features":{"type-support":factor}, "offset":offset,
            "sources":("T:"+identity,)}


def inputs():
    return {
        "agent": [option("actor-wide",(0,2),.9),option("actor-thin",(0,1),.2,-.2)],
        "theme": [option("overlap",(1,3),.25,-.4),option("adjacent",(2,3),.1)],
        "recipient": [option("direct",(4,5),.3),option("alternate",(4,5),.4)],
    }


def compile_layout(domains, **kwargs):
    return compile_role_forest(domains,predicate="give",construction="dative",anchor=(3,4),**kwargs)


class TestRoleForest(TestCase):
    def test_overlapping_components_and_cartesian_counts(self):
        compiled = compile_layout(inputs())
        self.assertEqual(compiled.counts["components"],2)
        self.assertEqual(compiled.counts["derivations"],6)
        self.assertEqual(len(compiled.forest[compiled.root][0].children),2)
        self.assertEqual({r[3] for r in compiled.premises.values() if r[0]=="agent"},
                         {("T:actor-wide",),("T:actor-thin",)})

    def test_exact_partition_and_risk_against_independent_enumeration(self):
        domains=inputs()
        weights={"type-support":.27}
        compiled=compile_layout(domains,labels={"theme":["adjacent"]})
        total=gold=risk=0.
        for agent, theme, recipient in product(*domains.values()):
            if agent["span"][1]>theme["span"][0]:
                continue
            log_weight=sum(x["offset"]+.27*x["features"]["type-support"]
                           for x in (agent,theme,recipient))
            value=exp(log_weight)
            total+=value
            if theme["id"]=="adjacent":
                gold+=value
            else:
                risk+=value
        result=compiled.evaluate(weights)
        self.assertAlmostEqual(result["log_z"],log(total))
        self.assertAlmostEqual(result["risk"],risk/total)
        self.assertAlmostEqual(compiled.evaluate_nll(weights)["loss"],log(total/gold))
        finite=numerical(compiled.forest,compiled.root,compiled.score_weights(weights),"type-support")
        self.assertAlmostEqual(result["gradient"]["type-support"],finite,places=8)
        self.assertNotIn(BASE_OFFSET,result["gradient"])

    def test_exact_empty_and_no_reference_status(self):
        neutral=compile_layout({})
        self.assertEqual(neutral.counts["derivations"],1)
        self.assertEqual(neutral.evaluate_nll({})["status"],"UNOBSERVED_REFERENCE")
        conflicted=compile_layout(inputs(),labels={"agent":["actor-wide"],"theme":["overlap"]})
        self.assertEqual(conflicted.evaluate_nll({}),{"status":"NO_REFERENCE_ASSIGNMENT","gradient":{}})

    def test_identity_duplicates_cannot_multiply_derivation_mass(self):
        row=option("actor",(0,1),.1)
        repeated=compile_layout({"agent":[row,row]})
        self.assertEqual(repeated.counts["derivations"],1)
        with self.assertRaisesRegex(UnfactorableRoleForest,"conflicting-choice-identity"):
            compile_layout({"agent":[row,dict(row,offset=.3)]})

    def test_impossible_layout_is_not_asserted_independent(self):
        with self.assertRaisesRegex(UnfactorableRoleForest,"unsatisfiable-overlap"):
            compile_layout({"agent":[option("a",(0,2),0)],
                            "theme":[option("t",(1,3),0)]})
        with self.assertRaisesRegex(UnfactorableRoleForest,"empty-role-domain"):
            compile_layout({"agent":[]})

    def test_state_cap_is_explicit(self):
        with self.assertRaisesRegex(UnfactorableRoleForest,"state-budget"):
            compile_layout(inputs(),max_states=1)
        with self.assertRaisesRegex(UnfactorableRoleForest,"edge-budget"):
            compile_layout(inputs(),max_edges=1)

    def test_fixed_baseline_cannot_be_retrained(self):
        compiled=compile_layout(inputs())
        with self.assertRaisesRegex(ValueError,"baseline offsets are fixed"):
            compiled.evaluate({BASE_OFFSET:0.})

    def test_context_value_without_span_creates_no_false_conflict(self):
        compiled=compile_layout({"agent":[option("context",None,0)],
                                 "theme":[option("term",(0,1),.12)]})
        self.assertEqual(compiled.counts["components"],2)
        self.assertEqual(compiled.counts["derivations"],1)
