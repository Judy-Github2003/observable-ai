"""Reference-only scoring. This module is never called inside student parsing."""
from collections import Counter
from math import fsum
import json

DEFAULT={'scope':3.,'predicate':2.,'role':1.,'value':2.,'type':1.,'sense':2.}

def atoms(g,path=()):
    """An explicit path-sensitive projection, NOT full semantic equivalence.
    Missing labels in a reference must be masked at the task/layer level.
    """
    out=set()
    if not isinstance(g,dict): return out
    if 'operator' in g:
        out.add(('scope',path,g['operator']))
        for i,c in enumerate(g.get('args',())): out |= atoms(c,path+('args',i))
    elif 'predicate' in g:
        out.add(('predicate',path,g['predicate']))
        for role,c in g.get('roles',{}).items():
            p=path+('roles',role);out.add(('role',p,role))
            if isinstance(c,str): out.add(('value',p,c))
            else: out |= atoms(c,p)
    else:
        if 'name' in g: out.add(('value',path,g['name']))
        if 'type' in g: out.add(('type',path,g['type']))
        if 'sense' in g: out.add(('sense',path,g['sense']))
    return out


def compare(reference,predicted, observed_layers=('scope','predicate','role','value'), scales=DEFAULT):
    layers=frozenset(observed_layers)
    if not layers or not layers <= scales.keys(): raise ValueError('invalid supervision mask')
    want={a for a in atoms(reference) if a[0] in layers}
    have={a for a in atoms(predicted) if a[0] in layers}
    if not want: return None  # not a labelled negative example
    missing=Counter(a[0] for a in want-have); extra=Counter(a[0] for a in have-want)
    # symmetric difference / sum sizes; penalize both omission and commission.
    denom=fsum(scales[a[0]] for a in want)+fsum(scales[a[0]] for a in have)
    value=fsum(scales[k]*(missing[k]+extra[k]) for k in layers)/denom
    return {'loss':value,'exact':want==have,'missing':dict(missing),'extra':dict(extra),
            'layers':sorted(layers),'projection':'SL01:directional-path-v1'}


def best_reference(refs,predicted,observed_layers):
    rows=[compare(r,predicted,observed_layers) for r in refs]
    rows=[r for r in rows if r is not None]
    return min(rows,key=lambda r:r['loss']) if rows else None
