import unittest
from fda.core import Recorder, State, Observation, Stage, Pipeline, presence
from fda.semantic import root_diagnosis, question_observation, feature_collision
from fda.profiles import dialogue
from fda.interventions import Replay, assess, coalition_values, exact_shapley
from fda.census import summarize

GOOD={'predicate':'buy'};BAD={'predicate':'sell'}

def graph_view(gen,ret,top,accepted=False,graph=None,**kwargs):
    return dict(generated=gen,retained=ret,top1=top,accepted=accepted,graph=graph,**kwargs)

def diagnose(v):return root_diagnosis(v,[GOOD],lambda a,b:a==b,record_ref='receipt:1')

def replay(factors=(),ok=False,sig='same',context='same',loss=1.):
    return Replay('case',context,tuple(factors),ok,loss,sig,'receipt')

class TraceTests(unittest.TestCase):
    def test_disabled_noop(self):
        t=Recorder('r','c',enabled=False);t.emit('a','k','r');t.finish_stage('a');self.assertFalse(t.events);self.assertEqual(t.visibility('a'),'UNOBSERVED_OR_OPEN')
    def test_cap_counts(self):
        t=Recorder('r','c',cap=1);t.emit('a','k','r');t.emit('a','k','r');t.finish_stage('a');self.assertEqual(t.totals['a'],2);self.assertEqual(t.dropped['a'],1);self.assertEqual(t.visibility('a'),'BOUNDED')
    def test_budget_distinct(self):
        t=Recorder('r','c');t.mark_limit('a');t.finish_stage('a');self.assertEqual(t.visibility('a'),'BOUNDED')
    def test_complete_only_declared(self):
        t=Recorder('r','c');self.assertEqual(t.visibility('a'),'UNOBSERVED_OR_OPEN');t.finish_stage('a');self.assertEqual(t.visibility('a'),'COMPLETE_DECLARED_STAGE')
    def test_unknown_empty(self):self.assertEqual(presence([],bool,visibility='BOUNDED')[0],State.UNKNOWN)
    def test_complete_empty(self):self.assertEqual(presence([],bool,visibility='COMPLETE_DECLARED_STAGE')[0],State.FAIL)
    def test_positive_despite_cap(self):self.assertEqual(presence([1],bool,visibility='BOUNDED')[0],State.PASS)
    def test_missing_not_empty(self):self.assertEqual(presence(None,bool,visibility='COMPLETE_DECLARED_STAGE')[0],State.UNKNOWN)
    def test_evidence_required(self):
        with self.assertRaises(ValueError):Observation('a',State.FAIL,'F01','case')
    def test_cycle(self):
        with self.assertRaises(ValueError):Pipeline([Stage('a',('b',)),Stage('b',('a',))])
    def test_frontier_dag(self):
        f=dialogue().frontier([Observation('premise_parse',State.FAIL,'F08','probe',('a',)),Observation('premise_update',State.FAIL,'F16','probe',('b',)),Observation('query_parse',State.FAIL,'F04','probe',('c',)),Observation('retrieve',State.FAIL,'F16','probe',('d',))]);self.assertEqual({r['stage'] for r in f},{'premise_parse','query_parse'})
    def test_unknown_prerequisite(self):
        f=Pipeline([Stage('a'),Stage('b',('a',))]).frontier([Observation('b',State.FAIL,'F08','probe',('b',))]);self.assertEqual(f[0]['certainty'],'PROVISIONAL')

