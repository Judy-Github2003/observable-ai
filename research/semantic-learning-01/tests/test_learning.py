import unittest, math
from sl01.objectives import Choice,gradient,top
from sl01.params import SparseAdaGrad,key
from sl01.training import Group,fit_epoch,evaluate,check_partitions
from sl01.losses import compare,best_reference
from sl01.features import graph_features
from sl01.diagnostics import diagnose
from sl01.attribution import sampled
from sl01.kva_exact import self_test
from sl01.calibration import fit,decision,lower_bound
from sl01.forest_training import checked_objective,forest_nll
from sl01.packed import choices,Edge


def entity(n):return {'kind':'entity','name':n,'type':'person'}
def event(n,who='小王'):return {'kind':'event','predicate':n,'roles':{'agent':entity(who)}}
def op(n,*args):return {'kind':'operator','operator':n,'args':list(args)}

class LearningTests(unittest.TestCase):
    def rows(self):return (Choice('bad',{'x':-1},0,1,False),Choice('good',{'x':1},0,0,True))
    def test_risk_finite_diff(self):
        rows=self.rows();w={'x':.3};g=gradient(rows,w)['gradient']['x'];h=1e-5
        num=(gradient(rows,{'x':.3+h})['loss']-gradient(rows,{'x':.3-h})['loss'])/(2*h)
        self.assertAlmostEqual(g,num,places=8)
    def test_nll_finite_diff(self):
        rows=(*self.rows(),Choice('also',{'x':.4},.1,0,True));w={'x':.3};h=1e-5
        g=gradient(rows,w,'nll')['gradient']['x']
        num=(gradient(rows,{'x':.3+h},'nll')['loss']-gradient(rows,{'x':.3-h},'nll')['loss'])/(2*h)
        self.assertAlmostEqual(g,num,places=8)
    def test_no_positive_not_fake_gradient(self):
        r=gradient((self.rows()[0],),{},'nll');self.assertEqual(r['status'],'NO_GOLD_IN_DOMAIN');self.assertIsNone(r['loss'])
    def test_unknown_label_not_negative(self):
        with self.assertRaises(ValueError):gradient((Choice('x',{},gold=None),),{},'nll')
    def test_duplicate_choice_rejected(self):
        with self.assertRaises(ValueError):gradient((self.rows()[0],)*2,{})
    def test_sparse_update(self):
        s=SparseAdaGrad(weights={'never':.9},frozen=frozenset({'frozen'}))
        s.update({'x':-1,'frozen':10});self.assertGreater(s.weights['x'],0);self.assertNotIn('frozen',s.weights);self.assertEqual(s.weights['never'],.9)
    def test_checkpoint(self):
        s=SparseAdaGrad();s.update({'x':-1});r=s.snapshot();self.assertEqual(SparseAdaGrad.restore(r).snapshot(),r)
        r['weights']['x']=7
        with self.assertRaises(ValueError):SparseAdaGrad.restore(r)
    def test_bounds(self):
        s=SparseAdaGrad(bound=.1)
        for _ in range(40):s.update({'x':-100})
        self.assertLessEqual(s.weights['x'],.1)
    def test_only_fit(self):
        rows=self.rows();groups=[Group('a','a','fit','root',rows),Group('b','b','tune','root',tuple(Choice(r.identity,{'z':v},r.offset,r.loss,r.gold) for r,v in zip(rows,(-1,1))))]
        s=SparseAdaGrad();fit_epoch(groups,s);self.assertIn('x',s.weights);self.assertNotIn('z',s.weights)
        self.assertEqual(evaluate(groups,s.weights)['fit:root']['top_correct'],1)
    def test_group_leak(self):
        with self.assertRaises(ValueError):check_partitions([Group('a','same','fit','root',()),Group('b','same','tune','root',())])
    def test_sealed_rejected(self):
        with self.assertRaises(ValueError):check_partitions([Group('x','x','sealed','root',())])
    def test_loss_penalizes_extra(self):
        a=event('buy');b=op('and',a,event('eat'));self.assertGreater(compare(a,b)['loss'],0)
    def test_missing_layer_mask(self):
        a=event('buy');b=event('buy');b['roles']['agent']['type']='unknown'
        self.assertTrue(compare(a,b,['scope','predicate','role','value'])['exact']);self.assertFalse(compare(a,b,['type'])['exact'])
    def test_empty_reference_is_unobserved(self):self.assertIsNone(compare({},event('buy')))
    def test_multi_reference(self):
        a=event('buy');b=event('eat');self.assertTrue(best_reference([a,b],b,['predicate'])['exact'])
    def test_feature_collision_distinguishable(self):
        a,b,c=map(event,['buy','read','eat']);x=op('conditional',a,op('and',b,c));y=op('and',op('conditional',a,b),c)
        self.assertNotEqual(graph_features(x),graph_features(y))
    def test_no_surface_identity_features(self):
        self.assertEqual(graph_features(event('buy','小王')),graph_features(event('buy','小李')))
    def test_diagnostic_retention(self):
        a=event('buy');b=event('eat');r=[{'id':'b','graph':b,'features':{}}]
        self.assertEqual(diagnose([a],['predicate'],[a,b],r,'b',True)['reason'],'LOST_DURING_RETENTION')
        self.assertEqual(diagnose([a],['predicate'],None,r,'b',True)['reason'],'GENERATION_UNOBSERVED')
    def test_diagnostic_collision(self):
        a=event('buy');b=event('eat');r=[{'id':k,'graph':g,'features':{'x':1}} for k,g in [('a',a),('b',b)]]
        self.assertEqual(diagnose([a],['predicate'],[a,b],r,'b',True)['reason'],'FEATURE_COLLISION')
        r[1]['offset']=1
        self.assertEqual(diagnose([a],['predicate'],[a,b],r,'b',True)['reason'],'RANKING_ERROR')
    def test_shapley_exact(self):self.assertAlmostEqual(self_test()['shapley']['C'],15)
    def test_shapley_sampled(self):
        r=sampled(['a','b'],lambda s:3*('a'in s)+4*('b'in s),permutations=32,max_replays=4)
        self.assertEqual(r['complete_permutations'],32);self.assertEqual(r['phi'],{'a':3,'b':4});self.assertEqual(r['replays'],4)
    def test_shapley_budget(self):
        r=sampled(['a','b','c'],lambda s:len(s),max_replays=2);self.assertEqual(r['complete_permutations'],0);self.assertIsNone(r['phi']['a'])
    def test_calibration(self):
        row={'task':'role','limited':False,'score':4,'margin':.5,'correct':True,'split':'calibration'}
        table=fit([row]*100);self.assertTrue(decision(table,row)['accepted']);self.assertFalse(decision(table,{**row,'task':'unknown'})['accepted']);self.assertFalse(decision(table,row)['verified_world'])
        self.assertFalse(decision(fit([row]),row)['accepted'])
    def test_calibration_split(self):
        with self.assertRaises(ValueError):fit([{'split':'fit'}])
    def test_forest_check(self):
        f,r=choices(3);cert={k:True for k in ('acyclic','interface_compatible','additive_score','additive_loss','derivation_measure_declared')}
        self.assertLess(checked_objective(f,r,{},certificate=cert,check_small=True)['enumeration_gradient_error'],1e-8)
        with self.assertRaises(ValueError):checked_objective(f,r,{},certificate={})
    def test_forest_nll(self):
        f={'r':(Edge('yes',features=(('w',1.),)),Edge('no',features=(('w',-1.),)))};g={'r':(f['r'][0],)}
        cert={k:True for k in ('acyclic','interface_compatible','additive_score','additive_loss','derivation_measure_declared','gold_subforest_subset')}
        r=forest_nll(f,'r',g,'r',{},certificate=cert);self.assertAlmostEqual(r['loss'],math.log(2));self.assertAlmostEqual(r['gradient']['w'],-1)

if __name__=='__main__':unittest.main()
