"""Adapters for exact EBP on verified additive, acyclic AND/OR derivation spaces.
A packed collection of root graphs is NOT such a forest by itself. The
caller is responsible for interface-state factorization and independently
checking it. Use finite candidate risk when decomposition fails.
"""
from .packed import Edge, evaluate, enumerate_small
from collections import defaultdict


def checked_objective(forest,root,weights,*,certificate,objective='risk',check_small=False):
    required={'acyclic','interface_compatible','additive_score','additive_loss','derivation_measure_declared'}
    if not all(certificate.get(k) is True for k in required):
        raise ValueError('factorization is not certified; use candidate-space objective')
    result=evaluate(forest,root,weights,objective)
    if check_small:
        exact=enumerate_small(forest,root,weights,limit=4096)
        if objective=='risk':
            keys=set(result['gradient'])|set(exact['gradient'])
            err=max((abs(result['gradient'].get(k,0.)-exact['gradient'].get(k,0.)) for k in keys),default=0.)
            if err>1e-8:raise ValueError('forest/flat mismatch')
            result['enumeration_gradient_error']=err
    return result


def forest_nll(all_forest,all_root,gold_forest,gold_root,weights,*,certificate):
    # The accepted derivation forest must be a *nonduplicated subset* of all
    # derivations, checked separately by the compiler; not merely matching graph labels.
    if certificate.get('gold_subforest_subset') is not True:
        raise ValueError('uncertified reference subforest')
    a=checked_objective(all_forest,all_root,weights,certificate=certificate,objective='partition')
    g=checked_objective(gold_forest,gold_root,weights,certificate=certificate,objective='partition')
    if g['log_z']>a['log_z']+1e-9:raise ValueError('gold mass larger than domain')
    grad=defaultdict(float,a['gradient'])
    for k,v in g['gradient'].items():grad[k]-=v
    return {'loss':max(0.,a['log_z']-g['log_z']),'gradient':dict(grad),
            'all_edges':a['forward_edges'],'gold_edges':g['forward_edges']}
