import unittest
from sl01.packed import *
class TestBackprop(unittest.TestCase):
    def test_exact(self):
        f,r=choices(8);w={'A:lex':.3,'B:role':-.2,'B:lex':.12,'A:role':.17};a=evaluate(f,r,w);b=enumerate_small(f,r,w)
        self.assertEqual(b['derivations'],256);self.assertAlmostEqual(a['log_z'],b['log_z'],places=10);self.assertAlmostEqual(a['risk'],b['risk'],places=10)
        for k in w:self.assertAlmostEqual(a['gradient'][k],b['gradient'][k],places=10)
    def test_finite_diff(self):
        f,r=choices(20);w={'A:lex':.2,'A:role':-.1,'B:lex':-.4,'B:role':.5}
        for obj in ('risk','partition'):
            a=evaluate(f,r,w,obj)
            for k in w:self.assertAlmostEqual(a['gradient'][k],numerical(f,r,w,k,obj),places=6)
    def test_AND_and_shared(self):
        f={'root':(Edge('r1',('a','b'),(('w',.7),),.2),Edge('r2',('a',),(),.4)), 'a':(Edge('a1',(),(('w',1.),),0.),Edge('a2',(),(),1.)), 'b':(Edge('b1',('a',),(),.3),Edge('b2',(),(('w',-.2),),0.))}
        a=evaluate(f,'root',{'w':.5});b=enumerate_small(f,'root',{'w':.5});self.assertAlmostEqual(a['risk'],b['risk']);self.assertAlmostEqual(a['gradient']['w'],b['gradient']['w'])
    def test_cycle(self):
        with self.assertRaises(ValueError):evaluate({'r':(Edge('e',('r',)),)},'r',{})
    def test_derivatives_shared(self):
        f={'r':(Edge('r',('a','a')),),'a':(Edge('a0',(),(('w',1.),),0.),Edge('a1',(),(),1.))};self.assertAlmostEqual(evaluate(f,'r',{'w':0.})['gradient']['w'],-.5)
    def test_big(self):
        f,r=choices(20);a=evaluate(f,r,{});self.assertEqual(a['forward_edges'],41);self.assertAlmostEqual(a['risk'],10.);self.assertEqual(a['nodes'],21)
    def test_duplicate_edge(self):
        with self.assertRaises(ValueError):evaluate({'r':(Edge('e'),Edge('e'))},'r',{})
    def test_missing_child(self):
        with self.assertRaises(ValueError):evaluate({'r':(Edge('e',('a',)),)},'r',{})
if __name__=='__main__':unittest.main()
