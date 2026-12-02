import unittest,sys,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from stcn.input_contract import make_a,validate
class ContractTest(unittest.TestCase):
    def setUp(self):self.a=make_a('p',['小王','购买','了','两个','苹果','。'])
    def test_valid(self):self.assertTrue(validate(self.a))
    def test_pos_leak(self):
        self.a['tokens'][0]['pos']='PROPN'
        with self.assertRaises(ValueError):validate(self.a)
    def test_reference_leak(self):
        self.a['reference']={}
        with self.assertRaises(ValueError):validate(self.a)
    def test_missing_span(self):
        self.a['tokens'].pop(1)
        with self.assertRaises(ValueError):validate(self.a)
    def test_mismatch(self):
        self.a['tokens'][0]['text']='小李'
        with self.assertRaises(ValueError):validate(self.a)
    def test_b_no_tokens(self):
        self.a['arm']='B'
        with self.assertRaises(ValueError):validate(self.a)
        del self.a['tokens'];self.assertTrue(validate(self.a))
    def test_c(self):
        self.a['arm']='C'
        with self.assertRaises(ValueError):validate(self.a)
        for t in self.a['tokens']:t['pos']='X'
        self.assertTrue(validate(self.a))
    def test_unicode(self):self.assertTrue(validate(make_a('unicode',['𠮷','先生','购买','苹果','。'])))
