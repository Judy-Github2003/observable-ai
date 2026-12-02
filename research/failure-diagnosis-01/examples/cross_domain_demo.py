"""Run an explicit proof engine and inventory dry-run through the same FDA API."""
# Codex, 2026-12-02: replace fabricated observations with actual program outcomes.
from dataclasses import dataclass
import json

from fda.census import summarize
from fda.consumers import ebp_route, kva_export
from fda.core import Observation, Recorder, RunContext, State, digest
from fda.diagnosis import Hypothesis, evaluate
from fda.interventions import Replay, assess, coalition_values, exact_shapley
from fda.profiles import action, reasoning


@dataclass(frozen=True)
class Rule:
    id: str
    premises: tuple[str, ...]
    conclusion: str


RULES = (
    Rule('r-transfer', ('available', 'deliverable'), 'transferable'),
    Rule('r-deliver', ('verified-address',), 'deliverable'),
)
GOAL = 'transferable'


def _record(recorder, stage, kind, code, *, token=None, parents=()):
    event = recorder.emit(stage, kind, code, object_id=token,
                          parent_ids=tuple(ref for ref in parents if ref is not None))
    recorder.finish_stage(stage)
    return event


def derive(goal, facts, rules, recorder, *, required_facts):
    """Apply actual Horn rules to finite closure and return a recursive proof."""
    goal_ref = _record(recorder, 'goal', 'LOOKUP', 'GOAL_RECEIVED', token=goal)
    facts = set(facts)
    proof = {fact: {'fact': fact} for fact in facts}
    proof_refs = {
        fact: recorder.emit('premises', 'LOOKUP', 'FACT_FOUND', object_id=fact)
        for fact in sorted(facts)
    }
    premises_complete = all(fact in facts for fact in required_facts)
    premise_ref = _record(recorder, 'premises', 'VERIFY',
                          'PREMISES_PRESENT' if premises_complete else 'PREMISE_MISSING')
    changed = True
    while changed:
        changed = False
        for rule in rules:
            if rule.conclusion in proof or any(p not in proof for p in rule.premises):
                continue
            proof[rule.conclusion] = {'rule': rule.id, 'inputs': [proof[p] for p in rule.premises]}
            proof_refs[rule.conclusion] = recorder.emit(
                'rule_search', 'COMPOSE', 'RULE_FIRED', object_id=rule.id,
                parent_ids=tuple(proof_refs[p] for p in rule.premises if proof_refs[p] is not None),
            )
            changed = True
    recorder.finish_stage('rule_search')
    result = proof.get(goal)
    proof_ref = _record(recorder, 'proof', 'VERIFY',
                        'PROOF_PRESENT' if result else 'PROOF_MISSING',
                        parents=(goal_ref, proof_refs.get(goal)))
    return result, premises_complete, {'goal': goal_ref, 'premises': premise_ref, 'proof': proof_ref}


@dataclass(frozen=True)
class Transfer:
    source: str
    destination: str
    quantity: int


REQUEST = Transfer('shelf-a', 'shelf-b', 5)
BEFORE = (('shelf-a', 3), ('shelf-b', 2))


def dry_run(request, initial, allow, recorder):
    """Validate a move and apply it to a fresh local snapshot."""
    record = {}
    record['goal'] = _record(recorder, 'goal', 'LOOKUP', 'REQUEST_RECEIVED')
    if (request.source == request.destination or type(request.quantity) is not int
            or request.quantity <= 0):
        record['plan'] = _record(recorder, 'plan', 'REJECT', 'INVALID_TRANSFER')
        return {'status': 'INVALID_PLAN'}, record
    record['plan'] = _record(recorder, 'plan', 'COMPOSE', 'TRANSFER_PLAN')
    record['authorization'] = _record(recorder, 'authorization', 'VERIFY',
                                      'SCOPE_OK' if allow else 'POLICY_DENIED')
    if not allow:
        return {'status': 'DENIED'}, record
    shadow = dict(initial)
    if (request.source not in shadow or request.destination not in shadow
            or shadow[request.source] < request.quantity):
        record['preconditions'] = _record(recorder, 'preconditions', 'REJECT', 'STOCK_UNAVAILABLE')
        return {'status': 'INSUFFICIENT_STOCK'}, record
    record['preconditions'] = _record(recorder, 'preconditions', 'VERIFY', 'STOCK_AVAILABLE')
    shadow[request.source] -= request.quantity
    shadow[request.destination] += request.quantity
    record['dry_run'] = _record(recorder, 'dry_run', 'EXECUTE', 'SHADOW_UPDATED')
    if sum(shadow.values()) != sum(amount for _, amount in initial):
        raise RuntimeError('move must conserve stock')
    record['verification'] = _record(recorder, 'verification', 'VERIFY', 'QUANTITY_CONSERVED')
    return {'status': 'SIMULATED', 'shadow': shadow}, record


def _observation(stage, state, code, ref):
    return Observation(stage, state if ref else State.UNKNOWN, code, 'controlled fixture',
                       (ref,) if ref else ())


def _replay(recorder, factors, result, target, attempt):
    # Keep evaluator identity and target separate from the runtime context.
    invariant = digest({'runtime': recorder.context.invariant_hash, 'evaluator': 'controlled.demo.v1'})
    return Replay(recorder.case_id, invariant, tuple(sorted(factors)), target, float(not target),
                  digest(result), f'{recorder.run_id}:{attempt}')


