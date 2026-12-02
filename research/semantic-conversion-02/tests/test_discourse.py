"""Codex, 2026-12-02: R03 role sharing and targeted location correction checks."""
from dataclasses import dataclass
import unittest

from scvc02.discourse import correction_prefix, document_spans, plan_location_correction, share_sequence
from scvc02.inference import Presentation


def noun(name, kind, entity_id=None):
    node = {"kind": "entity", "name": name, "type": kind}
    if entity_id is not None:
        node["entity_id"] = entity_id
    return node


def event(predicate, roles, missing=(), **other):
    node = {"kind": "event", "predicate": predicate, "roles": roles, **other}
    if missing:
        node["missing_roles"] = list(missing)
    return node


def scope(operator, *args):
    return {"kind": "operator", "operator": operator, "args": list(args)}


ACTOR = noun("小王", "person")
RECEIVER = noun("小李", "person")
BOOK = noun("书", "book")
BOX = noun("盒子", "container", "box:a")
ROOM = noun("教室", "room")
OFFICE = noun("办公室", "room")


def accepts(frame, role, actor):
    return frame["predicate"] == "give" and (
        role == "agent" and actor["type"] == "person"
        or role == "theme" and actor["type"] in {"book", "container"}
    )


@dataclass(frozen=True)
class Effect:
    relation: str
    subject: str
    value: str


def derive(graph):
    roles = graph.get("roles", {})
    if graph.get("predicate") not in {"place", "located"} or "location" not in roles:
        return ()
    return (Effect("location", roles["theme"]["name"], roles["location"]["name"]),)


def place(theme, location, *, time=None):
    roles = {"agent": ACTOR, "theme": theme, "location": location}
    if time:
        roles["time"] = time
    return event("place", roles)


