"""Codex, 2026-12-02. Exercise the weighted, recursive SL02 event path."""
import os
from pathlib import Path
import unittest

from sl02.runtime import connect_fda,open_engine
from sl02.local_training import LocalChoice,nll


@unittest.skipUnless(os.environ.get('SL02_FDA_EXTRACT'),'Frozen FDA runtime required')
class LocalEventIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen=connect_fda(Path(os.environ['SL02_FDA_EXTRACT']))

    def test_real_recursive_daughter_is_kept(self):
        with open_engine(self.frozen,arm='ABC') as engine:
            for route in ('a','b','joint'):
                value=engine.parse('老师希望学生购买一本书。',route,2048,diagnostic=True)
                self.assertTrue(any(row['graph'].get('predicate')=='want' and
                   row['graph']['roles']['content'].get('predicate')=='buy' and
                   row['graph']['roles']['content']['roles']['agent']['name']=='学生' and
                   not row.get('hard_rejected') for row in value['interpretations']))

    def test_zero_effect_source_frames(self):
        with open_engine(self.frozen,arm='ABC') as engine:
            query='教室有桌子。'
            frame='sl02-src:exist-place'
            view=engine.parse(query,'b',2048,diagnostic=True)
            self.assertTrue(any(row['graph'].get('predicate')==frame for row in view['interpretations']))
            self.assertIsNone(engine.frame_contract(frame).effect)

    def test_verified_score_feature_is_on_real_event_lane(self):
        from adapters.live import observe
        from fda.core import RunContext,digest
        text='公司建立委员会。'
        ctx=RunContext(digest(text),'freeze-1',{}, {'budget':2048})
        with open_engine(self.frozen,arm='ABC') as one, \
             open_engine(self.frozen,arm='ABC',event_weights={'sl02/layout/sl02-source-svo':.4}) as two:
            score={}
            for n,engine in enumerate((one,two)):
                with observe(engine,ctx,'full',cap=2000) as observer:
                    engine.parse(text,'b',2048,diagnostic=True)
                side=observer.receipt()
                score[n]=[side['private_detail'][event['event_id']]['data']
                          for event in side['recorder']['events'] if event['stage']=='sl02_event']
            resets=lambda rows:{(r['id'],r['layout']):r['weight_delta'] for r in rows}
            self.assertTrue(score[0])
            self.assertEqual(set(resets(score[0])),set(resets(score[1])))
            self.assertTrue(any(d>0 for d in resets(score[1]).values()))


class FiniteTrainingTest(unittest.TestCase):
    def test_unseen_gold_produces_zero_trainable_evidence(self):
        result=nll([LocalChoice('observed',{'score':1.},False,0.)],{})
        self.assertEqual(result['status'],'NO_GOLD_IN_DOMAIN')
        self.assertEqual(result['gradient'],{})
