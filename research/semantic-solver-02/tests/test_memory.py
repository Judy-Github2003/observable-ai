"""Codex, 2026-12-02. Integrity and live parser regressions for graded memory."""
import json
import unittest

from scvc02.engine import entity, operator
from scvc02.scope import proposals
from solver01.engine import SolverEngine
from solver02.engine import GradedEngine
from solver02.memory import GradedSession


def event(predicate, **roles):
    return {"kind": "event", "predicate": predicate, "roles": roles, "aspect": None}


def person(name, **identity):
    return {**entity(name, "person"), **identity}


def piece(name="苹果", typ="fruit", **identity):
    return {**entity(name, typ), **identity}


def placed(thing=None, box=None):
    return event("place", agent=person("小红"), theme=thing or piece(),
                 location=box or piece("盒子", "container"))


def located(thing="盒子", place="教室", *, typ="container", **identity):
    return event("located", theme=piece(thing, typ, **identity), location=piece(place, "room"))


def where(thing="苹果", typ="fruit", **identity):
    return operator("question", event("located", theme=piece(thing, typ, **identity),
                    location={"kind": "variable", "name": "哪里", "type": "location"}))


class ControlEngine:
    """Test isolated memory effects with explicit interpretation records."""
    host = SolverEngine()

    def __init__(self, records=None):
        self.records = records or {}
        self.requests = []

    def frame_contract(self, key):
        return self.host.frame_contract(key)

    def row(self, graph, *, score=2.0, issues=(), extra=(), hard_rejected=False):
        stack, refs = [graph], set()
        while stack:
            current = stack.pop()
            stack.extend(current.get("args", ()))
            frame = self.frame_contract(current.get("predicate"))
            if frame:
                refs.update(frame.evidence)
        refs.update(extra)
        return {"graph": graph, "score": score, "issues": issues, "evidence": tuple(sorted(refs)),
                "hard_rejected": hard_rejected, "complete": not bool(issues)}

    def parse(self, text, route, budget, context, trace):
        self.requests.append((text, context))
        return {"status": "PARTIAL", "graph": None, "trace": {},
                "interpretations": self.records.get(text, ()), "decision": {"search_limited": True}}


class FrozenRealInputAdapter(SolverEngine):
    """Reuses actual frozen parser candidates to isolate memory from reranking."""
    def parse(self, text, route, budget, context, trace):
        result = super().parse(text, route, budget, context, trace, diagnostic=True)
        detail = result.get("trace", {})
        result["interpretations"] = [
            {**row, "issues": view["issues"]}
            for row, view in zip(detail.get("pre_display", ()), detail.get("validations", ()))
        ]
        result["decision"] = {"search_limited": not detail.get("coverage", {}).get("search_exhaustive", True)}
        return result


class ClaimIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.engine = ControlEngine()
        self.record = self.engine.records
        self.row = self.engine.row
        self.session = GradedSession(self.engine, route="b")
        self.record.update({
            "小红把苹果放进盒子。": (self.row(placed()),),
            "盒子在教室。": (self.row(located()),),
            "盒子在办公室。": (self.row(located(place="办公室")),),
            "苹果在哪里？": (self.row(where()),),
            "盒子在哪里？": (self.row(where("盒子", "container")),),
            "不对，盒子在办公室。": (self.row(operator("correction", located(place="办公室")),
                                               extra=("T:explicit-correction",)),),
        })

    def turn(self, text):
        result = self.session.turn(text)
        self.assertFalse(result["state"]["verified_world_write"])
        self.assertFalse(result["state"]["external_action"])
        return result

    def test_raw_utterance_and_local_claims_are_separate(self):
        text = "小红把苹果放进盒子。"
        self.turn(text)
        claim, = self.session.worlds[0].claims
        self.assertEqual(self.session.history[0].text, text)
        self.assertEqual(claim.authority, "user_asserted_hypothesis")
        self.assertEqual(claim.relation, "location")
        self.assertNotEqual(claim.subject, "苹果")

    def test_unsupported_lexical_role_is_soft_only_for_parse(self):
        self.record["小红把苹果放进盒子。"] = (
            self.row(placed(box=piece("盒子", "tool"))),
        )
        self.turn("小红把苹果放进盒子。")
        self.assertEqual(self.session.worlds[0].claims, ())

    def test_frame_witness_cannot_be_replaced_by_rank(self):
        self.record["小红把苹果放进盒子。"] = (
            {**self.row(placed(), score=130), "evidence": ("T:irrelevant",)},
        )
        self.turn("小红把苹果放进盒子。")
        self.assertEqual(self.session.worlds[0].claims, ())

    def test_hard_rejected_graph_never_enters_memory(self):
        self.record["小红把苹果放进盒子。"] = (self.row(placed(), score=100, hard_rejected=True),)
        self.turn("小红把苹果放进盒子。")
        self.assertEqual(self.session.worlds[0].claims, ())

    def test_open_non_effect_role_can_support_a_local_projection(self):
        graph = placed()
        graph["roles"].pop("agent")
        graph.update(aspect="了", missing_roles=["agent"])
        text = "已经把苹果放进盒子了。"
        self.record[text] = (self.row(graph, issues=[{"code": "MISSING_REQUIRED_ROLE",
                                                   "path": ("roles", "agent")}]),)
        self.turn(text)
        self.assertTrue(self.session.worlds[0].claims)

    def test_unmarked_subjectless_instruction_is_not_a_fact(self):
        graph = placed()
        graph["roles"].pop("agent")
        text = "把苹果放进盒子。"
        self.record[text] = (self.row(graph),)
        self.turn(text)
        self.assertEqual(self.session.worlds[0].claims, ())

    def test_unknown_evidence_only_blocks_relevant_path(self):
        self.record["小红把苹果放进盒子。"] = (
            self.row(placed(), issues=[{"code": "UNREVIEWED_FUTURE_ISSUE",
                                       "path": ("roles", "location")}]),
        )
        self.turn("小红把苹果放进盒子。")
        self.assertEqual(self.session.worlds[0].claims, ())

    def test_location_chain_uses_two_branch_local_assumptions(self):
        self.turn("小红把苹果放进盒子。")
        self.turn("盒子在教室。")
        answer = self.turn("苹果在哪里？")
        self.assertEqual(answer["answer"], "盒子，进而在教室")
        observation, = answer["trace"]["memory"]["question"]["hypotheses"]
        self.assertEqual([claim["turn"] for claim in observation["support"]],
                         ["turn-000001", "turn-000002"])
        self.assertEqual(observation["support"][1]["dependencies"], ("turn-000001",))

    def test_question_does_not_update_the_assumption_ledger(self):
        self.turn("盒子在教室。")
        result = self.turn("盒子在哪里？")
        self.assertEqual(result["state"]["revision_before"], result["state"]["revision_after"])
        self.assertEqual(self.session.history[-1].text, "盒子在哪里？")

    def test_conflicts_keep_alternatives_and_forbid_answer(self):
        self.turn("盒子在教室。")
        self.turn("盒子在办公室。")
        result = self.turn("盒子在哪里？")
        self.assertEqual(result["state"]["answer_status"], "AMBIGUOUS")
        self.assertEqual(result["trace"]["memory"]["question"]["alternatives"], ["办公室", "教室"])
        self.assertIsNone(result["answer"])

    def test_targeted_correction_invalidates_old_chain_and_replays(self):
        self.turn("小红把苹果放进盒子。")
        self.turn("盒子在教室。")
        repaired = self.turn("不对，盒子在办公室。")
        self.assertEqual(self.turn("苹果在哪里？")["answer"], "盒子，进而在办公室")
        change, = repaired["trace"]["memory"]["assertion_attempts"][0]["asserted_paths"]
        self.assertEqual(change["retracted_claims"][0]["turn"], "turn-000002")
        self.session.retract("turn-000003")
        self.assertEqual(self.turn("苹果在哪里？")["answer"], "盒子，进而在教室")
        self.session.restore("turn-000003")
        self.assertEqual(self.turn("苹果在哪里？")["answer"], "盒子，进而在办公室")

    def test_correction_does_not_promote_unanchored_new_slot(self):
        self.turn("不对，盒子在办公室。")
        self.assertIsNone(self.turn("盒子在哪里？")["answer"])

    def test_observed_consensus_ignores_source_but_keeps_support(self):
        self.turn("盒子在教室。")
        result = self.turn("盒子在哪里？")
        self.assertEqual(result["state"]["answer_status"], "OBSERVED_CONSENSUS")
        self.assertTrue(result["trace"]["memory"]["question"]["search_limited"])

    def test_no_cross_hypothesis_edge_join(self):
        text = "苹果放进盒子，盒子在教室。"
        self.record[text] = (self.row(placed()), self.row(located()))
        self.turn(text)
        result = self.turn("苹果在哪里？")
        self.assertEqual(result["answer"], "盒子")
        self.assertEqual(result["state"]["answer_status"], "PREFERRED_CONDITIONAL")

    def test_explicit_same_spelling_entities_do_not_collapse(self):
        self.record["小红把苹果放进盒子。"] = (self.row(placed(box=piece("盒子", "container", entity_id="box-a"))),)
        self.record["盒子在教室。"] = (self.row(located(entity_id="box-b")),)
        self.turn("小红把苹果放进盒子。")
        self.turn("盒子在教室。")
        self.assertEqual(self.turn("苹果在哪里？")["answer"], "盒子")
        self.assertIsNone(self.turn("盒子在哪里？")["answer"])

    def test_time_qualified_observation_is_not_current_state(self):
        self.record["昨天盒子在教室。"] = (self.row(located()),)
        self.turn("昨天盒子在教室。")
        answer = self.turn("盒子在哪里？")
        self.assertIsNone(answer["answer"])
        self.assertNotEqual(self.session.worlds[0].claims[0].time, "")

    def test_block_scope_even_if_an_alternative_is_flattened(self):
        for utterance in ("小红没有把苹果放进盒子。", "小红不把苹果放进盒子。", "如果苹果在盒子里。",
                          "小红说苹果在盒子。", "“盒子在教室。”", "明天盒子在教室。", "把苹果放进盒子好吗？",
                          "据说盒子在教室。", "盒子可能在教室。", "要么盒子在教室。", "请把苹果放进盒子。"):
            with self.subTest(utterance=utterance):
                self.session = GradedSession(self.engine, "b")
                flat = placed() if "放进" in utterance else located()
                self.record[utterance] = (self.row(flat, score=20),)
                self.turn(utterance)
                self.assertEqual(self.session.worlds[0].claims, ())

    def test_one_local_assertion_survives_an_independent_negative_clause(self):
        text = "盒子在教室，而且苹果没有在办公室。"
        pair = next(item for item in proposals(text, 0, len(text)) if item.operator == "and")
        blocked = operator("not_actual", located("苹果", "办公室", typ="fruit"))
        self.record[text] = (self.row(operator("and", located(), blocked), extra=(pair.contract_id,)),)
        self.turn(text)
        self.assertEqual(self.turn("盒子在哪里？")["answer"], "教室")
        self.assertIsNone(self.turn("苹果在哪里？")["answer"])

    def test_unopened_projection_sets_no_holding_ownership(self):
        text = "小王把书送给小李。"
        self.record[text] = (self.row(event("give", agent=person("小王"), recipient=person("小李"),
                                           theme=piece("书", "book"))),)
        self.turn(text)
        relations = {c.relation for c in self.session.worlds[0].claims}
        self.assertEqual(relations, {"holding"})

    def test_world_cap_is_visible(self):
        session = GradedSession(self.engine, "b", cap=1)
        self.record["盒子在教室。"] = (self.row(located()), self.row(located(place="办公室")))
        result = session.turn("盒子在教室。")
        self.assertEqual(result["trace"]["memory"]["world_omissions"], 1)
        self.assertTrue(result["trace"]["memory"]["question"]["search_limited"])

    def test_repeated_request_with_trace_is_json_serializable(self):
        self.turn("小红把苹果放进盒子。")
        result = self.turn("苹果在哪里？")
        json.dumps(result, ensure_ascii=False)