def reasoning_run(factors=(), *, attempt='baseline', mode='full'):
    context = RunContext(digest({'goal': GOAL}), 'horn.demo.v1',
                         {'rules': digest([vars(rule) for rule in RULES])},
                         {'initial_fact_ids': []})
    recorder = Recorder(attempt, 'horn-1', context=context, mode=mode)
    facts = {value for tag, value in (('stock', 'available'), ('address', 'verified-address'),
                                      ('sham', 'unrelated')) if tag in factors}
    proof, premises_complete, refs = derive(
        GOAL, facts, RULES, recorder, required_facts=('available', 'verified-address'),
    )
    target = proof is not None
    observations = [
        _observation('goal', State.PASS, 'GOAL_RECEIVED', refs['goal']),
        _observation('premises', State.PASS if premises_complete else State.FAIL,
                     'REASON.PREMISE', refs['premises']),
        _observation('proof', State.PASS if target else State.FAIL, 'REASON.PROOF', refs['proof']),
    ]
    return _replay(recorder, factors, proof, target, attempt), observations, recorder.receipt()


def action_run(factors=(), *, attempt='baseline', mode='full', allow=True):
    context = RunContext(digest(vars(REQUEST)), 'inventory.demo.v1', {},
                         {'permission': allow}, session_sha256=digest(BEFORE))
    recorder = Recorder(attempt, 'move-1' if allow else 'move-denied', context=context, mode=mode)
    initial = (('shelf-a', 5), ('shelf-b', 2)) if 'stock' in factors else BEFORE
    result, refs = dry_run(REQUEST, initial, allow, recorder)
    state = State.PASS if result['status'] == 'SIMULATED' else State.FAIL
    obs = [_observation('goal', State.PASS, 'REQUEST_RECEIVED', refs['goal']),
           _observation('plan', State.PASS, 'TRANSFER_PLAN', refs['plan']),
           _observation('authorization', State.PASS if allow else State.NA,
                        'ACTION.PERMISSION', refs['authorization'])]
    if 'preconditions' in refs:
        obs.append(_observation('preconditions', state, 'ACTION.PRECONDITION', refs['preconditions']))
    exact_shadow = result.get('shadow') == {'shelf-a': initial[0][1] - REQUEST.quantity,
                                             'shelf-b': initial[1][1] + REQUEST.quantity}
    target = exact_shadow if allow else result['status'] == 'DENIED'
    return _replay(recorder, factors, result, target, attempt), obs, recorder.receipt()


def _paired(runner, factors):
    baseline, observed, trace = runner()
    treatment = runner(factors, attempt='treatment')[0]
    restored = runner(attempt='restore')[0]
    sham = runner(('sham',), attempt='sham')[0]
    return assess(baseline, treatment, restored, sham=sham), observed, trace, restored, sham


def main():
    logical, logical_obs, logical_trace, restored, sham = _paired(reasoning_run, ('stock', 'address'))
    transfer, move_obs, move_trace, _, _ = _paired(action_run, ('stock',))
    negative, denied_obs, _ = action_run(('stock',), attempt='permission-control', allow=False)
    factors = ('address', 'stock')
    pairs = ((), ('address',), ('stock',), factors)
    cells = [reasoning_run(cell, attempt='cell-' + '-'.join(cell))[0] for cell in pairs]
    reasoning_diagnosis = evaluate(reasoning(), logical_obs, [
        Hypothesis('REASON.PREMISE', 'joint prerequisites in controlled rules',
                   logical_obs[1].refs, experiment=logical),
    ])
    action_diagnosis = evaluate(action(), move_obs, [
        Hypothesis('ACTION.PRECONDITION', 'authorized dry-run stock',
                   move_obs[-1].refs, experiment=transfer),
    ])
    modes = {
        mode: {
            'outcome_matches_full': all(
                runner(mode=mode)[0].outcome_hash == runner()[0].outcome_hash
                for runner in (reasoning_run, action_run)
            ),
            'retained': sum(len(runner(mode=mode)[2]['events'])
                            for runner in (reasoning_run, action_run)),
        } for mode in ('off', 'counters', 'full')
    }
    return {
        'reasoning': reasoning_diagnosis, 'action': action_diagnosis,
        'permission_control': {'correct_denial': negative.target_pass,
                               'failure_frontier': action().frontier(denied_obs)},
        'reasoning_intervention': logical, 'action_intervention': transfer,
        'kva': kva_export(cells, factors, restored=restored, sham=sham),
        'shapley': exact_shapley(coalition_values(cells, factors), factors),
        'ebp': ebp_route(stage='premises', observed=True, correct_path_observed=False,
                         complete=True, local_reference=True, refs=logical_obs[1].refs),
        'census': summarize(
            {'cohort': name, 'arm': 'baseline', 'metric': 'functional', 'unit': 'case', 'split': 'control',
             'case_id': result['run_id'], 'turn': 0, 'stage': diagnosis['frontier'][0]['stage'],
             'target_pass': False, 'primary_cause': diagnosis['primary_cause'],
             'supported_causes': diagnosis['supported_causes']}
            for name, result, diagnosis in (
                ('horn-proof', logical_trace, reasoning_diagnosis),
                ('inventory-dry-run', move_trace, action_diagnosis),
            )
        ),
        'capture_modes': modes,
    }


if __name__ == '__main__':
    print(json.dumps(main(), ensure_ascii=True, indent=2))
