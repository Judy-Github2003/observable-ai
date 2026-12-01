"""SF01 development controls. Codex, 2026-12-01. Separate from the held-out set."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sfo.inject import InjectionRelease
from sfo.runtime import Session


HERE = Path(__file__).resolve().parents[1]
GE03 = "build/grammar-engine-03/worktree/experiments/grammar-engine-03/student"
EM01 = "build/executable-memory-01/worktree/experiments/executable-memory-01/prototype"


def native_path(variable, filename, build_rel, staged_rel):
    if variable in os.environ:
        return Path(os.environ[variable])
    for directory in (HERE / staged_rel, *(parent / build_rel for parent in HERE.parents)):
        if (directory / filename).is_file():
            return directory
    raise RuntimeError(f"Provide {variable}=directory containing frozen {filename}")


class ExplicitSemanticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ge03 = native_path("SF01_GE03_ROOT", "chart.py", GE03, "native/ge03")
        cls.em01 = native_path("SF01_EM01_ROOT", "memory.py", EM01, "native/em01")
        cls.release = InjectionRelease.compile(em01_root=cls.em01)

    def session(self, **kwargs):
        return Session(self.ge03, released=self.release, **kwargs)

    def parse(self, text, session=None):
        receipt = (session or self.session()).analyze(text)
        self.assertEqual("RESOLVED", receipt["status"], (text, receipt["trace"]["reason"]))
        self.assertEqual(0, receipt["model_calls"], text)
        self.assertTrue(receipt["trace"]["evidence_ids"])
        return receipt

    def test_voice_delinks_agent_from_surface_order(self):
        expected = {"recipient": "小陈", "giver": "小赵", "theme": "地图"}
        for surface in ("小赵交给小陈地图", "小赵把地图交给小陈", "地图被小赵交给小陈"):
            with self.subTest(surface=surface):
                result = self.parse(surface)
                self.assertEqual(expected, result["semantic_ir"]["roles"])
                for arc in result["trace"]["syntax"]["dependency_arcs"]:
                    start, end = arc["governor_span"]
                    self.assertEqual("交给", surface[start:end])

    def test_type_negative_is_derived_rejection(self):
        for surface in ("小陈把地图交给柜子", "地图被盒子拿走了", "三本钥匙", "小赵喝了教材"):
            result = self.session().analyze(surface)
            self.assertEqual("REJECTED", result["status"], surface)
            self.assertTrue(result["trace"]["chart"]["rejections"])
            self.assertEqual([], result["state"]["references"])

    def test_morphology_and_nested_relative_roles(self):
        morph = self.parse("读一读")["semantic_ir"]
        self.assertEqual(("MORPHOLOGY", "REDUPLICATION", "读"), (morph["kind"], morph["strategy"], morph["lemma"]))
        root = self.parse("两本大红教材")["semantic_ir"]
        self.assertEqual((2, "本", ["大", "红"]), (root["quantity"], root["classifier"],
                                                   [item["surface"] for item in root["modifiers"]]))
        relative = self.parse("小赵拿走小陈读过的教材")["semantic_ir"]["role_details"]["theme"]["relative"]
        self.assertEqual("小陈", relative["roles"]["reader"]["id"])
        self.assertEqual("EXPERIENTIAL", relative["aspect"])

    def test_ambiguity_preserved_and_context_selects_licensed_sense(self):
        session = self.session()
        result = session.analyze("苹果")
        self.assertEqual("AMBIGUOUS", result["status"])
        sense_types = {row["value"]["data"]["entity_type"] for row in result["trace"]["chart"]["candidates"]}
        self.assertEqual({"organization", "thing"}, sense_types)
        sense = self.parse("小陈吃苹果", session)["semantic_ir"]["role_details"]["theme"]
        self.assertEqual("fruit", sense["entity_class"])

    def test_conditional_and_ordered_scope_never_publish_referents(self):
        session = self.session()
        result = self.parse("如果小赵可能没有拿走地图，小陈就打开柜子", session)
        ir = result["semantic_ir"]
        self.assertEqual("CONDITION", ir["relation"])
        self.assertEqual("POSSIBILITY", ir["left"]["operator"])
        self.assertEqual("NEGATION", ir["left"]["body"]["operator"])
        self.assertEqual([], result["state"]["references"])
        other = self.parse("小陈不可能打开柜子", session)["semantic_ir"]
        self.assertEqual("NEGATION", other["operator"])
        self.assertEqual("POSSIBILITY", other["body"]["operator"])

    def test_factivity_and_quotes_never_publish_referents(self):
        session = self.session()
        for verb, factivity in (("知道", "PRESUPPOSED"), ("以为", "UNCOMMITTED")):
            result = self.parse(f"小赵{verb}小陈拿走地图", session)
            self.assertEqual(factivity, result["semantic_ir"]["factivity"])
            self.assertEqual([], result["state"]["references"])
        quoted = self.parse("小赵说：“小陈拿走地图。”", session)
        self.assertEqual("QUOTE", quoted["semantic_ir"]["content"]["kind"])
        self.assertEqual([], quoted["state"]["references"])

    def test_sequence_local_context_and_ellipsis(self):
        result = self.parse("小陈先拿起地图，然后把它放在柜子里")
        right = result["semantic_ir"]["right"]
        self.assertEqual({"mover": "小陈", "location": "柜子里", "theme": "地图"}, right["roles"])
        pronoun = right["role_details"]["theme"]
        start, end = pronoun["span"]
        self.assertEqual("它", result["trace"]["input"][start:end])
        self.assertEqual(1, pronoun["antecedent"]["turn"])

    def test_dialogue_clarification_and_correction_stay_in_dialogue(self):
        session = self.session()
        self.parse("小陈交给小赵地图", session)
        unresolved = session.analyze("他拿走地图")
        self.assertEqual("AMBIGUOUS", unresolved["status"])
        self.assertEqual({"小陈", "小赵"}, set(unresolved["state"]["pending_reference"]))
        clarified = self.parse("是小赵", session)
        self.assertEqual("小赵", clarified["semantic_ir"]["roles"]["actor"])
        revised = self.parse("不是地图，是教材", session)
        self.assertEqual("教材", revised["state"]["last_event"]["roles"]["theme"])
        self.assertEqual("dialogue_only", revised["trace"]["decisions"][-1]["scope"])
        self.assertEqual([], revised["trace"]["syntax"]["dependency_arcs"])
        self.assertEqual("REJECTED", session.analyze("不是地图，是书")["status"])

    def test_ellipsis_requires_context_and_retains_previous_turn_pointer(self):
        session = self.session()
        self.assertEqual("UNKNOWN", session.analyze("打开了")["status"])
        self.parse("小赵拿走盒子", session)
        recovered = self.parse("打开了", session)
        self.assertEqual({"actor": "小赵", "theme": "盒子"}, recovered["semantic_ir"]["roles"])
        self.assertEqual([], recovered["trace"]["syntax"]["dependency_arcs"])
        self.assertEqual(2, recovered["semantic_ir"]["role_details"]["theme"]["antecedent"]["turn"])

    def test_wh_and_polar_questions_do_not_commit(self):
        session = self.session()
        parsed = self.parse("小陈拿走什么", session)
        self.assertEqual("theme", parsed["semantic_ir"]["query_role"])
        self.assertEqual([], parsed["state"]["references"])
        polar = self.parse("小陈拿走地图了吗", session)
        self.assertEqual("POLAR", polar["trace"]["question_ir"]["operator"])
        self.assertEqual([], polar["state"]["references"])

    def test_goal_is_never_execution_authority(self):
        session = self.session()
        result = self.parse("请打开柜子", session)
        self.assertEqual("ADDRESSEE", result["goal_candidates"][0]["roles"]["actor"])
        self.assertFalse(result["goal_candidates"][0]["executable"])
        self.assertEqual("UNAUTHORIZED", result["goal_candidates"][0]["authority"])
        self.assertEqual([], result["state"]["references"])
        self.assertEqual([], self.parse("请打开柜子吗", session)["goal_candidates"])

    def test_lexical_source_filter_does_not_hide_default_ambiguity(self):
        rows = {"教材": [{"sense_id": "Source:001", "source_id": "COW-1.1", "version": "1.1",
                        "evidence_ids": ["source:evidence:fixture:001"], "label": "teaching-material"}]}
        combined = self.session(arm="COMBINED_EXPLICIT", source_lexicon=rows)
        self.assertEqual("AMBIGUOUS", combined.lookup("教材")["status"])
        scoped = combined.lookup("教材", source_id="COW-1.1")
        self.assertEqual("RESOLVED", scoped["status"])
        self.assertEqual("Source:001", scoped["semantic_ir"]["senses"][0]["sense_id"])
        self.assertFalse(scoped["semantic_ir"]["senses"][0]["runtime_role_license"])
        self.assertEqual("UNKNOWN", self.session(arm="SOURCE_IMPORTED", source_lexicon=rows)
                         .analyze("小赵读教材")["status"])

    def test_ili_does_not_commute_or_project_transitively(self):
        session = self.session(directed_ili=[("A", "B", "evidence:A"), ("B", "C", "evidence:B")])
        self.assertEqual("RESOLVED", session.align_ili("A", "B")["status"])
        self.assertEqual("QUARANTINED", session.align_ili("B", "A")["status"])
        self.assertEqual("UNKNOWN", session.align_ili("A", "C")["status"])

    def test_native_release_revocation_and_restoration_change_computation(self):
        key = "OA:SF01:G:ba-transfer"
        revoked = self.release.without(key)
        restored = revoked.restore(key)
        self.assertEqual(self.release.receipt["release_id"], restored.receipt["release_id"])
        self.assertEqual("EM01 Manifest/Release/Invocation", restored.receipt["governance"]["engine"])
        self.assertTrue(any(item.get("target") == key for item in restored.receipt["governance"]["trace"]))
        sentence = "小陈把教材递给小赵"
        self.assertNotEqual("RESOLVED", Session(self.ge03, released=revoked).analyze(sentence)["status"])
        self.assertEqual("RESOLVED", Session(self.ge03, released=restored).analyze(sentence)["status"])
        with self.assertRaisesRegex(ValueError, "Unreviewed"):
            InjectionRelease.compile(["UD:source-only"])

    def test_native_digest_and_budget_fail_closed(self):
        with TemporaryDirectory() as folder:
            Path(folder, "chart.py").write_text("raise RuntimeError('must never execute')", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unexpected digest"):
                Session(folder, released=self.release)
        limit = self.session().chart.Budget(max_chars=2)
        value = Session(self.ge03, released=self.release, budget=limit).analyze("小赵拿走教材")
        self.assertEqual(("UNKNOWN", "search_budget_exhausted"), (value["status"], value["trace"]["reason"]))
        self.assertEqual([], value["state"]["references"])

