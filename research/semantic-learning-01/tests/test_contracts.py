"""Codex, 2026-12-02. End-to-end tests over the real SS02 chart and memory."""

import unittest

from solver02.engine import GradedEngine

from sl01.contracts import LEXICAL_PREFIX, PREFIX, configure_contracts


def contract_engine(disabled=(), knowledge=True):
    engine = GradedEngine(disabled=disabled)
    if knowledge:
        configure_contracts(engine)
    return engine


def contract_rows(row, family):
    return [candidate for candidate in row["interpretations"] if PREFIX + family in candidate["evidence"]]


def state_queries(engine, *utterances, route="b"):
    session = engine.session(route)
    for text in utterances:
        row = session.turn(text)
        assert not row["state"]["verified_world_write"]
        assert not row["state"]["external_action"]
    return row, session


class GenerationTests(unittest.TestCase):
    def test_focus_particle_uses_real_location_slot_in_a_and_b(self):
        engine = contract_engine()
        for route in ("a", "b"):
            with self.subTest(route=route):
                row = engine.parse("梨目前到底在哪儿呢？", route, trace=True)
                candidate = contract_rows(row, "location-question")[0]
                self.assertEqual(candidate["graph"]["operator"], "question")
                graph, = candidate["graph"]["args"]
                self.assertEqual(graph["roles"]["theme"]["name"], "梨")
                self.assertEqual(graph["roles"]["location"]["kind"], "variable")

    def test_optional_focus_order_and_site_verb(self):
        row = contract_engine().parse("木箱现在具体位于哪里呀？", "b")
        candidate = contract_rows(row, "location-question")[0]
        self.assertEqual(candidate["graph"]["args"][0]["roles"]["theme"]["name"], "木箱")

    def test_no_contract_without_opt_in(self):
        engine = contract_engine(knowledge=False)
        hot = contract_engine()
        cold_keys = {item.key for group in engine.lexicon.values() for item in group}
        hot_keys = {item.key for group in hot.lexicon.values() for item in group}
        self.assertFalse(any(key.startswith(LEXICAL_PREFIX) for key in cold_keys))
        self.assertTrue(set(hot_keys - cold_keys))
        row = engine.parse("梨目前到底在哪儿呢？", "b")
        self.assertFalse(contract_rows(row, "location-question"))

    def test_role_subquery_disables_independently(self):
        engine = contract_engine(disabled=("sl01-wh",))
        self.assertFalse(contract_rows(engine.parse("梨目前到底在哪儿呢？", "b"), "location-question"))
        self.assertTrue(contract_rows(engine.parse("刚核实过，盒子位于厨房。", "b"), "first-person-confirmation"))

    def test_plain_query_remains_available_without_family(self):
        for engine in (contract_engine(), contract_engine(disabled=("sl01-wh",))):
            row = engine.parse("苹果在哪里？", "b")
            self.assertEqual(row["best"]["graph"]["operator"], "question")

    def test_stative_placement_requires_overt_current_state_marker(self):
        engine = contract_engine()
        now = engine.parse("梨一直放在木箱内。", "b")
        bare = engine.parse("梨放在木箱内。", "b")
        self.assertTrue(contract_rows(now, "position-state"))
        self.assertFalse(contract_rows(bare, "position-state"))

    def test_inside_role_is_anchored_container_not_extra_location_entity(self):
        engine = contract_engine()
        row = engine.parse("盒子在厨房里。", "b")
        recorded = contract_rows(row, "place-interior")
        self.assertTrue(recorded)
        self.assertEqual(recorded[0]["graph"]["spatial_relation"], "inside")
        self.assertEqual(recorded[0]["graph"]["roles"]["location"]["name"], "厨房")
        self.assertFalse(any(c["graph"].get("predicate") == "located"
                             and c["graph"].get("roles", {}).get("location", {}).get("name") == "厨房里"
                             for c in row["interpretations"]))

    def test_prevention_keeps_order_and_embedded_negation(self):
        sentence = "小王买书，以防小李在办公室。"
        engine = contract_engine()
        for arm in ("a", "b"):
            with self.subTest(arm=arm):
                row = engine.parse(sentence, arm)
                graph = contract_rows(row, "preventive-purpose")[0]["graph"]
                self.assertEqual(graph["operator"], "purpose")
                left, right = graph["args"]
                self.assertEqual(left["predicate"], "buy")
                self.assertEqual(right["operator"], "negation")
                self.assertEqual(right["args"][0]["predicate"], "located")

    def test_missing_purpose_family_is_a_generation_control(self):
        text = "小王买书，以防小李在办公室。"
        active = contract_engine().parse(text, "b")
        inactive = contract_engine(disabled=("sl01-purpose",)).parse(text, "b")
        self.assertTrue(contract_rows(active, "preventive-purpose"))
        self.assertFalse(contract_rows(inactive, "preventive-purpose"))
        self.assertFalse(any(c["graph"].get("operator") == "purpose" for c in inactive["interpretations"]))

    def test_quoted_confirmation_does_not_turn_into_asserted_location(self):
        row, _ = state_queries(contract_engine(), "小王说“刚确认过，盒子位于厨房”。", "盒子目前到底在哪儿呢？")
        self.assertIsNone(row["answer"])