class GraphTests(unittest.TestCase):
    def test_missing_root(self):self.assertEqual(diagnose(graph_view(None,[],None))['stage'],'ROOT_NOT_OBSERVED')
    def test_empty_root(self):
        r=diagnose(graph_view([],[],None));self.assertEqual(r['stage'],'EMPTY_OBSERVED_ROOT_POOL');self.assertFalse(r['root_absence_proves_impossibility'])
    def test_wrong_root(self):self.assertEqual(diagnose(graph_view([BAD],[BAD],BAD,True,BAD))['stage'],'WRONG_ONLY_OBSERVED_ROOT_POOL')
    def test_retention(self):self.assertEqual(diagnose(graph_view([GOOD,BAD],[BAD],BAD))['stage'],'RETENTION_MISS_OBSERVED')
    def test_rank(self):self.assertEqual(diagnose(graph_view([GOOD,BAD],[BAD,GOOD],BAD))['stage'],'RANKING_MISS')
    def test_abstain(self):self.assertEqual(diagnose(graph_view([GOOD],[GOOD],GOOD))['stage'],'FIRST_CORRECT_NOT_ACCEPTED')
    def test_accept(self):self.assertTrue(diagnose(graph_view([GOOD],[GOOD],GOOD,True,GOOD))['accepted_correct'])
    def test_accepted_graph_not_top(self):self.assertEqual(diagnose(graph_view([GOOD,BAD],[GOOD,BAD],GOOD,True,BAD))['stage'],'ACCEPTED_GRAPH_DIFFERS')
    def test_inconsistent_observation(self):self.assertIn('ROOT_VISIBILITY_INCOMPLETE_OR_INCONSISTENT',diagnose(graph_view([], [GOOD],GOOD))['visibility_flags'])
    def test_capped(self):self.assertIn('CAP_REPORTED',diagnose(graph_view([],[],None,generated_scan_capped=True))['visibility_flags'])
    def test_collision_with_offset(self):
        rows=[dict(graph=BAD,features={'x':1},offset=0),dict(graph=GOOD,features={'x':1},offset=0)];self.assertTrue(feature_collision(rows,lambda g:g==GOOD)['collision']);rows[1]['offset']=1;self.assertFalse(feature_collision(rows,lambda g:g==GOOD)['collision'])
    def test_missing_features(self):self.assertIsNone(feature_collision([{'graph':BAD},{'graph':GOOD}],lambda g:g==GOOD)['collision'])
    def test_missing_memory_trace(self):self.assertIsNone(question_observation({},[{}])['any_prior_assertion_applied'])
    def test_memory_applied_not_truth(self):
        x={'trace':{'memory':{'assertion_attempts':[{'asserted_paths':[{'outcome':'APPLIED'}]}]}}};o=question_observation({'retained':[]},[x]);self.assertTrue(o['any_prior_assertion_applied']);self.assertIsNone(o['premises_are_correct'])

class ReplayTests(unittest.TestCase):
    def test_rescue(self):self.assertEqual(assess(replay(),replay(('frame',),True,'yes',loss=0),replay())['status'],'TARGET_RESCUED')
    def test_bad_context(self):
        with self.assertRaises(ValueError):assess(replay(),replay(('x',),context='diff'),replay())
    def test_bad_restore(self):self.assertEqual(assess(replay(),replay(('x',)),replay(sig='diff'))['status'],'RESTORE_MISMATCH')
    def test_bad_sham(self):self.assertEqual(assess(replay(),replay(('x',)),replay(),sham=replay(sig='diff'))['status'],'SHAM_CHANGED_OUTCOME')
    def test_factorial(self):
        rows=[replay(),replay(('a',)),replay(('b',)),replay(('a','b'),True,'yes',loss=0)];v=exact_shapley(coalition_values(rows,['a','b']),['a','b']);self.assertEqual(v,{'a':.5,'b':.5})
    def test_missing_cell(self):
        with self.assertRaises(ValueError):coalition_values([replay()],['a'])
    def test_invalid_loss(self):
        with self.assertRaises(ValueError):replay(loss=float('nan'))

class CensusTests(unittest.TestCase):
    def row(self,case='one',cohort='dev'):return dict(cohort=cohort,arm='W1',metric='graph',unit='input',split='fit',case_id=case,turn=0,stage='RANKING_MISS',supported_causes=['F13','F14','F14'])
    def test_separate_cohorts(self):self.assertEqual(len(summarize([self.row(),self.row(cohort='old')])['groups']),2)
    def test_duplicate(self):
        with self.assertRaises(ValueError):summarize([self.row(),self.row()])
    def test_counts(self):
        g=summarize([self.row()])['groups'][0];self.assertEqual(g['primary_cause_counts'],{'UNLOCALIZED':1});self.assertEqual(g['nonexclusive_supported_cause_counts']['F14'],1);self.assertIsNone(g['accepted_precision'])

from fda.local import role_domain
class LocalTests(unittest.TestCase):
    def layout(self):return {'predicate':'buy','anchor':[2,3],'domains':{'theme':[{'id':'a','graph':{'name':'书'},'span':[3,4]}]},'selected_assignments':[{'theme':'a'}]}
    def test_value(self):
        r=role_domain([self.layout()],frame_id='buy',role_id='theme',expected_name='书');self.assertEqual(r['state'],'PASS');self.assertTrue(r['selected_matching_observed']);self.assertEqual(r['reference_kind'],'VALUE_PROJECTION')
    def test_unverified_offsets(self):self.assertEqual(role_domain([self.layout()],frame_id='buy',role_id='theme',expected_span=(3,4))['reason'],'OFFSET_PROFILE_UNVERIFIED')
    def test_bounded_missing(self):self.assertEqual(role_domain([self.layout()],frame_id='buy',role_id='theme',expected_name='文件')['state'],'UNKNOWN')
    def test_multiple_occurrences(self):
        a=self.layout();b=self.layout();b['anchor']=[5,6];self.assertEqual(role_domain([a,b],frame_id='buy',role_id='theme',expected_name='书')['reason'],'MULTIPLE_PREDICATE_OCCURRENCES')
