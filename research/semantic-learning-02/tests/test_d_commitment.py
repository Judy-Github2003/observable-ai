"""Codex, 2026-12-02. Regression probes for the actual frozen SL02 dialogue seam."""
import os
from pathlib import Path
import sys
import unittest

from sl02.commitment import Authority, affected, scope_authority

ROOT=os.getenv("SL02_FDA_EXTRACT")


@unittest.skipUnless(ROOT,"extracted FDA frozen run required")
class DialogueCommitment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0,str(Path(ROOT)/"fda-task"))
        from adapters.live import load_engine, observe
        from fda.core import RunContext,digest
        from sl02.dialogue_live import install_commitment
        cls.load=staticmethod(load_engine)
        cls.install=staticmethod(install_commitment)
        cls.observe=staticmethod(observe)
        cls.context=RunContext
        cls.digest=staticmethod(digest)

    def engine(self,commitment=True):
        base=Path(ROOT)/"frozen"
        engine=self.load(base/"research",checkpoint=base/"checkpoint.json",knowledge=True)
        return self.install(engine) if commitment else engine

    def test_forced_epistemic_semantic_graph_cannot_commit(self):
        engine=self.engine()
        from solver02.memory import RawTurn
        session=engine.session("b",2048)
        rows,_=session._candidates(engine.parse("地图在教室。","b",2048))
        self.assertTrue(rows)
        blocked="研究人员没能证实地图仍在教室"
        attempts,_,changed=session._update(rows,RawTurn("turn-000001",blocked),blocked)
        self.assertFalse(changed)
        self.assertFalse(any(w.claims for w in session.worlds))
        self.assertIn("EPISTEMIC_NONASSERTION",
                      [p["outcome"] for a in attempts for p in a["asserted_paths"]])
        self.assertTrue(session._update(rows,RawTurn("turn-000002","地图在教室"),"地图在教室")[2])

    def test_second_safe_clause_independent_from_epistemic_scope(self):
        session=self.engine().session("b",2048)
        session.turn("管理员尚未证实盒子在教室；地图在机房。")
        self.assertIsNone(session.turn("盒子在哪里？")["answer"])
        self.assertIn("机房",session.turn("地图在哪里？")["answer"])

    def test_scoped_pending_and_confirming_replacement(self):
        s=self.engine().session("b",2048)
        for text in ("小红把苹果放进盒子。","盒子在教室。","地图在机房。","刚才说错了，盒子在某处。"):
            s.turn(text)
        self.assertTrue(s.sl02_pending)
        unrelated=s.turn("地图在哪里？")
        stale=s.turn("苹果在哪里？")
        self.assertIn("机房",unrelated["answer"])
        self.assertIsNone(stale["answer"])
        self.assertNotIn("教室",str(stale["trace"]["memory"]["question"]))
        s.turn("盒子在办公室。")
        self.assertFalse(s.sl02_pending)
        self.assertIn("办公室",s.turn("苹果在哪里？")["answer"])

    def test_reversible_exact_revision(self):
        s=self.engine().session("b",2048)
        for text in ("地图在教室。","更正，地图其实在机房。"):
            s.turn(text)
        self.assertIn("机房",s.turn("地图在哪里？")["answer"])
        s.retract("turn-000002")
        self.assertIn("教室",s.turn("地图在哪里？")["answer"])
        s.restore("turn-000002")
        self.assertIn("机房",s.turn("地图在哪里？")["answer"])

    def test_signed_denial_remains_local(self):
        s=self.engine().session("b",2048)
        s.turn("地图在教室。")
        denied=s.turn("地图不在教室。")
        self.assertFalse(denied["state"]["verified_world_write"])
        self.assertTrue(any(c.polarity=="negative" for w in s.worlds for c in w.claims))
        self.assertIsNone(s.turn("地图在哪？")["answer"])

    def test_positive_double_negation_uses_two_cues(self):
        s=self.engine().session("b",2048)
        s.turn("地图并非不在器材室。")
        self.assertIn("器材室",s.turn("地图在哪？")["answer"])

    def test_time_specific_repairs_preserve_unrelated_time(self):
        s=self.engine().session("b",2048)
        s.turn("地图在教室。")
        s.turn("地图昨天在机房。")
        s.turn("更正，地图昨天在办公室。")
        self.assertIn("教室",s.turn("地图在哪？")["answer"])
        self.assertIn("办公室",s.turn("地图昨天在哪里？")["answer"])

    def test_requests_for_terminal_room_need_terminal_support(self):
        s=self.engine().session("b",2048)
        s.turn("指南针存放在档案袋里。")
        missing=s.turn("若要取指南针，应往哪里去？")
        self.assertIsNone(missing["answer"])
        s.turn("档案袋所在的房间是器材室。")
        answer=s.turn("若要取指南针，应往哪里去？")
        self.assertIn("器材室",answer["answer"])

    def test_source_locative_forms_and_spatial_question(self):
        s=self.engine().session("b",2048)
        s.turn("指南针放在档案袋里了。")
        s.turn("档案袋存于机房。")
        answer=s.turn("指南针究竟位于何处？")
        self.assertIn("机房",answer["answer"])
        self.assertTrue(answer["trace"]["memory"]["question"]["hypotheses"][0]["support"])

    def test_requested_action_never_a_positive_premise(self):
        s=self.engine().session("b",2048)
        s.turn("请把地图放在机房里。")
        self.assertIsNone(s.turn("地图在哪？")["answer"])
        self.assertFalse(any(w.claims for w in s.worlds))

    def test_modes_and_raw_span_witness(self):
        e=self.engine()
        episodes=("  地图 放在 器材室 里了。","地图的位置？")
        checks=[]
        span=None
        for mode in ("off","counters","full"):
            with self.observe(e,self.context(self.digest("d-runs"),"d-test",{},{"budget":2048},route="b"),
                              mode=mode,cap=1000) as recording:
                s=e.session("b",2048)
                results=[s.turn(t) for t in episodes]
            checks.append([(r["graph"],r["candidates"],r["state"],r["answer"],r["trace"].get("used"),
                            r["trace"]["memory"]["question"]) for r in results])
            if mode=="full":
                receipt=recording.receipt()
                details=receipt["private_detail"].values()
                span=next(record["data"]["theme"] for record in details
                          if isinstance(record.get("data"),dict) and record["data"].get("family")=="locative-state")
        self.assertEqual(episodes[0][slice(*span)],"地图")
        self.assertEqual(checks[0],checks[1]);self.assertEqual(checks[1],checks[2])


class AuthorityUnit(unittest.TestCase):
    def test_substring_does_not_target_larger_mention(self):
        from types import SimpleNamespace as NS
        world=NS(mentions=[NS(identity="cart",name="推车"),NS(identity="instrument",name="推车仪")])
        self.assertEqual(affected((world,),"更正，推车仪位于机房。"),frozenset({"instrument"}))
        self.assertNotIn("cart",affected((world,),"更正，推车仪器位于机房。"))

    def test_epistemic_marker_is_half_open(self):
        found=scope_authority("工作人员没能证实地图在仓库",offset=5)
        self.assertIs(found.authority,Authority.EPISTEMIC)
        self.assertEqual(found.span,(9,13))


if __name__=="__main__":
    unittest.main()
