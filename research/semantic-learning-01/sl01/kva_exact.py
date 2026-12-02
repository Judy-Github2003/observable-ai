"""Exact attribution for small sets of knowledge or mechanism switches."""
from itertools import combinations
from math import factorial


def subsets(players):
    players = tuple(sorted(players))
    return tuple(frozenset(s) for n in range(len(players)+1) for s in combinations(players,n))


def attribute(players, utility):
    players=tuple(players); U=frozenset(players); n=len(U)
    if len(players)!=n or not n or set(utility)!=set(subsets(U)):
        raise ValueError('Require one measured utility for each coalition of unique players')
    phi={i:sum(factorial(len(s))*factorial(n-len(s)-1)/factorial(n)*(utility[s|{i}]-utility[s]) for s in subsets(U-{i})) for i in players}
    loo={i:utility[U]-utility[U-{i}] for i in players}
    alone={i:utility[frozenset({i})]-utility[frozenset()] for i in players}
    interaction={f'{i} × {j}':sum(factorial(len(s))*factorial(n-len(s)-2)/factorial(n-1)*(utility[s|{i,j}]-utility[s|{i}]-utility[s|{j}]+utility[s]) for s in subsets(U-{i,j})) for i,j in combinations(players,2)}
    total=utility[U]-utility[frozenset()]
    assert abs(sum(phi.values())-total)<1e-8
    return dict(empty=utility[frozenset()],full=utility[U],gain=total,shapley=phi,leave_one_out=loo,standalone=alone,interaction=interaction)


def self_test():
    players=('A','B','C','D','E')
    v={s:10+20*bool(s&{'A','B'})+30*({'C','D'}<=s)-8*('E' in s) for s in subsets(players)}
    r=attribute(players,v)
    assert all(abs(r['shapley'][k]-v)<1e-8 for k,v in {'A':10,'B':10,'C':15,'D':15,'E':-8}.items())
    assert r['leave_one_out']['A']==0 and r['leave_one_out']['B']==0
    assert abs(r['interaction']['A × B']+20)<1e-8 and abs(r['interaction']['C × D']-30)<1e-8
    return r

if __name__=='__main__':
    import json
    print(json.dumps(self_test(),ensure_ascii=False,indent=2))