class ConversationTests(unittest.TestCase):
    def test_confirmed_chain_and_adorned_query(self):
        row, session = state_queries(contract_engine(), "梨一直放在木箱内。", "刚确认过，木箱位于厨房。",
                                     "梨目前到底在哪儿呢？")
        self.assertEqual(row["answer"], "木箱，进而在厨房")
        self.assertTrue(all(c.authority == "user_asserted_hypothesis" for w in session.worlds for c in w.claims))

    def test_correction_selects_new_location_and_is_reversible(self):
        row, session = state_queries(contract_engine(), "小红把苹果放进盒子。", "盒子在厨房里。",
                                     "更正：盒子在办公室，前面的地点记错了。", "苹果现在究竟在哪儿呢？")
        self.assertEqual(row["answer"], "盒子，进而在办公室")
        turn = session.history[2].identity
        session.retract(turn)
        query = "苹果此刻到底在哪里呢？"
        self.assertEqual(session.turn(query)["answer"], "盒子，进而在厨房")
        session.restore(turn)
        self.assertEqual(session.turn(query)["answer"], "盒子，进而在办公室")

    def test_repair_does_not_consume_unrelated_assertion(self):
        row = contract_engine().parse("更正：盒子在办公室，钥匙在厨房。", "b")
        self.assertFalse(contract_rows(row, "locative-repair-comment"))

    def test_stative_denial_does_not_create_positive_location(self):
        row, _ = state_queries(contract_engine(), "梨没放在木箱里。", "梨目前到底在哪儿呢？")
        self.assertIsNone(row["answer"])

    def test_positive_location_does_not_project_out_of_preventive_purpose(self):
        row, session = state_queries(contract_engine(), "小王买书，以防小李在办公室。", "小李现在究竟在哪儿呢？")
        self.assertIsNone(row["answer"])
        self.assertFalse(any(w.claims for w in session.worlds))

    def test_independent_conflict_blocks_one_location_answer(self):
        row, _ = state_queries(contract_engine(),"梨一直放在木箱内。","木箱在厨房。","木箱在办公室。",
                               "梨目前到底在哪儿呢？")
        self.assertIsNone(row["answer"])
        self.assertEqual(row["state"]["answer_status"], "AMBIGUOUS")

    def test_asserted_disjunction_has_shared_role_without_asserting_arms(self):
        row, session = state_queries(contract_engine(), "梨一直放在木箱内。",
                                     "木箱要么在厨房，要么位于办公室。", "梨目前到底在哪儿呢？")
        self.assertIsNone(row["answer"])
        self.assertEqual(row["state"]["answer_status"], "UNKNOWN")
        choices = row["trace"]["memory"]["question"]["unresolved_location_choices"]
        self.assertEqual({place["name"] for place in choices[0]["places"]}, {"厨房", "办公室"})
        self.assertTrue(all(len(world.claims) <= 1 for world in session.worlds))
        turn = session.history[1].identity
        session.retract(turn)
        self.assertEqual(session.turn("梨目前到底在哪儿呢？")["answer"], "木箱")
        session.restore(turn)
        self.assertIsNone(session.turn("梨目前到底在哪儿呢？")["answer"])

    def test_unrelated_disjunction_does_not_block_queries(self):
        row, _ = state_queries(contract_engine(), "梨一直放在木箱内。",
                               "书包或者在厨房，或者位于办公室。", "梨目前到底在哪儿呢？")
        self.assertEqual(row["answer"], "木箱")

    def test_new_disjunction_invalidates_old_chain_until_positive_repair(self):
        query = "梨目前到底在哪儿呢？"
        row, session = state_queries(contract_engine(), "梨一直放在木箱内。", "木箱位于厨房。",
                                     "木箱要么在厨房，要么位于办公室。", query)
        self.assertIsNone(row["answer"])
        session.turn("更正：木箱在办公室，前面的地点记错了。")
        self.assertEqual(session.turn(query)["answer"], "木箱，进而在办公室")

    def test_quoted_disjunction_does_not_mask_a_confirmed_chain(self):
        row, _ = state_queries(contract_engine(), "梨一直放在木箱内。", "木箱位于厨房。",
                               "小王说“木箱要么在厨房，要么位于办公室”。", "梨目前到底在哪儿呢？")
        self.assertEqual(row["answer"], "木箱，进而在厨房")