class DiscourseTests(unittest.TestCase):
    def test_typed_two_role_sharing_avoids_recipients(self):
        buy = event("buy", {"agent": ACTOR, "theme": BOOK, "seller": RECEIVER})
        donate = event("give", {"recipient": RECEIVER}, ("agent", "theme"))
        result = share_sequence(buy, donate, accepts)
        self.assertEqual(result.graph["roles"], {"agent": ACTOR, "theme": BOOK, "recipient": RECEIVER})
        self.assertEqual([item.antecedent_role for item in result.bindings], ["agent", "theme"])
        self.assertNotIn("missing_roles", result.graph)
        self.assertIn("missing_roles", donate)
        self.assertEqual(len(result.evidence), 2)

    def test_does_not_fill_by_type_from_unrelated_slot(self):
        buy = event("buy", {"agent": ACTOR, "seller": RECEIVER})
        attend = event("give", {"recipient": RECEIVER}, ("theme",))
        self.assertIsNone(share_sequence(buy, attend, lambda *_: True))
        second = event("give", {"theme": BOOK}, ("recipient",))
        self.assertIsNone(share_sequence(buy, second, lambda *_: True))

    def test_ambiguous_agents_and_rejected_types_do_not_propagate(self):
        give = event("give", {"recipient": RECEIVER, "theme": BOOK}, ("agent",))
        ambiguous = event("confer", {"agent": ACTOR, "speaker": RECEIVER})
        self.assertIsNone(share_sequence(ambiguous, give, accepts))
        unsuitable = event("drop", {"agent": BOX})
        self.assertIsNone(share_sequence(unsuitable, give, accepts))
        vague = event("move", {"agent": noun("它", "unknown")})
        self.assertIsNone(share_sequence(vague, give, accepts))

    def test_does_not_pull_antecedents_out_of_scopes(self):
        given = event("give", {"recipient": RECEIVER, "theme": BOOK}, ("agent",))
        buy = event("buy", {"agent": ACTOR, "theme": BOOK})
        other = event("read", {"agent": RECEIVER, "theme": BOOK})
        for wrapper in ("negation", "not_actual", "possible", "quote", "reported", "question", "implied"):
            with self.subTest(wrapper=wrapper):
                self.assertIsNone(share_sequence(scope(wrapper, buy), given, accepts))
                self.assertIsNone(share_sequence(scope("sequence", other, scope(wrapper, buy)), given, accepts))
        self.assertIsNone(share_sequence(scope("and", other, buy), given, accepts))
        self.assertIsNone(share_sequence(buy, scope("quote", given), accepts))
        result = share_sequence(scope("sequence", other, buy), scope("not_actual", given), accepts)
        self.assertEqual(result.graph["operator"], "not_actual")
        self.assertEqual(result.graph["args"][0]["roles"]["agent"], ACTOR)
        asserted = Presentation.asserted_events(scope("sequence", buy, result.graph))
        self.assertEqual(asserted, (buy,))

    def test_overt_correction_needs_surface_boundary(self):
        for start in ("不对，", "更正一下：", "我刚才说错了。"):
            text = start + "盒子在办公室"
            self.assertEqual(correction_prefix(text, 0, len(text)), len(start))
        for text in ("不对劲的盒子仍在办公室", "其实盒子在办公室", "“不对，盒子在办公室”", "更正文件内容"):
            self.assertIsNone(correction_prefix(text, 0, len(text)))
        with self.assertRaises(ValueError):
            correction_prefix("x", 1, 2)

    def test_only_matching_location_slot_is_superseded(self):
        draft = event("located", {"theme": BOX, "location": OFFICE})
        same_descriptive_form = noun("盒子", "container", "box:b")
        original = {
            "box": place(BOX, ROOM),
            "book": place(BOOK, ROOM),
            "different-box": place(same_descriptive_form, ROOM),
            "last-week": place(BOX, ROOM, time=noun("上周", "time")),
        }
        result = plan_location_correction(original, draft, derive)
        self.assertEqual(result.superseded, ("box",))
        self.assertEqual(result.target, BOX["name"])
        self.assertEqual(result.previous_locations, (ROOM["name"],))
        self.assertEqual(result.replacement_location, OFFICE["name"])
        self.assertEqual(len(original), 4)

    def test_repeat_and_unlicensed_repair(self):
        draft = event("located", {"theme": BOX, "location": OFFICE})
        repeat = plan_location_correction({"box": draft}, draft, derive)
        self.assertEqual(repeat.superseded, ())
        self.assertIsNone(plan_location_correction({}, draft, derive))
        self.assertIsNone(plan_location_correction({"box": draft}, scope("negation", draft), derive))
        self.assertIsNone(plan_location_correction({"box": draft}, scope("quote", draft), derive))
        self.assertIsNone(plan_location_correction({"book": place(BOOK, ROOM)}, draft, derive))

    def test_document_spans_preserve_internal_quotes_and_trailing_text(self):
        fragments = ("老师说：“报告内有逗号，还有句号。这个问句吗？”随后她离开。",
                     "学生读书！？", "末段没有句号")
        text = "".join(fragments)
        spans = document_spans(text)
        self.assertEqual(tuple(text[slice(*span)] for span in spans), fragments)
        self.assertEqual(spans[0][0], 0)
        self.assertEqual(spans[-1][1], len(text))
        self.assertTrue(all(before[1] == after[0] for before, after in zip(spans, spans[1:])))
        self.assertEqual(document_spans(""), ())
        with self.assertRaises(ValueError):
            document_spans(text, limit=0)

    def test_bounds_use_only_non_numeric_top_level_commas(self):
        fragments = ("公司收到1,200元，", "银行存放报告，", "经理离开。")
        text = "".join(fragments)
        spans = document_spans(text, limit=len(fragments[0]))
        self.assertEqual(tuple(text[slice(*span)] for span in spans), fragments)
        fiction = "老师说《甲乙丙，丁戊己。庚辛壬》之后，离开。"
        exact = tuple(fiction[slice(*span)] for span in document_spans(fiction, limit=8))
        self.assertEqual(exact, ("老师说《甲乙丙，丁戊己。庚辛壬》之后，", "离开。"))
        self.assertGreater(len(exact[0]), 8)


if __name__ == "__main__":
    unittest.main()
