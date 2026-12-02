"""Budgeted permutation Shapley. Utility must come from actual replay, not gradients."""
from random import Random
from statistics import mean, stdev
from math import sqrt, isfinite
from .kva_exact import attribute, subsets


def sampled(players, utility, *, permutations=64, seed=20261202, max_replays=1024):
    players=tuple(sorted(players)); n=len(players)
    if not n or len(set(players))!=n or permutations<1 or max_replays<2: raise ValueError('bad sampling setup')
    rng=Random(seed); cache={}; deltas={p:[] for p in players}
    def get(coalition):
        k=frozenset(coalition)
        if k not in cache:
            if len(cache)>=max_replays: raise RuntimeError('REPLAY_BUDGET')
            value=utility(k)
            if not isfinite(value): raise ValueError('nonfinite utility')
            cache[k]=float(value)
        return cache[k]
    done=0
    for _ in range(permutations):
        order=list(players);rng.shuffle(order);current=set();one={}
        try:
            prev=get(current)
            for p in order:
                current.add(p);now=get(current);one[p]=now-prev;prev=now
        except RuntimeError as exc:
            if str(exc)!='REPLAY_BUDGET':raise
            break
        for p,v in one.items():deltas[p].append(v)
        done+=1
    return {'complete_permutations':done,'requested':permutations,'replays':len(cache),'seed':seed,
            'phi':{p:mean(v) if v else None for p,v in deltas.items()},
            'mc_standard_error':{p:stdev(v)/sqrt(len(v)) if len(v)>1 else None for p,v in deltas.items()},
            'coalitions':[{ 'enabled':sorted(k),'utility':v} for k,v in cache.items()]}
