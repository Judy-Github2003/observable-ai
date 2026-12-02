"""Codex, 2026-12-02. Frozen runtime instrumentation regression tests."""
from pathlib import Path
import os
from unittest import TestCase, skipUnless

from adapters.live import load_engine, observe
from fda.core import RunContext, digest
from tools.diagnose_live import local_refs
from tools.run_live import projection, records
from tools.score_native import compact_span


class LocalTraceTests(TestCase):
    def test_offsets_do_not_convert_unattested_spans(self):
        self.assertEqual(compact_span([3,5],[0,2,3,4]),[2,4])
        self.assertIsNone(compact_span([1,5],[0,2,3,4]))

    def test_repeated_predicates_keep_nested_paths(self):
        event={'predicate':'eat','roles':{'theme':'pear'}}
        self.assertEqual(list(local_refs({'operator':'and','args':[event,event]})),
                         [(('args',0),'eat',{'theme':'pear'}),(('args',1),'eat',{'theme':'pear'})])


@skipUnless(os.environ.get('FDA_RUNTIME_RESEARCH'), 'set FDA_RUNTIME_RESEARCH to run real SL01 integration')
class RuntimeTests(TestCase):
    def test_same_allocations_off_counters_full_with_scoped_recorders(self):
        research=Path(os.environ['FDA_RUNTIME_RESEARCH'])
        checkpoint=Path(os.environ.get('FDA_RUNTIME_CHECKPOINT', research/'semantic-learning-01/sl01/release_weights.json'))
        stock=load_engine(research,checkpoint=checkpoint,knowledge=True,instrumented=False)
        instrumented=load_engine(research,checkpoint=checkpoint,knowledge=True)
        probes=records(Path(__file__).resolve().parents[1]/'examples/public_requests.jsonl')
        for row in probes:
            for route in ('a','b','joint'):
                turns=row['turns']
                ctx=RunContext(digest(turns),'public-frozen',{}, {'budget':2048},route=route)
                expected=self.run_case(stock,turns,route)
                for mode in ('off','counters','full'):
                    with self.subTest(case=row['id'],route=route,mode=mode):
                        with observe(instrumented,ctx,mode,2,case_id=row['id']) as observation:
                            actual=self.run_case(instrumented,turns,route)
                        self.assertEqual(actual,expected)
                        receipt=observation.receipt()['recorder']
                        self.assertLessEqual(len(receipt['events']),2)
                        self.assertEqual(bool(receipt['events']), mode=='full')
                        if mode=='full':
                            self.assertTrue(receipt['dropped'])
                        if mode=='off':
                            self.assertFalse(receipt['totals'])

    @staticmethod
    def run_case(engine,turns,route):
        if len(turns)==1:
            return [projection(engine.parse(turns[0],route,2048,trace=True,diagnostic=True))]
        session=engine.session(route,2048)
        return [projection(session.turn(turn,trace=True)) for turn in turns]
