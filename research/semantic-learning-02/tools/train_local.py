"""Codex, 2026-12-02. Evaluate and fit explicitly cached local SS01 role forests."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import json
import math
import sys

from run_research import read_records, checksum, write_line
from sl02.local_training import LocalChoice, nll
from sl02.runtime import connect_fda


def projection_match(expected,actual,fold,normalize_operator):
    if not isinstance(actual,dict):
        return False
    if isinstance(expected,str):
        return fold(expected)==fold(actual.get('name',''))
    if not isinstance(expected,dict):
        return False
    if 'operator' in expected:
        found=actual.get('args',())
        wanted=expected.get('args',())
        return normalize_operator(expected['operator'])==normalize_operator(actual.get('operator')) and len(found)==len(wanted) and all(
            projection_match(x,y,fold,normalize_operator) for x,y in zip(wanted,found))
    if 'predicate' in expected:
        if expected['predicate']!=actual.get('predicate'):
            return False
        target=expected.get('roles',{})
        if expected['predicate']=='see' and 'agent' in target:
            target={('experiencer' if k=='agent' else k):v for k,v in target.items()}
        observed=actual.get('roles',{})
        return target.keys()==observed.keys() and all(projection_match(v,observed[k],fold,normalize_operator) for k,v in target.items())
    if 'name' not in expected or fold(expected['name'])!=fold(actual.get('name','')):
        return False
    for key in ('modifiers','quantity','type','sense','determiner'):
        if key in expected and expected[key]!=actual.get(key):
            return False
    return all(projection_match(expected[key],actual.get(key),fold,normalize_operator)
               for key in ('owner','attributed_to') if key in expected)


def event_refs(graph):
    if not isinstance(graph,dict):
        return
    if graph.get('predicate'):
        yield graph
    for part in (*graph.get('args',()),*graph.get('roles',{}).values()):
        yield from event_refs(part)


def choices_for_events(data, reference, fold, normal):
    events=tuple(event_refs(reference))
    identity_groups=defaultdict(list)
    for event in events:
        identity_groups[event['predicate']].append(event)
    domain=defaultdict(dict)
    for item in data.get('local',()):
        if item['event']!='sl02_event':
            continue
        row=item['data']
        own=identity_groups[row['frame']]
        if len(own)!=1 or row['graph'].get('kind')!='event':
            continue
        graph_id=row['id']+':'+row['layout']
        domain[(row['frame'],tuple(row['anchor']),tuple(item['span']))][graph_id]=LocalChoice(
              graph_id,row['features'],projection_match(own[0],row['graph'],fold,normal),row['offset'])
    return domain


def role_forests(data, label):
    """Use official native spans or single-predicate graph-value projections."""
    from sl01.role_forest import compile_role_forest,UnfactorableRoleForest
    layouts=[event['data'] for event in data.get('local',()) if event['event']=='constraints' and event['code']=='AFTER_CONSTRAINT_FILTER']
    references=label.get('local_labels',())
    targets=defaultdict(dict)
    if references:
        for ref in references:
            if ref.get('kind')=='role':
                key=(ref['predicate'],tuple(ref['anchor']))
                targets[key][ref['role']]=(ref['references'][0].get('name'),tuple(ref['span']))
    elif len(label.get('references',()))==1:
        expected=label['references'][0]
        events=tuple(event_refs(expected))
        for graph in events:
            frame=graph['predicate']
            available={tuple(d['anchor']) for d in layouts if d['predicate']==frame}
            if len(available)!=1 or sum(g['predicate']==frame for g in events)!=1:
                continue
            anchor,=available
            for role,value in graph['roles'].items():
                if frame=='see' and role=='agent':
                    role='experiencer'
                if isinstance(value,str):
                    targets[frame,anchor][role]=(value,None)
    inv=set()
    for row in layouts:
        target=targets.get((row['predicate'],tuple(row['anchor'])))
        if not target:
            continue
        discriminator=(row['predicate'],tuple(row['anchor']),row['construction'],tuple(
               (role,tuple(x['id'] for x in rows)) for role,rows in row['domains'].items()))
        if discriminator in inv:
            continue
        inv.add(discriminator)
        updated={}
        for role,(name,span) in target.items():
            if role not in row['domains']:
                continue
            updated[role]={x['id'] for x in row['domains'][role] if x['graph'].get('name')==name
                           and (span is None or tuple(x['span'] or ())==span)}
        if not updated:
            continue
        if not all(updated.values()):
            yield 'NO_REFERENCE_ASSIGNMENT',None
            continue
        try:
            yield 'OK',compile_role_forest(row['domains'],predicate=row['predicate'],
                 construction=row['construction'],anchor=row['anchor'],labels=updated,max_states=2500,max_edges=8000)
        except UnfactorableRoleForest:
            yield 'UNFACTORABLE',None


def process(args):
    frozen=connect_fda(args.fda)
    from adapters.live import frozen_imports
    frozen_imports(frozen/'research')
    sys.path.insert(0,str(frozen/'research/semantic-conversion-01/benchmark'))
    from score import normalize_operator
    from freeze import fold
    from sl01.params import SparseAdaGrad,canonical_digest
    from sl01.objectives import dot
    from fda.core import digest
    base=json.loads((frozen/'checkpoint.json').read_bytes())['weights']
    previous=json.loads(args.previous.read_bytes()) if args.previous else {}
    checkpoint=previous.get('optimizers',{})
    state={section:SparseAdaGrad.restore(checkpoint[section]) if section in checkpoint else
           SparseAdaGrad(lr=args.rate,l2=.04,bound=args.bound) for section in ('events','roles','root')}
    active=set(args.stage.split(',')) if args.stage else set()
    if active-set(state):
        raise ValueError('Unrecognized optimization stage')
    labels={row['id']:row for row in read_records(args.labels)}
    summaries=defaultdict(Counter)
    totals={stage:defaultdict(float) for stage in state}
    grad_cases=Counter()
    memberships=set()
    traces=[]
    case_path=args.output.with_suffix('.private-cases.jsonl')
    with case_path.open('x',encoding='utf8',newline='\n') as out:
        for path in sorted(args.predictions):
            receipt=json.loads(path.with_name(path.name+'.receipt.json').read_bytes())
            if checksum(path)!=receipt['prediction_sha256']:
                raise ValueError('Replay receipt mismatch')
            traces.append({k:receipt[k] for k in ('run','cases','prediction_sha256','input_sha256','parameters_file_sha256')})
            for row in read_records(path):
                ident=row['id']
                if ident in memberships:
                    raise ValueError('Duplicate replay member')
                memberships.add(ident)
                label=labels[ident]
                reference=label.get('references',())
                split=label['split']
                stats=summaries[split+'/'+label.get('development_origin','other')]
                stats['cases']+=1
                scope=Counter()
                data=row.get('training',{})
                if not data:
                    raise ValueError('No actual training trace')
                scope['bounded_capture']=bool(data.get('parents'))
                turn,=row['turns']
                targets=lambda graph: any(projection_match(ref,graph,fold,normalize_operator) for ref in reference)
                if reference:
                    scope['correct_generated']=any(targets(g) for g in turn['generated'] or ())
                    scope['correct_retained']=any(targets(g) for g in turn['retained'])
                    scope['correct_top1']=targets(turn['top1'])
                    scope['correct_accepted']=bool(turn['decision']['accepted'] and targets(turn['graph']))
                    scope['wrong_accepted']=bool(turn['decision']['accepted'] and not targets(turn['graph']))
                def evaluate(section,result):
                    code=result['status']
                    scope[f'{section}/{code}']+=1
                    if code=='OK':
                        scope[section+'/loss_sum']+=result['loss']
                        if split=='fit' and section in active:
                            for key,g in result['gradient'].items():
                                if section=='root' and not key.startswith('["stage","root",'):
                                    continue  # isolate final scoring as a control arm
                                totals[section][key]+=g
                            grad_cases[section]+=bool(any(abs(g)>1e-12 for key,g in result['gradient'].items()
                                if section!='root' or key.startswith('["stage","root",')))
                if reference:
                    for group in choices_for_events(data,reference[0],fold,normalize_operator).values():
                        evaluate('events',nll(list(group.values()),state['events'].weights))
                    ranked=[]
                    for r in data['ranked'][0]:
                        features=r['sl01_features'] or {}
                        if r['sl01_offset'] is None:
                            continue
                        offset=r['sl01_offset']+dot(features,base)
                        ranked.append(LocalChoice(r['candidate_id'],features,targets(r['graph']),offset))
                    if ranked:
                        evaluate('root',nll(ranked,{**state['root'].weights,**state['roles'].weights}))
                for status,forest in role_forests(data,label):
                    if forest:
                        scope['roles/forest_nodes']+=len(forest.forest)
                        evaluate('roles',forest.evaluate_nll({**base,**{k:base.get(k,0)+v for k,v in state['roles'].weights.items()}}))
                    else:
                        scope['roles/'+status]+=1
                stats.update(scope)
                write_line(out,{'id':ident,'split':split,'score':scope,'candidate_sha256':digest(turn['retained']),
                    'root_identity_sha256':digest(turn['top1']),'generated_sha256':digest(turn['generated'])})
    if memberships!=labels.keys():
        raise ValueError('Incomplete replay corpus')
    deltas={}
    for section in active:
        grads=totals[section]
        if grad_cases[section]:
            norm=max(1,math.sqrt(grad_cases[section]))
            deltas[section]=len(state[section].update({k:g/norm for k,g in grads.items()}))
    snapshots={key:optimizer.snapshot() for key,optimizer in state.items()}
    report={'cases':len(memberships),'round':args.round,'stages':sorted(active),'by_split':summaries,
            'cases_with_gradient':grad_cases,'changed_parameters':deltas,'replays':traces,'labels_sha256':checksum(args.labels),
            'private_case_summary_sha256':checksum(case_path), 'optimizers':snapshots,
            'event_weights':state['events'].weights, 'role_weights':{k:base.get(k,0)+v for k,v in state['roles'].weights.items()},
            'root_weights':{k:base.get(k,0)+v for k,v in state['root'].weights.items()},
            'gradient_scope':'exact finite candidate event/root NLL; proven role assignment subforest; hard pruning measured by prior raw-text replay'}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:report[k] for k in ('cases','round','cases_with_gradient','changed_parameters','by_split')},ensure_ascii=False))


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('fda','labels','output','previous'):
        p.add_argument('--'+name,type=Path,required=name!='previous')
    p.add_argument('--predictions',type=Path,nargs='+',required=True)
    p.add_argument('--round',type=int,required=True)
    p.add_argument('--stage',default='events,roles,root')
    p.add_argument('--rate',type=float,default=.16)
    p.add_argument('--bound',type=float,default=1.15)
    process(p.parse_args())


if __name__=='__main__':
    main()
