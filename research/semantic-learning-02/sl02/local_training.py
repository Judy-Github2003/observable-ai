"""Offline local supervision on independently labeled spans, not root success.
Unknown comparisons are never negative labels. A missing positive routes to FDA.
"""
from dataclasses import dataclass
from math import exp, log, fsum, isfinite
from collections import defaultdict

@dataclass(frozen=True)
class LocalChoice:
    identity: str
    features: dict[str,float]
    reference_match: bool | None
    offset: float = 0.0


def nll(rows, weights):
    if not rows or len({r.identity for r in rows})!=len(rows): return {'status':'EMPTY_OR_DUPLICATE_DOMAIN','gradient':{},'loss':None}
    if any(r.reference_match is None for r in rows): return {'status':'INCOMPARABLE_DOMAIN','gradient':{},'loss':None}
    gold=[i for i,r in enumerate(rows) if r.reference_match]
    if not gold: return {'status':'NO_GOLD_IN_DOMAIN','gradient':{},'loss':None}
    scores=[r.offset+fsum(v*weights.get(k,0.) for k,v in r.features.items()) for r in rows]
    if not all(isfinite(s) for s in scores): raise ValueError('nonfinite scores')
    def dist(ids):
        peak=max(scores[i] for i in ids); mass=[exp(scores[i]-peak) for i in ids]; total=fsum(mass)
        return peak+log(total),dict(zip(ids,(m/total for m in mass)))
    z,p=dist(range(len(rows))); zg,q=dist(gold); g=defaultdict(float)
    for i,r in enumerate(rows):
        for k,v in r.features.items(): g[k]+=(p[i]-q.get(i,0.))*v
    return {'status':'OK','loss':max(0.,z-zg),'gradient':dict(g),'domain_size':len(rows)}
