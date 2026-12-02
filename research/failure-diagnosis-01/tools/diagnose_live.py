"""Codex, 2026-12-02. Scope-aware offline local-stage census over actual FDA capture."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fda.semantic import root_diagnosis, feature_collision
from tools.run_live import dump, file_hash, records


def local_refs(graph, path=()):
    if not isinstance(graph,dict):
        return
    if graph.get('predicate'):
        yield path, graph['predicate'], {role: value if isinstance(value,str) else value.get('name')
              for role,value in graph.get('roles',{}).items() if isinstance(value,(str,dict))}
    for i, arg in enumerate(graph.get('args', ())):
        yield from local_refs(arg, (*path,'args',i))
    for role, value in graph.get('roles',{}).items():
        yield from local_refs(value, (*path,'roles',role))


def index_capture(row):
    by_stage = defaultdict(list)
    for event in row['recorder']['events']:
        detail = row['private_detail'][event['event_id']]
        by_stage[event['stage']].append((event['code'],detail))
    return by_stage


def name_of(choice):
    graph=choice.get('graph',choice)
    return graph.get('name') if isinstance(graph,dict) else None


def offline_local(ref, captured, turn):
    stages=index_capture(captured)
    catalog=[detail for code,detail in stages['predicate'] if code=='ANCHOR_SCAN' and detail['turn']==turn]
    anchors=defaultdict(set)
    for detail in catalog:
        for item in detail['data']:
            anchors[item['frame']].add((detail['parse'], *item['span']))
    refs=list(local_refs(ref))
    expected=Counter(p for _,p,_ in refs)
    layouts=[detail['data'] for code,detail in stages['argument']
             if code=='BEFORE_CONSTRAINT_FILTER' and detail['turn']==turn]
    filtered=[detail['data'] for code,detail in stages['constraints']
              if code=='AFTER_CONSTRAINT_FILTER' and detail['turn']==turn]
    bindings=[detail['data'] for code,detail in stages['binding']
              if code=='ROLE_ASSIGNMENTS' and detail['turn']==turn]
    units=[]
    for path,frame,roles in refs:
        pre=[d for d in layouts if d['predicate']==frame]
        post=[d for d in filtered if d['predicate']==frame]
        bound=[d for d in bindings if d['predicate']==frame]
        names={r:v for r,v in roles.items() if v}
        def seen(domain,role,value):
            return any(name_of(choice)==value for d in domain for choice in d['domains'].get(role,()))
        units.append({'path':path,'expected_frame':frame,'anchor_positions':sorted(anchors[frame]),
                      'pre_layouts':len(pre),'post_layouts':len(post),'binding_records':len(bound),
                      'value_projections':{role:{'pre_hit':seen(pre,role,value),'post_hit':seen(post,role,value),
                        'bound_hit':any(name_of(group[role])==value for d in bound for group in d['bindings']
                                        if role in group)} for role,value in names.items()},
                      'one_observed_assignment_contains_all_overt_values':bool(names) and any(
                        all(role in group and name_of(group[role])==value for role,value in names.items())
                        for d in bound for group in d['bindings'])})
    return {'expected_predicate_count':sum(expected.values()),'observed_anchor_scan_calls':len(catalog),
            'all_expected_predicate_ids_observed':bool(expected) and all(anchors[p] for p in expected),
            'all_expected_multiplicities_observed':bool(expected) and all(len(anchors[p])>=n for p,n in expected.items()),
            'some_expected_predicate_id_observed':any(anchors[p] for p in expected),
            'expected_predicates_with_observed_layout':sum(bool(u['pre_layouts']) for u in units),
            'joins_observed':sum(detail['turn']==turn for _,detail in stages['composition']),
            'rejected_validations_observed':sum(code=='REJECTED' and detail['turn']==turn
                                                 for code,detail in stages['validation']),
            'dropped_events':captured['recorder']['dropped'],'limits':captured['recorder']['limits'],
            'units':units,'limitation':'Positive matches anywhere in the observed analyzed spans. No gold span inferred from names.'}


def freeze_historical(standards):
    ref=standards['reference']
    return ref.get('turns',[ref])


def choose_compare(research, historical):
    legacy=research/'semantic-conversion-01'/'benchmark'
    sys.path.insert(0,str(legacy))
    from score import full, normalize_operator
    if historical:
        return full
    def strict(ref,pred):
        if not isinstance(ref,dict) or not isinstance(pred,dict):
            return False
        if 'operator' in ref:
            args=pred.get('args',())
            return (normalize_operator(ref['operator'])==normalize_operator(pred.get('operator'))
                    and len(ref['args'])==len(args)
                    and all(strict(a,b) for a,b in zip(ref['args'],args)))
        return full(ref,pred) if 'predicate' in ref else ref.get('name')==pred.get('name') and 'name' in ref
    return strict


def view(turn):
    return {**turn,'retained':[r['graph'] for r in turn['retained']],
            'accepted':bool((turn['decision'] or {}).get('accepted')),
            'search_limited':bool((turn['decision'] or {}).get('search_limited'))}


def historical_changes(fresh, historical):
    counts=Counter()
    for new,old in zip(fresh,historical,strict=True):
        current=view(new)
        counts['turns']+=1
        for key in ('status','top1','graph','answer','state','retained','generated','accepted','search_limited'):
            counts[key+'_different']+=current.get(key)!=old.get(key)
        counts['score_different']+=bool(new['retained'] and new['retained'][0]['score']!=old.get('result_score'))
        counts['margin_different']+=(new['decision'] or {}).get('margin')!=old.get('margin')
        counts['query_trace_different']+=(new['memory'] or {}).get('question')!=old.get('trace',{}).get('memory',{}).get('question')
    return counts


def classify(scope, root, loc):
    if scope=='structure_only':
        return 'STRUCTURE_ONLY_KEEP_PRIOR_METRIC'
    if root['correct_root_observed'] or root['correct_retained']:
        return root['stage']
    if not loc['observed_anchor_scan_calls']:
        return 'ANCHOR_STAGE_UNOBSERVED'
    if not loc['expected_predicate_count']:
        return 'NO_PREDICATE_OBLIGATION'
    if not loc['some_expected_predicate_id_observed']:
        return 'NO_EXPECTED_FRAME_ID_IN_CAPTURED_ANCHOR_SCANS'
    if not loc['all_expected_multiplicities_observed']:
        return 'EXPECTED_FRAME_IDS_OR_MULTIPLICITIES_PARTLY_OBSERVED'
    if not loc['expected_predicates_with_observed_layout']:
        return 'PREDICATES_OBSERVED_NO_MATCHING_LAYOUT_OBSERVED'
    if any(u['one_observed_assignment_contains_all_overt_values'] for u in loc['units']):
        return 'SOME_EXPECTED_BINDINGS_OBSERVED_NO_CORRECT_ROOT'
    return 'LAYOUT_OBSERVED_NO_EXACT_OVERT_VALUE_ASSIGNMENT_OBSERVED'


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('research','replay','reference','reference-manifest','out'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--historical-answers',type=Path)
    p.add_argument('--challenge',action='store_true')
    args=p.parse_args()
    historical=args.historical_answers is not None
    receipt=json.loads((args.replay/'receipt.json').read_bytes())
    compare=choose_compare(args.research,historical)
    expected_ref=json.loads(args.reference_manifest.read_bytes())
    if args.challenge and not historical:
        raise ValueError('challenge audit requires the archived candidate predictions')
    if args.challenge:
        pinned = [r for r in expected_ref['asset_receipts']['challenge'] if r['arm']=='SL01']
        expected_reference_sha, = [r['reference_sha256'] for r in pinned]
    else:
        expected_reference_sha=(expected_ref['hashes']['references.jsonl'] if historical else
                                expected_ref['labels_sha256'])
    if file_hash(args.reference)!=expected_reference_sha:
        raise ValueError('Frozen reference mismatch')
    trace_path=args.replay/'trace.jsonl.gz'
    answer_path=args.replay/'answers.jsonl.gz'
    if file_hash(trace_path)!=receipt['capture_sha256'] or file_hash(answer_path)!=receipt['answer_sha256']:
        raise ValueError('Stopped: FDA replay hash mismatch')
    refs={row['id']:row for row in records(args.reference)}
    archived={}
    if historical:
        old_receipt=json.loads(args.historical_answers.with_suffix('.run.json').read_bytes())
        if file_hash(args.historical_answers)!=old_receipt['answer_sha256']:
            raise ValueError('Archived SL01 answers SHA differs')
        archived={r['id']:r for r in records(args.historical_answers)}
    tally=Counter()
    combined=Counter()
    groups=defaultdict(Counter)
    args.out.mkdir(parents=True,exist_ok=False)
    index=args.out/'CAUSE_EVIDENCE_LOCAL.private.jsonl'
    seen=set()
    with index.open('x',encoding='utf-8',newline='\n') as out:
        for captured, answer in zip(records(trace_path),records(answer_path),strict=True):
            ident=answer['id']
            if ident in seen or captured['recorder']['case_id']!=ident:
                raise ValueError('FDA cohort member mismatch')
            seen.add(ident)
            ref=refs[ident]
            if historical:
                combined.update(historical_changes(answer['turns'],archived[ident]['turns']))
                compare_list=[([r['graph']], 'strict' if r.get('legacy_projection',True) else 'structure_only',
                               ref.get('stratum',ref.get('group','historical')))
                              if r.get('graph') else ([],None,None) for r in freeze_historical(ref)]
            else:
                compare_list=[(ref['references'],'development',ref['split'])]
            for turn_index,(answer_turn,(graphs,scope,group)) in enumerate(zip(answer['turns'],compare_list,strict=True)):
                if not graphs:
                    tally['no_graph_reference_or_native_separate']+=1
                    continue
                scoped_turn=turn_index+1 if len(answer['turns'])>1 else 0
                loc=offline_local(graphs[0],captured,scoped_turn)
                reference_id=f'{ident}:{turn_index}'
                root=root_diagnosis(view(answer_turn),graphs,compare,record_ref=reference_id, mode=scope)
                top_candidates=answer_turn['retained']
                collision=feature_collision(top_candidates,lambda g: any(compare(ref,g) for ref in graphs),
                                            feature_key='sl01_features',offset_key='sl01_offset') if scope!='structure_only' else None
                if collision and collision['eligible'] and any(r['sl01_features'] is None or r['sl01_offset'] is None for r in top_candidates):
                    collision={**collision,'collision':None,'reason':'Missing_actual_vector_or_offset'}
                stage=classify(scope,root,loc)
                out.write(dump({'id':ident,'turn':turn_index,'source_scope':scope,'failure_frontier':stage,
                               'root':root if scope!='structure_only' else None,
                               'candidate_layer':loc,'feature_collision':collision})+'\n')
                groups[scope][stage]+=1
                groups[scope][f'{group}/{stage}']+=1
                tally[scope]+=1
                tally[f'{scope}/any_observation_cap_omitted']+=bool(loc['dropped_events'])
                if collision and collision['eligible']:
                    tally[f'{scope}/feature_collision_eligible']+=1
                    tally[f'{scope}/feature_collision_observed']+=collision['collision'] is True
                    tally[f'{scope}/feature_collision_unknown']+=collision['collision'] is None
    if seen!=set(refs):
        raise ValueError('Missing or extraneous full-scope replay cases')
    report={'mode':'challenge' if args.challenge else 'historical' if historical else 'development','cases':len(seen),'root_projection_uses_pinned_comparator':True,
            'counts':tally,'groups':groups,'comparisons_to_archived_baseline':combined,
            'capture_sha256':receipt['capture_sha256'],'private_case_index_sha256':file_hash(index),
            'notes':'Element identities anywhere in local spans; roles are value projections. Absence inside observed slice is not a verified cause.'}
    (args.out/'LOCAL_STAGE_CENSUS.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(dump({'counts':tally,'archive_pairing':combined,'principal_stages':{scope:{k:n for k,n in rows.items() if '/' not in k}
                  for scope,rows in groups.items()}}))


if __name__=='__main__':
    main()
