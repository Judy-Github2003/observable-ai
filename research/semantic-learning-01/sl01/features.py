"""Observed structure and type factors; no sentence/answer-ID memorization.
Keys encode task/family. Source identity is accepted only from verified mappings.
No global ARG0->agent or broad word-form->sense equivalence.
"""
from collections import defaultdict
from .params import key


def put(table, k, v):
    if v:
        table[k] += float(v)


def factor(table, stage, task, family, feature, value, *, source=None, contract=None,
           local_allowed=frozenset()):
    """Hierarchical parameter sharing. Local offsets default OFF.
    A source feature is not source reliability; it is task-specific support.
    """
    put(table,key('shared',task,feature),value)
    put(table,key('stage',stage,task,feature),value)
    put(table,key('family',task,family,feature),value)
    if source:
        put(table,key('source-task',source,task,feature),value)
    if contract and contract in local_allowed:
        put(table,key('contract',contract,task,feature),value)


def role_features(frame, role, graph, grade, lex_grade, *, stage='role', source=None):
    out = defaultdict(float)
    family = frame.key
    factor(out,stage,'role',family,'type-grade',grade,source=source)
    factor(out,stage,'lexical',family,'local-support',lex_grade,source=source)
    typ = graph.get('type') or graph.get('kind') or 'unknown'
    factor(out,stage,'role',family,f'{role.name}:{typ}',1.,source=source)
    # Generic type/unknown remain distinguishable without asserting invalidity.
    factor(out,stage,'role',family,'generic-or-unknown',float(typ in {'entity','unknown','any'}))
    return dict(out)


def graph_features(graph, frame_lookup=None, *, stage='root', role_measure=None, source_lookup=None):
    """Path-aware structural factors shared by span retention and final ranking.
    Operator parent/child position is directional. These are features, not
    claims that a particular attachment is universally correct.
    """
    out=defaultdict(float)
    def visit(node,parent='ROOT',slot='root',depth=0):
        if not isinstance(node,dict): return
        kind=node.get('kind'); op=node.get('operator'); pred=node.get('predicate')
        label=op or pred or kind or 'unknown'
        if op:
            factor(out,stage,'scope',op,f'parent={parent}/slot={slot}',1.)
            factor(out,stage,'scope',op,f'arity={len(node.get("args",()))}',1.)
            for i,c in enumerate(node.get('args',())):
                child=c.get('operator') or c.get('predicate') or c.get('kind') if isinstance(c,dict) else 'unknown'
                factor(out,stage,'scope',op,f'arg{i}={child}',1.)
                visit(c,op,str(i),depth+1)
        elif pred:
            factor(out,stage,'predicate',pred,'occurs',1.)
            frame=frame_lookup(pred) if frame_lookup else None
            for role, child in node.get('roles',{}).items():
                if not isinstance(child,dict): continue
                typ=child.get('type') or child.get('kind') or 'unknown'
                spec=next((r for r in frame.roles if r.name==role),None) if frame else None
                if spec and role_measure:
                    # Share exactly the role-type factor with the local search.
                    # Lexical grade is not recoverable here; do not invent it.
                    for k,v in role_features(frame,spec,child,role_measure(spec,child)[1],0.,stage=stage,
                                             source=source_lookup(frame,child) if source_lookup else None).items():
                        put(out,k,v)
                else:
                    factor(out,stage,'role',pred,f'{role}:{typ}',1.)
                visit(child,pred,role,depth+1)
            for r in node.get('missing_roles',()): factor(out,stage,'role',pred,f'missing:{r}',1.)
        else:
            typ=node.get('type') or 'unknown'
            factor(out,stage,'lexical',typ,'unknown',float(typ in {'entity','unknown','any'}))
        # Parent/child features distinguish different attachment paths even if counts match.
    visit(graph)
    # Additive counts preserve derivative semantics. No arbitrary confidence conversion.
    return dict(out)
