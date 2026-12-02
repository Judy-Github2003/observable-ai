"""Reference: reverse-mode differentiation on an acyclic weighted AND/OR forest.
Each alternative has a local linear score and additive loss. Children are
conditionally independent given the node interface. This is a derivation model,
not a probability over deduplicated meaning graphs. Standard library only.
"""
from dataclasses import dataclass
from collections import defaultdict
from math import exp, log, fsum, isfinite
from itertools import product

@dataclass(frozen=True)
class Edge:
    id: str
    children: tuple[str, ...] = ()
    features: tuple[tuple[str,float], ...] = ()
    cost: float = 0.


def lse(xs):
    xs=tuple(xs)
    if not xs: raise ValueError('empty alternative set')
    m=max(xs)
    return m+log(fsum(exp(x-m) for x in xs))


def evaluate(forest, root, weights, objective='risk'):
    """Return log Z, expected additive loss and sparse parameter gradient.
    Each AND alternative combines child derivations by a Cartesian product.
    OR alternatives sum their masses. Shared nodes are computed once; their
    reverse adjoints accumulate once per incoming child occurrence.
    """
    if objective not in ('risk','partition'): raise ValueError('objective')
    order=[];active=set();inside={};risks={};cache={};ids=set()
    def visit(n):
        if n in active: raise ValueError('cyclic forest')
        if n in inside:return
        if n not in forest or not forest[n]:raise ValueError(f'empty or missing node {n}')
        active.add(n);rows=[]
        for e in forest[n]:
            if e.id in ids:raise ValueError('duplicate edge identity')
            ids.add(e.id)
            if not isfinite(e.cost) or e.cost<0:raise ValueError('bad local cost')
            if len(dict(e.features)) != len(e.features): raise ValueError('duplicate feature key')
            for c in e.children:visit(c)
            s=fsum(weights.get(k,0.)*v for k,v in e.features)+fsum(inside[c] for c in e.children)
            r=e.cost+fsum(risks[c] for c in e.children)
            if not isfinite(s):raise ValueError('nonfinite score')
            rows.append((e,s,r))
        z=lse(s for _,s,_ in rows)
        rows=tuple((e,exp(s-z),r) for e,s,r in rows)
        inside[n]=z;risks[n]=fsum(q*r for _,q,r in rows);cache[n]=rows
        active.remove(n);order.append(n)
    visit(root)
    a=defaultdict(float);b=defaultdict(float);grad=defaultdict(float);edge_grad={};visits=0
    if objective=='risk':b[root]=1.
    else:a[root]=1.
    for n in reversed(order):
        for e,q,r in cache[n]:
            ds=q*(a[n]+b[n]*(r-risks[n]))
            edge_grad[e.id]=ds
            for k,v in e.features:grad[k]+=ds*v
            for c in e.children:a[c]+=ds;b[c]+=b[n]*q
            visits+=1
    return {'log_z':inside[root],'risk':risks[root],'gradient':dict(grad),'edge_gradient':edge_grad,
            'nodes':len(order),'forward_edges':visits,'reverse_edges':visits}


def enumerate_small(forest,root,weights,limit=100000):
    """Slow independent control. Do not use on large forests."""
    def visit(n):
        rows=[]
        for e in forest[n]:
            for kids in product(*(visit(c) for c in e.children)):
                features=defaultdict(float)
                for k,v in e.features:features[k]+=v
                cost=e.cost
                for f,c in kids:
                    for k,v in f.items():features[k]+=v
                    cost+=c
                rows.append((dict(features),cost))
                if len(rows)>limit:raise ValueError('enumeration limit')
        return rows
    rows=visit(root);scores=[fsum(weights.get(k,0.)*v for k,v in f.items()) for f,c in rows];z=lse(scores)
    probs=[exp(s-z) for s in scores];risk=fsum(p*c for p,(_,c) in zip(probs,rows));g=defaultdict(float)
    for p,(f,c) in zip(probs,rows):
        for k,v in f.items():g[k]+=p*(c-risk)*v
    return {'derivations':len(rows),'log_z':z,'risk':risk,'gradient':dict(g)}


def choices(n):
    # A chain of distinct decisions, two alternatives each, with suffix sharing.
    d={f'n{n}':(Edge('end'),)}
    for i in range(n):
        # On even indices the correct option relies on source A, otherwise B.
        good='A' if i%2==0 else 'B';bad='B' if good=='A' else 'A';kind='lex' if i%2==0 else 'role'
        d[f'n{i}']=(Edge(f'{i}:good',(f'n{i+1}',),((good+':'+kind,1.),),0.),
                    Edge(f'{i}:bad',(f'n{i+1}',),((bad+':'+kind,1.),),1.))
    return d,'n0'


def numerical(forest,root,weights,key,objective='risk',h=1e-5):
    a=dict(weights);b=dict(weights);a[key]=a.get(key,0.)+h;b[key]=b.get(key,0.)-h
    field='risk' if objective=='risk' else 'log_z'
    return (evaluate(forest,root,a,objective)[field]-evaluate(forest,root,b,objective)[field])/(2*h)
