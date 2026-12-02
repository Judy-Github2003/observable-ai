"""Distinguish generation, pruning, ranking, feature collisions and policy."""
from .losses import best_reference
from .params import canonical_digest


def diagnose(references, observed_layers, generated, retained, best_id, accepted):
    def good(g):
        v=best_reference(references,g,observed_layers)
        return v is not None and v['exact']
    root = None if generated is None else any(good(g) for g in generated)
    correct=[r for r in retained if good(r['graph'])]
    best=next((r for r in retained if r['id']==best_id),None)
    best_ok=bool(best and good(best['graph']))
    # Full feature+offset collision proves no strict linear separation in this domain.
    collision=[]
    if best and not best_ok:
        for row in correct:
            if row['features']==best['features'] and row.get('offset',0.)==best.get('offset',0.):
                collision.append(row['id'])
    if best_ok: reason='CORRECT_ACCEPTED' if accepted else 'CORRECT_REJECTED'
    elif correct: reason='FEATURE_COLLISION' if collision else 'RANKING_ERROR'
    elif root is True: reason='LOST_DURING_RETENTION'
    elif root is None: reason='GENERATION_UNOBSERVED'
    else: reason='REFERENCE_ROOT_NOT_OBSERVED' # not proof grammar cannot generate
    return {'reason':reason,'generated_reference_observed':root,'retained_reference':bool(correct),
            'top_correct':best_ok,'wrong_accept':bool(accepted and not best_ok),
            'collision_ids':collision,'candidate_ids':[r['id'] for r in retained]}
