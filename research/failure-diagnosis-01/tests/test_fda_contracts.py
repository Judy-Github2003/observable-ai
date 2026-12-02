"""Regression checks for FDA v1 additions and non-semantic consumers."""
# Codex, 2026-12-02: verify new API without weakening taskpack tests.
from dataclasses import replace
import unittest

from examples.cross_domain_demo import BEFORE, action_run, main, reasoning_run
from fda.__main__ import verify_trace
from fda.census import summarize
from fda.consumers import ebp_route, kva_export
from fda.core import Observation, Pipeline, Recorder, RunContext, Stage, State, digest
from fda.diagnosis import Hypothesis, evaluate
from fda.interventions import assess


class ContextTests(unittest.TestCase):
    def test_asset_and_policy_snapshots_are_frozen(self):
        assets = {'rules': digest(['a'])}
        policy = {'budgets': [8]}
        context = RunContext(digest('input'), 'r-v1', assets, policy, turn=2)
        signature = context.invariant_hash
        assets.clear()
        policy['budgets'].append(9)
        receipt = context.receipt()
        receipt['assets'].clear()
        self.assertEqual(context.turn, 2)
        self.assertEqual(context.invariant_hash, signature)
        self.assertEqual(context.receipt()['policy'], {'budgets': [8]})
        self.assertEqual(set(context.receipt()['assets']), {'rules'})

    def test_trace_receipts_copy_stored_events(self):
        rec = Recorder('run', 'case', cap=2)
        event = rec.emit('root', 'PROPOSE', 'CANDIDATE', span=(2, 4), route='B', lane='direct')
        rec.emit('ranking', 'RETAIN', 'PASSES', parent_ids=(event,))
        rec.emit('root', 'PRUNE', 'LATE')
        rec.finish_stage('root')
        rec.receipt()['events'][0]['span'].append(6)
        stable = rec.receipt()
        self.assertEqual(stable['events'][0]['span'], [2, 4])
        self.assertEqual(stable['dropped'], {'root': 1})
        self.assertEqual(rec.visibility('root'), 'BOUNDED')
        self.assertTrue(verify_trace(stable)['valid'])

    def test_counter_omission_is_not_cap_overflow(self):
        rec = Recorder('run', 'case', cap=0, mode='counters')
        rec.emit('root', 'PRUNE', 'SEARCH_LIMIT', count=3)
        rec.mark_limit('root')
        rec.finish_stage('root')
        receipt = rec.receipt()
        self.assertEqual(receipt['dropped'], {})
        self.assertEqual(receipt['omitted'], {'root': 1})
        self.assertEqual(receipt['items'], {'root': 3})
        self.assertEqual(rec.visibility('root'), 'BOUNDED')
        self.assertTrue(verify_trace(receipt)['valid'])

    def test_receipt_integrity_check_detects_context_tampering(self):
        rec = Recorder('run', 'case', context=RunContext(digest('input'), 'r-v1', {}, {}))
        snapshot = rec.receipt()
        snapshot['context']['turn'] = 1
        with self.assertRaisesRegex(ValueError, 'context SHA-256 mismatch'):
            verify_trace(snapshot)

    def test_off_remains_empty(self):
        rec = Recorder('run', 'case', mode='off')
        rec.emit('root', 'PRUNE', 'LIMIT')
        rec.mark_limit('root')
        rec.finish_stage('root')
        self.assertEqual(rec.visibility('root'), 'UNOBSERVED_OR_OPEN')
        self.assertTrue(verify_trace(rec.receipt())['valid'])


class CrossDomainTests(unittest.TestCase):
    def test_joint_restoration_does_not_name_a_unique_cause(self):
        results = main()
        self.assertEqual(results['reasoning_intervention']['status'], 'TARGET_RESCUED')
        self.assertEqual(results['reasoning']['primary_cause'], 'UNLOCALIZED')
        self.assertEqual(results['reasoning']['supported_causes'], ['REASON.PREMISE'])
        self.assertEqual(results['shapley'], {'address': 0.5, 'stock': 0.5})
        self.assertEqual(len(results['kva']['cells']), 4)
        self.assertTrue(all(x['outcome_matches_full'] for x in results['capture_modes'].values()))

    def test_action_does_not_modify_initial_snapshot_or_bypass_denial(self):
        results = main()
        self.assertEqual(BEFORE, (('shelf-a', 3), ('shelf-b', 2)))
        self.assertEqual(results['action_intervention']['status'], 'TARGET_RESCUED')
        self.assertEqual(results['permission_control'], {'correct_denial': True, 'failure_frontier': []})

    def test_kva_refuses_incomplete_and_unrestorable_factorial(self):
        factors = ('address', 'stock')
        repeats = [reasoning_run(f)[0] for f in ((), ('address',), ('stock',), factors)]
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            kva_export(repeats[:-1], factors, restored=reasoning_run()[0])
        with self.assertRaisesRegex(ValueError, 'restore'):
            bad_restore = replace(repeats[-1], factors=(), receipt_ref='bad-restore')
            kva_export(repeats, factors, restored=bad_restore)

    def test_conflicting_evidence_keeps_cause_unconfirmed(self):
        reference = Observation('binding', State.FAIL, 'MISSING', 'controlled', ('ev1',))
        b = action_run()[0]
        t = action_run(('stock',))[0]
        assessment = assess(b, t, action_run(attempt='restore')[0])
        diagnosis = evaluate(Pipeline([Stage('binding')]), [reference], [
            Hypothesis('F07', 'candidate', ('ev1',), ('ev2',), assessment),
        ])
        self.assertEqual(diagnosis['supported_causes'], [])
        self.assertEqual(diagnosis['primary_cause'], 'UNLOCALIZED')
        self.assertEqual(diagnosis['hypotheses'][0]['evidence_grade'], 'CONFLICTING_EVIDENCE')

    def test_unknown_is_separate_from_failed_in_census(self):
        template = {'cohort': 'test', 'arm': 'b', 'metric': 'proof', 'unit': 'request',
                    'split': 'test', 'case_id': 'a', 'turn': 0, 'stage': 'EMPTY'}
        series = [dict(template, target_pass=None), dict(template, case_id='b', target_pass=False)]
        group = summarize(iter(series))['groups'][0]
        self.assertEqual(group['N'], 2)
        self.assertEqual(group['eligible'], 1)
        self.assertEqual(group['failure_denominator'], 1)

    def test_ebp_distinguishes_absence_and_collision(self):
        conditions = dict(stage='root', observed=True, local_reference=True, refs=('ev1',))
        missing = ebp_route(**conditions, complete=True, correct_path_observed=False)
        bounded = ebp_route(**conditions, complete=False, correct_path_observed=False)
        collision = ebp_route(**conditions, complete=True, correct_path_observed=True, collision=True)
        self.assertEqual(missing['destination'], 'TEACH_CANDIDATE_OR_CONTRACT')
        self.assertEqual(bounded['destination'], 'DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE')
        self.assertEqual(collision['destination'], 'REVIEW_FEATURE_REPRESENTATION')
