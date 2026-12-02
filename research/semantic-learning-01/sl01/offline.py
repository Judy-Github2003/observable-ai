"""Build supervised choice domains *after* label-free execution.
Separate roots, local role choices and span choices. Local supervision requires
an explicit matching predicate anchor/role or span and observed layers. No
fallback to arbitrary text or reference graph injection into inference.
"""
from collections import defaultdict
from .objectives import Choice
from .training import Group
from .losses import best_reference
from .params import canonical_digest


def graph_choices(rows,refs,layers):
    choices=[];seen=set()
    for r in rows:
        ident=r['id'];score=best_reference(refs,r['graph'],layers)
        if score is None:return ()
        if ident in seen:continue
        seen.add(ident)
        choices.append(Choice(ident,r['features'],r['offset'],score['loss'],score['exact']))
    return tuple(choices)


def capture_groups(case, parsed):
    """case: id,cluster,split,references,observed_layers, optional local_labels.
    Labels are evaluator-only. Local labels use explicit half-open offsets in
    parser-normalized input coordinates; never infer them from word spelling.
    """
    ident=case['id'];cluster=case['cluster'];split=case['split']
    if split not in {'fit','tune','calibration'}:raise ValueError('cannot train on sealed data')
    rows=[{'id':r['candidate_id'],'graph':r['graph'],'features':r['sl01_features'],
           'offset':r['sl01_offset']} for r in parsed.get('interpretations',())]
    choices=graph_choices(rows,case['references'],case['observed_layers'])
    result=[Group(ident+':root',cluster,split,'root',choices,objective='nll')]
    captured=parsed.get('sl01_capture',{})
    local=case.get('local_labels',[])
    seen=set();span_pools=defaultdict(dict)
    for pool in captured.get('span_pool',[]):
        if pool['span'] is not None:
            tag=(pool['route'],pool['lane'],tuple(pool['span']))
            span_pools[tag][pool['id']]=pool
    for tag,pool in span_pools.items():
        for label in local:
            if label['kind']=='span' and tuple(label['span'])==tag[2]:
                group=graph_choices(pool.values(),label['references'],label['observed_layers'])
                result.append(Group(ident+':span:'+canonical_digest(tag),cluster,split,'span',group,weight=.5));break
    for domain in captured.get('role_domains',[]):
        labels=[l for l in local if l['kind']=='role' and l['anchor']==domain['anchor'] and
                l['predicate']==domain['predicate'] and l['role']==domain['role']]
        if len(labels)!=1:continue
        label=labels[0];choices=[]
        for row in domain['choices']:
            score=best_reference(label['references'],row['graph'],label['observed_layers'])
            if score is None:choices=[];break
            ok=score['exact'] and ('span' not in label or list(row['span'] or [])==label['span'])
            choices.append(Choice(row['id'],row['features'],row['offset'],0. if ok else 1.,ok))
        signature=canonical_digest({'anchor':domain['anchor'],'role':domain['role'],
            'predicate':domain['predicate'],'choices':sorted(c.identity for c in choices)})
        if signature in seen:continue
        seen.add(signature);result.append(Group(ident+':role:'+signature,cluster,split,'role',tuple(choices),weight=.5))
    return result
