"""Group-aware offline training; regenerate candidates between outer epochs.
This module consumes labelled choice domains, never a sealed benchmark.
"""
from dataclasses import dataclass
from collections import defaultdict, Counter
from random import Random
from .objectives import Choice, gradient, top
from .params import SparseAdaGrad

@dataclass(frozen=True)
class Group:
    identity: str
    cluster: str
    split: str
    stage: str
    choices: tuple[Choice,...]
    objective: str='nll'
    weight: float=1.


def check_partitions(groups):
    used={};ids=set()
    for g in groups:
        if g.identity in ids:raise ValueError('duplicate training group')
        ids.add(g.identity)
        if g.split not in {'fit','tune','calibration'}:raise ValueError('sealed or unknown partition')
        if used.setdefault(g.cluster,g.split)!=g.split:raise ValueError('cross-split cluster')


def fit_epoch(groups, state:SparseAdaGrad, *, seed=0, batch_size=32):
    check_partitions(groups)
    if batch_size<1:raise ValueError('invalid batch size')
    rows=[g for g in groups if g.split=='fit'];Random(seed).shuffle(rows)
    counts=Counter();losses=defaultdict(list); touched=set()
    for start in range(0,len(rows),batch_size):
        grads=defaultdict(float);norm=0.
        for g in rows[start:start+batch_size]:
            if not g.choices:counts['EMPTY_DOMAIN']+=1;continue
            r=gradient(g.choices,state.weights,g.objective)
            counts[r['status']]+=1
            if r['loss'] is None:continue
            losses[g.stage].append(r['loss']);norm+=g.weight
            for k,v in r['gradient'].items():grads[k]+=g.weight*v
        if norm: touched.update(k for k,_,_ in state.update({k:v/norm for k,v in grads.items()}))
    return {'counts':dict(counts),'stage_mean_loss':{k:sum(v)/len(v) for k,v in losses.items()},
            'touched_parameters':len(touched),'checkpoint':state.snapshot()['sha256']}


def evaluate(groups, weights):
    stats=defaultdict(Counter)
    for g in groups:
        c=stats[(g.split,g.stage)];c['total']+=1
        if not g.choices:c['empty']+=1;continue
        r=top(g.choices,weights)
        if any(x.gold for x in g.choices):c['oracle']+=1
        if r.gold:c['top_correct']+=1
        if r.loss is not None:c['top_loss_sum']+=r.loss
    return {f'{k[0]}:{k[1]}':dict(v) for k,v in stats.items()}
