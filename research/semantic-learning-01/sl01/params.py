"""Stable, sparse, versioned parameters; semantic content remains immutable."""
from dataclasses import dataclass, field
from math import sqrt, isfinite
from hashlib import sha256
from functools import lru_cache
import json


@lru_cache(maxsize=65536)
def key(*parts):
    if any(not isinstance(p, str) or not p for p in parts):
        raise ValueError('parameter components must be nonempty strings')
    return json.dumps(parts, ensure_ascii=False, separators=(',', ':'))


def canonical_digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode()).hexdigest()

@dataclass
class SparseAdaGrad:
    weights: dict = field(default_factory=dict)
    squared: dict = field(default_factory=dict)
    prior: dict = field(default_factory=dict)
    step: int = 0
    lr: float = .08
    l2: float = .02
    bound: float = 2.
    frozen: frozenset = frozenset()

    def __post_init__(self):
        self.weights = dict(self.weights); self.squared = dict(self.squared); self.prior = dict(self.prior)
        if not (isfinite(self.lr) and self.lr > 0 and isfinite(self.l2) and self.l2 >= 0 and isfinite(self.bound) and self.bound > 0):
            raise ValueError('invalid optimization parameters')
        if any(not isfinite(v) for table in (self.weights,self.squared,self.prior) for v in table.values()) or any(v < 0 for v in self.squared.values()):
            raise ValueError('invalid checkpoint')

    def update(self, gradient):
        """Only visited parameters update. L2 applied to touched parameters.
        This is sparse regularization, not a claim of exact dense L2 descent.
        """
        touched = []
        for k, v in sorted(gradient.items()):
            if k in self.frozen: continue
            if not isfinite(v): raise ValueError('nonfinite gradient')
            old = self.weights.get(k, 0.); prior = self.prior.get(k, 0.)
            g = v + self.l2 * (old - prior)
            if abs(g) < 1e-15: continue
            acc = self.squared.get(k, 0.) + g*g
            new = min(prior + self.bound, max(prior - self.bound, old-self.lr*g/sqrt(acc+1e-8)))
            self.squared[k] = acc; self.weights[k] = new
            touched.append((k, old, new))
        self.step += 1
        return touched

    def snapshot(self):
        out = {'version':'SL01:weights:v1', 'weights':self.weights.copy(), 'squared':self.squared.copy(),
               'prior':self.prior.copy(),'step':self.step,'lr':self.lr,'l2':self.l2,
               'bound':self.bound,'frozen':sorted(self.frozen)}
        return {**out,'sha256':canonical_digest(out)}

    @classmethod
    def restore(cls, record):
        data = dict(record); digest = data.pop('sha256')
        if canonical_digest(data) != digest or data.pop('version') != 'SL01:weights:v1':
            raise ValueError('checkpoint integrity/version mismatch')
        data['frozen'] = frozenset(data['frozen'])
        return cls(**data)
