"""Actual frozen runtime integration; no private assets or sealed questions."""
import os, unittest
from pathlib import Path
from sl02.live import extend

ROOT=os.getenv('SL02_FDA_EXTRACT')
@unittest.skipUnless(ROOT,'set SL02_FDA_EXTRACT to extracted FDA result root')
class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0,str(Path(ROOT)/'fda-task'))
        from adapters.live import load_engine,observe
        from fda.core import RunContext,digest
        cls.load=staticmethod(load_engine);cls.observe=staticmethod(observe);cls.context=RunContext;cls.digest=staticmethod(digest)
    def engine(self, **flags):
        p=Path(ROOT)/'frozen';e=self.load(p/'research',checkpoint=p/'checkpoint.json')
        return extend(e,**flags)
    def functional(self,result):
        return {k:result.get(k) for k in ('status','graph','answer','interpretations','state','decision','candidates')}
    def test_disabled_exact(self):
        e=self.engine();self.assertIs(extend(e),e)
    def test_alias(self):
        text='老师选购了一本书。';e=self.engine(predicates=True)
        self.assertEqual(self.engine().parse(text,'b',2048)['status'],'UNKNOWN')
        self.assertEqual(e.parse(text,'b',2048)['graph']['predicate'],'buy')
    def test_nominal(self):
        e=self.engine(nominal=True);g=e.parse('老师购买了备用设备。','b',2048)['graph']
        self.assertEqual(g['roles']['theme']['name'],'设备');self.assertIn('备用',g['roles']['theme']['modifiers'])
    def test_compound(self):
        e=self.engine(nominal=True,predicates=True,layouts=True)
        result=e.parse('企业设立海外研发部门。','b',2048)
        graphs=[row['graph'] for row in result['interpretations'] if not row.get('hard_rejected')]
        self.assertTrue(any(g.get('predicate')=='sl02-establish' and
                            g['roles']['theme']['type']=='organization' and
                            '海外' in g['roles']['theme']['modifiers'] for g in graphs))
    def test_fda_modes(self):
        e=self.engine(nominal=True,predicates=True,layouts=True,commitment=True);t='企业设立海外研发部门。'
        c=self.context(self.digest(t),'sl02-ref',{}, {'budget':2048},route='b')
        rows=[]
        for mode in ('off','counters','full'):
            with self.observe(e,c,mode=mode,cap=5000) as obs: rows.append(self.functional(e.parse(t,'b',2048)))
        self.assertEqual(rows[0],rows[1]);self.assertEqual(rows[0],rows[2])
    def test_stale_query(self):
        seq=['小红把苹果放进盒子。','盒子在教室。','我刚才说错了，盒子其实在办公室。','苹果在哪里？']
        old=self.engine().session('b',2048);new=self.engine(commitment=True).session('b',2048)
        for t in seq: a=old.turn(t);b=new.turn(t)
        self.assertIn('教室',a['answer']);self.assertIn('办公室',b['answer']);self.assertNotIn('教室',b['answer'])
    def test_positive_query(self):
        s=self.engine(commitment=True).session('b',2048)
        for t in ['小红把苹果放进盒子。','盒子在教室。','苹果在哪里？']: r=s.turn(t)
        self.assertIn('教室',r['answer'])
    def test_epistemic_boundary(self):
        from solver02.memory import RawTurn
        surface='尚未证实盒子在教室'
        for guard in (False,True):
            e=self.engine(commitment=guard);s=e.session('b',2048)
            rows,_=s._candidates(e.parse('盒子在教室。','b',2048))
            self.assertTrue(rows)
            s._update(rows,RawTurn('turn-000001',surface),surface)
            self.assertEqual(bool(any(w.claims for w in s.worlds)),not guard)
    def test_retract_correction(self):
        s=self.engine(commitment=True).session('b',2048)
        for t in ['小红把苹果放进盒子。','盒子在教室。','刚才说错了，盒子在某处。']:s.turn(t)
        self.assertTrue(s.sl02_pending);s.retract('turn-000003');self.assertFalse(s.sl02_pending)
        self.assertIn('教室',s.turn('苹果在哪里？')['answer']);s.restore('turn-000003');self.assertTrue(s.sl02_pending)