class RealParserProjectionTests(unittest.TestCase):
    def test_actual_parse_paths_support_the_same_location_chain(self):
        session = GradedSession(FrozenRealInputAdapter(), route="b")
        first = session.turn("小红把苹果放进盒子。")
        second = session.turn("盒子在教室。")
        self.assertTrue(first["interpretations"])
        self.assertTrue(second["interpretations"])
        answer = session.turn("苹果在哪里？")
        self.assertEqual(answer["answer"], "盒子，进而在教室")
        self.assertFalse(answer["state"]["verified_world_write"])

    def test_actual_correction_restores_previous_location_on_retraction(self):
        session = GradedSession(FrozenRealInputAdapter(), route="b")
        for text in ("小红把苹果放进盒子。", "盒子在教室。", "不对，盒子在办公室。"):
            session.turn(text)
        self.assertEqual(session.turn("苹果在哪里？")["answer"], "盒子，进而在办公室")
        session.retract("turn-000003")
        self.assertEqual(session.turn("苹果在哪里？")["answer"], "盒子，进而在教室")

    def test_actual_negative_event_forbids_the_location_chain(self):
        session = GradedSession(FrozenRealInputAdapter(), route="b")
        session.turn("小红没有把苹果放进盒子。")
        session.turn("盒子在教室。")
        self.assertIsNone(session.turn("苹果在哪里？")["answer"])

    def test_anchored_denial_blocks_only_the_contradicted_chain(self):
        session = GradedSession(GradedEngine(mode="hybrid"), route="b")
        for text in ("小红把苹果放进盒子。", "盒子在教室。", "盒子没有在教室。"):
            session.turn(text)
        answer = session.turn("苹果在哪里？")
        self.assertIsNone(answer["answer"])
        self.assertEqual(answer["state"]["answer_status"], "AMBIGUOUS")
        world, = session.worlds
        self.assertEqual([claim.polarity for claim in world.claims], ["positive", "positive", "negative"])
        session.retract("turn-000003")
        self.assertEqual(session.turn("苹果在哪里？")["answer"], "盒子，进而在教室")
        session.restore("turn-000003")
        self.assertIsNone(session.turn("苹果在哪里？")["answer"])

    def test_unrelated_denial_preserves_supported_location(self):
        session = GradedSession(GradedEngine(mode="hybrid"), route="b")
        for text in ("盒子在教室。", "盒子没有在办公室。"):
            session.turn(text)
        self.assertEqual(session.turn("盒子在哪里？")["answer"], "教室")

    def test_first_location_denial_has_no_positive_effect(self):
        session = GradedSession(GradedEngine(mode="hybrid"), route="b")
        session.turn("盒子没有在教室。")
        self.assertEqual(session.worlds[0].claims, ())

    def test_new_graded_runtime_consumes_supported_partial_interpretations(self):
        session = GradedSession(GradedEngine(mode="hybrid"), route="b")
        for text in ("小红把苹果放进盒子。", "盒子在教室。"):
            result = session.turn(text)
            self.assertNotEqual(result["decision"]["proof"], "RESOLVED")
        result = session.turn("苹果在哪里？")
        self.assertEqual(result["answer"], "盒子，进而在教室")
        self.assertFalse(result["state"]["verified_world_write"])

    def test_graded_projection_reports_actual_assertion_actor(self):
        session = GradedSession(GradedEngine(mode="hybrid"), route="b")
        session.turn("小王拿着书。")
        self.assertEqual(session.turn("谁拿着书？")["answer"], "小王")


if __name__ == "__main__":
    unittest.main()
