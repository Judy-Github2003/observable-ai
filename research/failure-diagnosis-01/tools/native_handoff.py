"""Codex, 2026-12-02. Controlled native-role handoff to the real typed binder.

The worker accepts one native anchor and role-span pointers per annotated frame.
It performs only a local, read-only operation. No candidate enters world state
or receives full-sentence credit from this diagnostic contract.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys
import subprocess
from shutil import which
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from adapters.live import load_engine
from fda.core import digest
from tools.run_live import dump, file_hash, records
from tools.score_native import compact_span


def values_of(graph):
    return {role:word.get('name') for role,word in graph.get('roles',{}).items()}


def run_cell(engine, source, hint, arm):
    from scvc02.engine import SPAN_TRANSLATION
    from solver01.constraints import RoleChoice
    offsets=[i for i,ch in enumerate(source) if not ch.isspace()]
    normalized=''.join(source[i] for i in offsets).translate(SPAN_TRANSLATION).rstrip('。！？!')
    anchor=compact_span(hint['raw_span'],offsets)
    expected={spec['role']:compact_span(spec['span'],offsets) for spec in hint['roles']}
    if not anchor or not all(expected.values()) or any(b>len(normalized) for _,b in expected.values()):
        raise ValueError('native pointers outside compact input')
    analysis=engine.analysis_type(engine,normalized,'b',2048,{},False,24,False,forest=None)
    stock = tuple(analysis.constraint(0,len(normalized)))
    stock_rows = [v.graph for v in stock if v.graph.get('predicate')==hint['predicate']]
    if arm not in ('typed-span-layout','swapped-role-control'):
        return {'stock_rows':stock_rows,'rows':stock_rows,'searched':analysis.used,'local_only':True}
    # Fresh bounded analysis gives each arm the same candidate lexical programs.
    # This isolates the handoff from artifacts of a previously exhausted parse.
    analysis=engine.analysis_type(engine,normalized,'b',2048,{},False,24,False,forest=None)
    anchors=analysis.frame_anchors(0,len(normalized))
    frame=next((f for a,b,f in anchors if [a,b]==anchor and f.key==hint['predicate']),None)
    if not frame:
        return {'stock_rows':stock_rows,'rows':[],'searched':analysis.used,'anchor':'missing','local_only':True}
    bindings=[]
    notes={}
    for index,role in enumerate(frame.roles):
        span=expected.get(role.name)
        if span is not None:
            bindings.append((index,tuple(span)))
    if arm=='swapped-role-control' and len(bindings)>1:
        a,b=bindings[:2]
        bindings[:2]=[(a[0],b[1]),(b[0],a[1])]
    domains={}
    for index,span in bindings:
        candidates=analysis.nominal(*span)
        notes[frame.roles[index].name]={'span':span,'nominal_count':len(candidates),
                                      'type_support':sum(frame.roles[index].accepts(v.graph) for v in candidates)}
        domains[index]=tuple(RoleChoice(candidate,span) for candidate in candidates)
    assignments=analysis._solve_roles(frame,domains,'active',(),tuple(anchor)) if all(domains.values()) else ()
    generated=[]
    for assignment in assignments:
        option=analysis.finish(frame,assignment,'active',None,(),tuple(anchor))
        if option:
            validation=engine.validator.validate(option.graph,option.evidence,text=normalized,construction='active')
            generated.append({'graph':option.graph,'complete':option.complete,'valid':validation.valid,
                              'issues':[issue.code for issue in validation.issues]})
    return {'stock_rows':stock_rows,'rows':generated,'searched':analysis.used,'anchor':'observed',
            'domains':notes,'assignment_count':len(assignments),'local_only':True}


def compute(args):
    attempted=Counter()
    def audit(event,_):
        if event.startswith('socket.'):
            attempted[event]+=1
            raise RuntimeError('Offline native handoff forbids network')
    sys.addaudithook(audit)
    manifest=json.loads(args.manifest.read_bytes())
    for name, expected in manifest['runtime_blob_sha256'].items():
        if file_hash(args.research.parent/name)!=expected:
            raise ValueError('frozen runtime mismatch: '+name)
    for option,expected in {**manifest['assets'],'checkpoint':manifest['checkpoint_sha256']}.items():
        if file_hash(getattr(args,option))!=expected:
            raise ValueError('asset mismatch: '+option)
    engine=load_engine(args.research,checkpoint=args.checkpoint,source=args.source,overlay=args.overlay,
                       context_overlay=args.context_overlay,instrumented=False)
    try:
        activated=engine.native_sources.manifest()
        with args.output.open('x',encoding='utf-8',newline='\n') as output:
            for row in records(args.compute):
                if set(row)!={'id','text','contract'} or set(row['contract'])!={'raw_span','predicate','roles'} or any(
                    set(spec)!={'role','span'} for spec in row['contract']['roles']):
                    raise ValueError('worker expects private raw text and typed slot proposals only')
                source,hint=row['text'],row['contract']
                frame=engine.frame_contract(hint['predicate'])
                if not frame or {slot['role'] for slot in hint['roles']}!={r.name for r in frame.roles if not r.optional}:
                    continue
                actual={arm:run_cell(engine,source,hint,arm) for arm in
                        ('baseline','typed-span-layout','swapped-role-control','sham','restore')}
                output.write(dump({'id':row['id'],'arms':actual})+'\n')
    finally:
        engine.sources.close()
    return {'activated_frame_contracts':sum(r['activated'] for r in activated),
            'declared_frame_contracts':len(activated),'socket_events':dict(attempted)}


def prepare(native, inputs):
    report=json.loads((native/'conversion.json').read_bytes())['raw_split_audit']['train']
    native_paths=(native/'train.projection-prompts.jsonl', native/'train.private.jsonl')
    for path, key in zip(native_paths,('projection_prompts_sha256','membership_sha256'),strict=True):
        if file_hash(path)!=report[key]:
            raise ValueError('native input mismatch')
    prompts={r['id']:r['turns'][0] for r in records(native_paths[0])}
    labels={}
    with inputs.open('x',encoding='utf-8',newline='\n') as stream:
        for row in records(native_paths[1]):
            if row['id'] not in prompts:
                continue
            source=prompts[row['id']]
            for index,hint in enumerate(row['observations']):
                names={x['role'] for x in hint['roles']}
                if len(names)<2 or len(names)!=len(hint['roles']):
                    continue
                identity=f"{row['id']}:{index}"
                labels[identity]={x['role']:''.join(source[i] for i in range(*x['span'])
                                 if not source[i].isspace()) for x in hint['roles']}
                allowed={key:hint[key] for key in ('predicate','raw_span')}
                allowed['roles']=[{key:spec[key] for key in ('role','span')} for spec in hint['roles']]
                stream.write(dump({'id':identity,'text':source,'contract':allowed})+'\n')
    return labels


def score_result(result, expected):
    def literal(graph):
        return values_of(graph)==expected
    base=any(literal(g) for g in result['baseline']['rows'])
    treatment=result['typed-span-layout']
    positive=any(literal(row['graph']) and row['valid'] and row['complete'] for row in treatment['rows'])
    swapped=any(literal(row['graph']) and row['valid'] and row['complete']
                for row in result['swapped-role-control']['rows'])
    stable=all(digest(result[arm])==digest(result['baseline']) for arm in ('restore','sham'))
    domains=list(treatment.get('domains',{}).values())
    return {'different_native_occurrences':1,'complete_local_baseline':base,
            'literal_valid_complete_treatment':positive,'swapped_reaches_target':swapped,
            'paired_rescued':not base and positive and stable,'restore_sham_equal':stable,
            'all_typed_roles_have_grounded_candidate':bool(domains) and all(v['type_support'] for v in domains),
            'some_typed_roles_have_grounded_candidate':any(v['type_support'] for v in domains),
            'all_role_spans_have_nominal_candidate':bool(domains) and all(v['nominal_count'] for v in domains),
            'any_treatment_assignment':bool(treatment.get('assignment_count')),
            'any_independently_valid_complete_treatment':any(r['complete'] and r['valid'] for r in treatment['rows'])}


def main():
    p=ArgumentParser(description=__doc__)
    options=('research','manifest','checkpoint','source','overlay','context-overlay')
    for name in (*options,'output'):
        p.add_argument('--'+name,type=Path,required=True)
    role=p.add_mutually_exclusive_group(required=True)
    role.add_argument('--native',type=Path)
    role.add_argument('--compute',type=Path)
    args=p.parse_args()
    if args.compute:
        print(dump(compute(args)))
        return
    clock=perf_counter()
    inputs=args.output.with_suffix('.inputs.private.jsonl')
    execution=args.output.with_suffix('.execution.private.jsonl')
    labels=prepare(args.native,inputs)
    launcher=sys.executable if Path(sys.executable).is_file() else which('python')
    if not launcher:
        raise FileNotFoundError('Python launcher not found')
    cmd=[launcher,'-X','utf8','-B',str(Path(__file__).resolve()),
         '--compute',str(inputs),'--output',str(execution)]
    for option in options:
        cmd.extend(('--'+option,str(getattr(args,option.replace('-','_')))))
    worker=subprocess.run(cmd,timeout=150,check=True,capture_output=True,text=True,encoding='utf-8')
    runtime=json.loads(worker.stdout)
    tallies=Counter()
    with args.output.open('x',encoding='utf-8',newline='\n') as sink:
        for row in records(execution):
            scores=score_result(row['arms'],labels[row['id']])
            tallies.update(scores)
            sink.write(dump({'id':row['id'],'scores':scores,'arms':row['arms']})+'\n')
    data={'counts':dict(tallies),'source_split':'train','arms_per_unit':5,'verified_hashes':True,
          **runtime,'worker_separate_from_labels_and_comparator':True,'seconds':perf_counter()-clock,
          'private_membership_sha256':file_hash(args.output),'worker_inputs_sha256':file_hash(inputs),
          'worker_outputs_sha256':file_hash(execution),
          'interpretation':'Local typed argument handoff only. The read-only binder and validator create the output. No sentence-level coverage or ability claims.'}
    args.output.with_suffix('.receipt.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(dump(data))


if __name__=='__main__':
    main()
