import unittest
from types import SimpleNamespace as NS
from sl02.native import Mapping, aligned, project, occurrence_id
from sl02.local_training import LocalChoice, nll
from sl02.commitment import Pending, affected, blocks, epistemic_block, repair_intent
from sl02.registry import LEXICAL, MODIFIERS

class NativeTests(unittest.TestCase):
    def setUp(self):
        self.text='甲购买书';self.occ={'pred':'购买','position':[2,3],'arguments':[{'role':'ARG0','position':[1,1],'value':'甲'},{'role':'ARG1','position':[4,4],'value':'书'}]}
        self.map=Mapping('AS-SRL/CPB1.0','购买',None,'buy',(('ARG0','agent'),('ARG1','theme')),'reviewed-example','synthetic-test')
    def test_position(self): self.assertEqual(aligned(self.text,[2,3],'购买'),(1,3))
    def test_bad_position(self): self.assertIsNone(aligned(self.text,[1,3],'购买'))
    def test_invalid_position(self): self.assertIsNone(aligned(self.text,[True,3],'购买'))
    def test_native_projection(self):
        t,p=project(self.text,self.occ,[self.map]);self.assertEqual(t['mapped_form'],1);self.assertEqual(p[0]['roles'][1]['span'],(3,4))
    def test_unknown_form(self): self.assertEqual(project(self.text,self.occ,[])[1],[])
    def test_scope_sense(self): self.assertEqual(project(self.text,{**self.occ,'sense':'different'},[self.map])[1],[])
    def test_source_scope(self): self.assertEqual(project(self.text,self.occ,[self.map],source='other')[1],[])
    def test_native_split(self): self.assertNotEqual(occurrence_id('x','train',1,0),occurrence_id('x','test',1,0))
    def test_unmapped_role(self):
        o={**self.occ,'arguments':[{'role':'ARG2','position':[4,4],'value':'书'}]};self.assertEqual(project(self.text,o,[self.map])[1][0]['unmapped_roles'],['ARG2'])
    def test_duplicate_roles(self):
        with self.assertRaises(ValueError): Mapping('s','x',None,'f',(('ARG0','a'),('ARG0','b')),'e','r')

class LearningTests(unittest.TestCase):
    def test_gradient(self):
        r=[LocalChoice('good',{'w':1},True),LocalChoice('bad',{'w':-1},False)]
        a=nll(r,{'w':0});self.assertAlmostEqual(a['gradient']['w'],-1);self.assertLess(nll(r,{'w':1})['loss'],a['loss'])
    def test_gradient_difference(self):
        r=[LocalChoice('g',{'w':.3},True),LocalChoice('h',{'w':-.4},True),LocalChoice('b',{'w':.9},False)]
        w=.2;h=1e-5;d=(nll(r,{'w':w+h})['loss']-nll(r,{'w':w-h})['loss'])/(2*h)
        self.assertAlmostEqual(nll(r,{'w':w})['gradient']['w'],d,places=8)
    def test_no_gold(self): self.assertEqual(nll([LocalChoice('x',{},False)],{})['status'],'NO_GOLD_IN_DOMAIN')
    def test_unknown(self): self.assertEqual(nll([LocalChoice('x',{},None)],{})['status'],'INCOMPARABLE_DOMAIN')
    def test_duplicate(self): self.assertEqual(nll([LocalChoice('x',{},True)]*2,{})['status'],'EMPTY_OR_DUPLICATE_DOMAIN')

class GuardTests(unittest.TestCase):
    def test_epistemic(self): self.assertTrue(epistemic_block('尚未证实设备在仓库'))
    def test_positive(self): self.assertFalse(epistemic_block('设备在仓库'))
    def test_correction(self): self.assertTrue(repair_intent('我刚才说错了，盒子其实在办公室'))
    def test_quoted_not_repair(self): self.assertFalse(repair_intent('他说我刚才说错了'))
    def test_affected(self): self.assertEqual(affected([NS(mentions=[NS(identity='a',name='设备'),NS(identity='b',name='报告')])],'设备不在这里'),frozenset({'a'}))
    def test_related_block(self): self.assertTrue(blocks([Pending('t',frozenset({'a'}))],[{'subject':'b','value':'a'}]))
    def test_unrelated(self): self.assertFalse(blocks([Pending('t',frozenset({'a'}))],[{'subject':'b','value':'c'}]))
    def test_unresolved(self): self.assertTrue(blocks([Pending('t',frozenset())],[{'subject':'b'}]))
    def test_no_support(self): self.assertTrue(blocks([Pending('t',frozenset({'a'}))],[]))
    def test_registry(self): self.assertEqual(len({r.identity for r in LEXICAL}),len(LEXICAL));self.assertTrue(all(r.types for r in MODIFIERS))
