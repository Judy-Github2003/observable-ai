"""Exact sparse gradients on a *fixed* finite candidate domain, not on top-K search."""
from dataclasses import dataclass
from collections import defaultdict
from math import exp, log, fsum, isfinite

@dataclass(frozen=True)
class Choice:
    identity: str
    features: dict[str, float]
    offset: float = 0.0
    loss: float | None = None
    gold: bool | None = None


def dot(features, weights):
    return fsum(value * weights.get(key, 0.0) for key, value in features.items())


def distribution(rows, weights):
    if not rows or len({r.identity for r in rows}) != len(rows):
        raise ValueError('empty or duplicate choice domain')
    scores = [r.offset + dot(r.features, weights) for r in rows]
    if not all(isfinite(s) for s in scores):
        raise ValueError('nonfinite score')
    peak = max(scores)
    mass = [exp(s - peak) for s in scores]
    denom = fsum(mass)
    return scores, [v / denom for v in mass], peak + log(denom)


def gradient(rows, weights, objective='risk'):
    """Risk gradient Cov(loss, f); multi-reference NLL gradient E[f]-E_gold[f].

    All choices need comparable loss/reference labels. Missing labels are not
    negative labels. No positive candidate => no gold NLL gradient; diagnose.
    Probabilities normalize within the declared candidate domain only.
    """
    scores, probs, z = distribution(rows, weights)
    g = defaultdict(float)
    if objective == 'risk':
        if any(r.loss is None or not isfinite(r.loss) or r.loss < 0 for r in rows):
            raise ValueError('risk needs explicit finite nonnegative costs')
        value = fsum(p * r.loss for p, r in zip(probs, rows))
        adj = [p * (r.loss - value) for p, r in zip(probs, rows)]
    elif objective == 'nll':
        if any(r.gold is None for r in rows):
            raise ValueError('NLL needs fully comparable reference labels')
        good = [r for r in rows if r.gold]
        if not good:
            return {'loss': None, 'gradient': {}, 'status': 'NO_GOLD_IN_DOMAIN'}
        _, gp, gz = distribution(good, weights)
        by_id = dict(zip((r.identity for r in good), gp))
        adj = [p - by_id.get(r.identity, 0.) for p, r in zip(probs, rows)]
        value = max(0., z - gz)
    else:
        raise ValueError('unknown objective')
    for r, a in zip(rows, adj):
        for key, v in r.features.items():
            g[key] += a * v
    return {'loss': value, 'gradient': dict(g), 'status': 'OK',
            'domain_size': len(rows), 'scores': scores}


def top(rows, weights):
    return min(rows, key=lambda r: (-(r.offset + dot(r.features, weights)), r.identity)) if rows else None
