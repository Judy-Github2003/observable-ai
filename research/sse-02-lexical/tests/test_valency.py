"""Codex, 2026-12-03. Check valency provenance, replay and teaching scope."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

TASK = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TASK), str(TASK.parent / "standard-chinese-01r"),
                str(TASK.parent / "standard-chinese-01")]
from sse.cores import extract, realize
from sse02.grammar import analyze, make_reference, validate_syntax
from sse02.valency import ValencyProvider, VERSION


def sample(text_tags):
    tokens = []
    start = 0
    for surface, pos in text_tags:
        stop = start + len(surface)
        tokens.append({"surface":surface,"span":[start,stop],"pos_candidates":[pos],
                       "sense_candidates":[{"pos":pos,"semantic_type":None}],"pos_selected":None})
        start=stop
    return tokens


def observed_contract(family="transitive"):
    return {"family":family,"required":["object"],"optional":[],"source":"UD-fixture",
            "authority":"UD_REPEATED_CONSTRUCTION", "evidence":["unit:native:1","unit:native:2"],
            "construction":"SVO","confidence":"test-fixture","contrasts":["no overt object"]}


class ValencyGateTests(unittest.TestCase):
    def setUp(self):
        self.stage=TemporaryDirectory()
        self.addCleanup(self.stage.cleanup)
        self.sidecar=Path(self.stage.name)/"train.test.json"
        fixture={form: {"counts":{"UD:SVO":2},"distinct_subjects":{"SVO":2},
                        "licensed":[observed_contract()],"native_contract_count":0}
                 for form in ("硝化", "在")}
        self.sidecar.write_text(json.dumps({"version":VERSION,"entries":fixture},ensure_ascii=False),
                                encoding="utf-8")
        self.input=sample([("小王","PROPN"),("硝化","VERB"),("原料","NOUN"),("。","PUNCT")])
        self.provider=ValencyProvider(self.sidecar)

    def test_exploration_generates_verb_without_license(self):
        gate=analyze(self.input,provider=ValencyProvider(self.sidecar,mode="explore"))
        self.assertNotEqual(gate["admission"]["status"],"ACCEPT")
        self.assertIn("verbal",gate["diagnostic"]["generated_rules"])
        self.assertIn("VERB_WITHOUT_INDEPENDENT_LICENSE",gate["admission"]["reason_codes"])
        self.assertFalse(gate["diagnostic"]["valency"][0]["licensed"])

    def test_real_independent_replay_consumes_licensed_frame(self):
        gate=analyze(self.input,provider=self.provider)
        self.assertEqual(gate["admission"]["status"],"ACCEPT")
        self.assertEqual(validate_syntax(self.input,gate["syntax"],provider=self.provider),(True,None))
        self.assertFalse(validate_syntax(self.input,gate["syntax"],provider=ValencyProvider())[0])
        structure=extract(self.input,gate["syntax"])
        self.assertEqual(structure["cores"][0]["predicate"]["head"],"硝化")
        self.assertEqual(structure["cores"][0]["objects"][0]["head"],"原料")
        self.assertTrue(realize("小王硝化原料。",self.input,gate["syntax"],structure)["valid"])
        clause=next(n for n in gate["syntax"]["nodes"] if n.get("features",{}).get("frame_provenance"))
        self.assertFalse(clause["features"]["frame_provenance"]["semantic_execution_licensed"])

    def test_teacher_v_and_d2_are_independent_interventions(self):
        teacher=ValencyProvider().with_review({"硝化":"transitive"})
        tree=("sentence-ending", ("nominal-vp", ("nominal",(0,"N","PROPN")),
                                 ("object",("verbal",(1,"VERB","VERB")),("nominal",(2,"N","NOUN")))),
              (3,"END","PUNCT"))
        reference=make_reference(self.input,tree,provider=teacher)
        r=analyze(self.input,provider=teacher,syntax_object=reference)
        self.assertEqual(r["admission"]["status"],"ACCEPT")
        self.assertTrue(r["diagnostic"]["bypassed_search"])
        self.assertEqual(r["diagnostic"]["attempts"],0)
        corrupt=deepcopy(reference)
        corrupt["nodes"][0]["span"]=[5,6]
        self.assertEqual(analyze(self.input,provider=teacher,syntax_object=corrupt)["admission"]["status"],"REJECT")

    def test_absent_object_neither_accepted_nor_claimed_illegal_from_observation(self):
        missing=sample([("小王","PROPN"),("硝化","VERB"),("了","PART"),("。","PUNCT")])
        self.assertEqual(analyze(missing,provider=self.provider)["admission"]["status"],"UNRESOLVED")
        stronger=ValencyProvider().with_review({"硝化":"transitive"})
        self.assertEqual(analyze(missing,provider=stronger)["admission"]["status"],"REJECT")
        self.assertFalse(any(f.family=="transitive" for f in self.provider.lookup("在")))
        self.assertTrue(self.provider.explain("在")["closed_class_policy_block"])

    def test_fused_and_split_negation_and_lexicalized_noun(self):
        all_forms=(
            ([("控制器","NOUN"),("不稳定","ADJ"),("。","PUNCT")],"negated"),
            ([("控制器","NOUN"),("不","ADV"),("稳定","ADJ"),("。","PUNCT")],"negated"),
            ([("不锈钢","NOUN"),("很","ADV"),("坚硬","ADJ"),("。","PUNCT")],"asserted"),
        )
        for raw, scope in all_forms:
            tokens=sample(raw)
            r=analyze(tokens,provider=self.provider)
            self.assertEqual(r["admission"]["status"],"ACCEPT",raw)
            self.assertEqual(extract(tokens,r["syntax"])["cores"][0]["scope"],scope,raw)

    def test_resultative_is_opt_in_and_requires_grounded_verb(self):
        text=sample([("学生","NOUN"),("写完","VERB"),("报告","NOUN"),("。","PUNCT")])
        compose=ValencyProvider(self.sidecar,mode="compose")
        self.assertNotEqual(analyze(text,provider=compose)["admission"]["status"],"ACCEPT")
        text[1]["sense_candidates"][0] |= {"source":"test:grounded-lexicon","confidence":"source"}
        self.assertNotEqual(analyze(text,provider=self.provider)["admission"]["status"],"ACCEPT")
        result=analyze(text,provider=compose)
        self.assertEqual(result["admission"]["status"],"ACCEPT")
        composition=next(node["features"]["predicate_composition"] for node in result["syntax"]["nodes"]
                         if "predicate_composition" in node["features"])
        self.assertEqual(composition["stem"],"写")
        self.assertEqual(composition["result_morpheme"],"完")
        text[1]["sense_candidates"].append({"pos":"NOUN", "source":"test:nominal-lexicalization"})
        self.assertNotEqual(analyze(text,provider=compose)["admission"]["status"],"ACCEPT")


if __name__=="__main__":
    unittest.main()
