"""Codex, 2026-12-02. Verify source scope discrimination and runtime frame ownership."""
import os
from pathlib import Path
import unittest
from types import SimpleNamespace

from sl02.source_frames import source_anchors, source_layouts
from sl02.source_specs import BY_FORM, CONTRACTS
from tools.b_compile import decide, native_identity, same_semantics


class ReviewedContracts(unittest.TestCase):
    def test_contract_identity_and_role_identity_are_unique(self):
        self.assertEqual(len(CONTRACTS),len({c.identity for c in CONTRACTS}))
        for c in CONTRACTS:
            self.assertTrue(c.definition and c.excludes)
            self.assertEqual(len(c.slots),len({r.native for r in c.slots}),c.identity)
            self.assertEqual(len(c.slots),len({r.role for r in c.slots}),c.identity)

    def test_as_srl_argument_label_has_no_global_semantic_role(self):
        happen=next(c for c in BY_FORM['发生'] if c.key.endswith('happen-alone'))
        buy=next(c for c in BY_FORM['购买'] if c.key=='buy')
        self.assertEqual(happen.slots[0].native,buy.slots[0].native)
        self.assertEqual(happen.slots[0].role,'theme')
        self.assertEqual(buy.slots[0].role,'agent')

    def test_native_layout_failure_stays_unobserved(self):
        frame=next(c for c in BY_FORM['进行'] if c.key.endswith('conduct-activity'))
        text='实验进行公司'; args=[('ARG0','公司',(4,6)),('ARG1','实验',(0,2))]
        self.assertEqual(decide(text,'进行',(2,4),args,frame),(None,'ARGUMENT_DIRECTION_OR_ORDER'))
        self.assertEqual(decide(text,'进行',(2,4),args+args[:1],frame),(None,'UNALIGNED_OR_DUPLICATED_CORE'))

    def test_local_readings_not_equated_by_native_anchor(self):
        sources=BY_FORM['有']
        args=[('ARG0','教室',(0,2)),('ARG1','桌子',(3,5))]
        positive=[(c,projection[0],projection[1]) for c in sources
                  if (projection:=decide('教室有桌子','有',(2,3),args,c)[0])]
        self.assertEqual([c.key for c,_,_ in positive],['sl02-src:exist-place'])
        self.assertTrue(same_semantics(positive))
        self.assertEqual(positive[0][1][0][0].role,'location')
        args=[('ARG0','老师',(0,2)),('ARG1','桌子',(3,5))]
        positive=[c.key for c in sources if decide('老师有桌子','有',(2,3),args,c)[0]]
        self.assertEqual(positive,['possess'])

    def test_native_identity_includes_exact_arguments(self):
        x=native_identity('text','发出',(2,4),[('ARG0',(0,2)),('ARG1',(4,6))])
        y=native_identity('text','发出',(2,4),[('ARG1',(4,6)),('ARG0',(0,2))])
        self.assertEqual(x,y)
        self.assertNotEqual(x,native_identity('text','发出',(2,4),[('ARG0',(0,1)),('ARG1',(4,6))]))

    def test_scoped_construction_keeps_overt_spans_and_sign(self):
        form='进行'; spec=BY_FORM[form][0]; frame=SimpleNamespace(key=spec.key,forms=[form],effect=None)
        engine=SimpleNamespace(sl02_source_contracts={(frame.key,form):(spec,)})
        fl=list(source_layouts(engine,'公司不进行试验',0,7,3,5,frame))
        self.assertEqual(fl[0].slots,(('agent',(0,2)),('activity',(5,7))))
        self.assertEqual(fl[0].polarity,('negation',))
        self.assertFalse(list(source_layouts(engine,'据说公司进行试验',0,8,4,6,frame)))


@unittest.skipUnless(os.environ.get('SL02_FDA_EXTRACT'),'point SL02_FDA_EXTRACT to extracted FDA result')
class SourceRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sl02.runtime import connect_fda, open_engine
        cls.frozen=connect_fda(Path(os.environ['SL02_FDA_EXTRACT']))
        cls.open_engine=staticmethod(open_engine)

    def test_source_parse_effect_free_and_alias_canonical(self):
        with self.open_engine(self.frozen,arm='ABC') as engine:
            self.assertGreaterEqual(engine.sl02_source_receipt['distinct_runtime_frames_created'],110)
            self.assertEqual({engine.frame_contract(c.key).effect for c in CONTRACTS if not c.reuse},{None})
            top=engine.parse('公司建立了委员会','b',2048,diagnostic=True).get('best')
            self.assertEqual(top['graph']['predicate'],'sl02-establish')
            self.assertIn(('sl02-establish','建立'),engine.sl02_gated_aliases)
            all_canonical=engine.parse('企业设立海外研发部门','b',2048,diagnostic=True)
            self.assertEqual({r['graph'].get('predicate') for r in all_canonical['interpretations']},{'sl02-establish'})

    def test_scoped_anchor_catalog_keeps_legacy_boundaries_unchanged(self):
        with self.open_engine(self.frozen,arm='B') as engine:
            sent='公司建立委员会'
            self.assertFalse(engine.frames.get('建立'))
            found=source_anchors(engine,sent,0,len(sent))
            routed=[(lo,hi,frame.key) for lo,hi,frame in found
                    if any(source_layouts(engine,sent,0,len(sent),lo,hi,frame))]
            self.assertEqual(routed,[(2,4,'sl02-establish')])
            self.assertFalse(engine.frames.get('进行'))
            self.assertEqual(engine.frame_contract('sl02-src:conduct-activity').forms,('进行',))

    def test_same_glyph_with_different_senses_reaches_real_parser(self):
        with self.open_engine(self.frozen,arm='ABC') as engine:
            for sentence,expected in (('教室有桌子','sl02-src:exist-place'),('老师有书','possess'),
                                      ('教室没有桌子','sl02-src:absence-place'),('老师称量梨','sl02-src:weigh')):
                result=engine.parse(sentence,'b',2048,trace=True,diagnostic=True)
                self.assertEqual(result['best']['graph'].get('predicate'),expected,sentence)
                self.assertTrue(result['best']['evidence'])


if __name__=='__main__':
    unittest.main()
