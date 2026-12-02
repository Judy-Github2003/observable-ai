"""Versioned, offline handoffs to causal attribution and explicit learning."""
# Codex, 2026-12-02: export measured KVA cells and evidence-scoped EBP routing.
from .interventions import assess, coalition_values


def kva_export(replays, factors, *, restored, sham=None, value='loss'):
    """Return a JSON-serializable, restore-checked complete factorial table.

    The evaluator must run every replay in the same frozen context with
    explicitly recorded factor changes before calling this function.
    """
    replays = tuple(replays)
    factors = tuple(sorted(factors))
    if not factors or len(set(factors)) != len(factors):
        raise ValueError('expected distinct KVA factors')
    if value not in {'loss', 'target_pass'}:
        raise ValueError('KVA value must be loss or target_pass')
    scores = coalition_values(replays, factors, value=value)
    arms = {row.factors: row for row in replays}
    baseline = arms[()]
    pairing = assess(baseline, arms[factors], restored, sham=sham)
    if 'evidence_grade' not in pairing:
        raise ValueError(f'factorial restore control failed: {pairing["status"]}')
    return {
        'schema_version': 'fda.kva.v1', 'privacy': 'LOCAL_ONLY',
        'method': 'EXACT_MEASURED_FACTORIAL', 'value': value,
        'case_id': baseline.case_id, 'invariant_sha256': baseline.invariant_hash,
        'factors': list(factors), 'restored_ref': restored.receipt_ref,
        'sham_ref': sham.receipt_ref if sham else None,
        'cells': [
            {'factors': list(keys), 'value': scores[frozenset(keys)],
             'target_pass': row.target_pass, 'loss': row.loss,
             'outcome_sha256': row.outcome_hash, 'receipt_ref': row.receipt_ref}
            for keys, row in sorted(arms.items())
        ],
    }


def ebp_route(*, stage, observed, correct_path_observed, complete, local_reference,
              differentiable=None, collision=None, refs=()):
    """Return a hypothesis for a human/teacher; no automatic weight updates."""
    refs = tuple(refs)
    boolean_values = (observed, correct_path_observed, complete, local_reference, differentiable, collision)
    if (not stage or any(x is not None and type(x) is not bool for x in boolean_values)
            or not all(isinstance(ref, str) and ref for ref in refs)):
        raise ValueError('invalid EBP evidence')
    if observed is not True or not refs or correct_path_observed is None:
        destination = 'OBSERVE_STAGE'
    elif correct_path_observed is False:
        destination = ('TEACH_CANDIDATE_OR_CONTRACT'
                       if complete is True and local_reference is True else
                       'DIAGNOSE_SEARCH_OR_GET_LOCAL_REFERENCE')
    elif collision is True:
        destination = 'REVIEW_FEATURE_REPRESENTATION'
    elif local_reference is True and differentiable is True:
        destination = 'REVIEW_LOCAL_SUPERVISION'
    else:
        destination = 'VERIFY_REFERENCE_AND_SCORE_PATH'
    return {'schema_version': 'fda.ebp.v1', 'privacy': 'LOCAL_ONLY',
            'stage': stage, 'destination': destination, 'evidence_refs': list(refs)}
