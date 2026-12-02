"""Codex, 2026-12-02. Public shape and scope controls for A-line constituents."""
import os
from pathlib import Path
import sys
import unittest

from sl02.live import extend


FDA_ROOT = os.getenv("SL02_FDA_EXTRACT")


@unittest.skipUnless(FDA_ROOT, "set SL02_FDA_EXTRACT to the FDA result extraction")
class TestCompoundNominals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(FDA_ROOT)
        sys.path.insert(0,str(path/"fda-task"))
        from adapters.live import load_engine, observe
        from fda.core import RunContext, digest

        cls.load=staticmethod(load_engine)
        cls.observe=staticmethod(observe)
        cls.context=RunContext
        cls.digest=staticmethod(digest)
        cls.snapshot=path/"frozen"

    def new(self,**flags):
        stock=self.load(self.snapshot/"research",checkpoint=self.snapshot/"checkpoint.json",knowledge=True)
        return extend(stock,nominal=True,**flags)

    def local(self, text):
        engine=self.new()
        work=engine.analysis_type(engine,text,"b",1024,{},False,16,False,forest=None)
        return work,work.nominal(0,len(text))

    def test_number_layers_retain_distinct_scope(self):
        _,rows=self.local("三百二十三件便携设备")
        # This classifier belongs to the inherited scope inventory; explicit A
        # long counts compose with the underlying noun even when the head is new.
        self.assertTrue(any(row.graph["name"]=="设备" and row.graph.get("quantity")==323
                            and row.graph.get("modifiers")==["便携"] for row in rows),rows)

    def test_geographic_and_institutional_dependents(self):
        _,rows=self.local("上海大学研发中心")
        self.assertTrue(any(row.graph["type"]=="organization" and row.graph["name"]=="研发中心"
                            and row.graph.get("attributed_to",{}).get("name")=="大学"
                            and "上海" in row.graph["attributed_to"].get("modifiers",())
                            for row in rows))
        _,wrong=self.local("玻璃大学研发中心")
        self.assertFalse(any(row.certain and row.graph.get("attributed_to",{}).get("modifiers")==["玻璃"]
                             for row in wrong))

    def test_title_name_not_unconstrained_person_guess(self):
        _,good=self.local("公司总经理刘青")
        self.assertTrue(any(row.certain and row.graph.get("name")=="刘青" and
                            row.graph.get("entity_profile",{}).get("name")=="总经理" for row in good))
        _,unknown=self.local("枣琅尹腊")
        self.assertFalse(any(row.certain and row.graph["type"]=="person" for row in unknown))

    def test_coordination_preserves_membership_without_identity(self):
        _,rows=self.local("样品瓶和标本盒")
        valid=[row for row in rows if row.graph.get("members")]
        self.assertTrue(valid)
        self.assertTrue(all(row.graph["uncertain"] and not row.certain and row.graph["quantity"]==2
                            and [r["name"] for r in row.graph["members"]]==["样品瓶","标本盒"]
                            for row in valid))

    def test_relative_gap_is_attributive(self):
        _,rows=self.local("老师刚制作的轻便标示牌")
        candidates=[row.graph for row in rows if row.certain and row.graph.get("relative")]
        self.assertTrue(any(graph["name"]=="标示牌" and graph["relative"]["predicate"]=="manufacture"
                            and graph["relative"]["head_role"]=="theme"
                            and graph["relative"]["roles"]["agent"]["name"]=="老师"
                            and graph["relative"]["adverbial"]=="刚" for graph in candidates))

    def test_budget_and_fda_modes_share_shape_plans(self):
        engine=self.new()
        text="经理购买了这个便携测量仪。"
        run=self.context(self.digest([text]),"sl02-a-public-test",{},{"budget":2048},route="joint")
        outcomes=[]
        for mode in ("off","counters","full"):
            with self.observe(engine,run,mode,5000) as obs:
                parsed=engine.parse(text,"joint",2048,trace=True,diagnostic=True)
            trace=parsed["trace"]
            branches=[br["sl02_nominal_chart"] for br in trace["branches"] if "sl02_nominal_chart" in br]
            self.assertTrue(branches)
            self.assertTrue(any(br["plan_hits"] and br["packed_nodes"] for br in branches),branches)
            if mode!="off":
                self.assertIn("sl02_nominal",obs.recorder.receipt()["totals"])
            outcomes.append((parsed["graph"],parsed["interpretations"],parsed["decision"],trace.get("used"),
                             [(br["lane_steps"],br["packed_nodes"]) for br in branches]))
        self.assertEqual(outcomes[0],outcomes[1])
        self.assertEqual(outcomes[1],outcomes[2])

    def test_classifier_type_rejection(self):
        _,rows=self.local("两名档案柜")
        self.assertFalse(any(g.graph.get("quantity")==2 and g.graph.get("type")=="container" for g in rows))
