"""Codex, 2026-12-02. R00 three-factor diagnostic on the FDA 68 native slots."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from hashlib import file_digest
from itertools import combinations
import json
from pathlib import Path
import sys
from time import perf_counter


def rows(path):
    with path.open(encoding='utf-8-sig') as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def sha(path):
    with path.open('rb') as fp:
        return file_digest(fp,'sha256').hexdigest()


def compact(source):
    from scvc02.engine import SPAN_TRANSLATION
    offsets=[i for i,char in enumerate(source) if not char.isspace()]
    return ''.join(source[i] for i in offsets).translate(SPAN_TRANSLATION).rstrip('。！？!'), offsets


def move_span(span, offsets):
    start,end=span
    held=[i for i,x in enumerate(offsets) if start<=x<end]
    return (held[0],held[-1]+1) if held and offsets[held[0]]==start and offsets[held[-1]]+1==end else None


def run_cell(engine, record, factors, wrong=False):
    from scvc02.engine import Nominal, canonical, entity
    from solver01.constraints import RoleChoice
    from fda.core import RunContext, Recorder, digest
    from fda.interventions import Replay
    text,offsets=compact(record['text'])
    hint=record['contract']
    anchor=move_span(hint['raw_span'],offsets)
    mapped={p['role']:move_span(p['span'],offsets) for p in hint['roles']}
    frame=engine.frame_contract(hint['predicate'])
    if not anchor or not all(mapped.values()) or frame is None:
        raise ValueError('unaligned diagnostic context')
    slot_specs={mapped[i.name]:i for i in frame.roles if i.name in mapped}
    values={k:text[slice(*v)] for k,v in mapped.items()}
    context=RunContext(digest(record['text']),'SL01 W1+R05',{}, {'route':'b','budget':2048,'beam':24})
    recorder=Recorder('native-factorial',record['id'],context=context,cap=100)

    class DiagnosticNominals:
        def nominal(self,lo,hi):
            candidates=super().nominal(lo,hi)
            role=slot_specs.get((lo,hi))
            if role is None:
                return candidates
            surface=text[lo:hi]
            result=list(candidates)
            if 'lexeme' in factors and not any(c.graph.get('name')==surface for c in result):
                result.append(Nominal(entity(surface,'entity'),1,('T:SL02:DIAGNOSTIC:OVERT_SPAN',),True))
            if 'type' in factors and role.types:
                result=[replace(c,graph={**c.graph,'type':role.types[0]},
                                evidence=(*c.evidence,'T:SL02:DIAGNOSTIC:ROLE_TYPE'))
                        if c.graph.get('kind')=='entity' and c.graph.get('name')==surface
                        and not role.accepts(c.graph) else c for c in result]
            return tuple(result)

    implementation=type('FDAProbeAnalysis',(DiagnosticNominals,engine.analysis_type),{})
    analysis=implementation(engine,text,'b',2048,{},False,24,False,forest=None)
    roles={i: mapped[r.name] for i,r in enumerate(frame.roles) if r.name in mapped}
    if wrong and len(roles)>=2:
        left,right=list(roles)[:2]
        roles[left],roles[right]=roles[right],roles[left]
    if 'layout' in factors and anchor in {(a,b) for a,b,f in analysis.frame_anchors(0,len(text)) if f.key==frame.key}:
        domains={i: tuple(RoleChoice(option,span) for option in analysis.nominal(*span)) for i,span in roles.items()}
        assignments=analysis._solve_roles(frame,domains,'active',(),anchor) if all(domains.values()) else ()
        actual=[candidate for binding in assignments
                if (candidate:=analysis.finish(frame,binding,'active',None,(),anchor)) is not None]
        recorder.emit('argument','BIND','OVERT_SLOT_DOMAINS',count=max(1,sum(map(len,domains.values()))))
    else:
        actual=[candidate for candidate in analysis.constraint(0,len(text)) if candidate.graph.get('predicate')==frame.key]
    valid=[]
    issues=Counter()
    same=0
    complete=0
    for row in actual:
        validation=engine.validator.validate(row.graph,row.evidence,text=text,construction=row.construction)
        selected={key:value.get('name') for key,value in row.graph.get('roles',{}).items()}
        issues.update(issue.code for issue in validation.issues)
        same+=selected==values
        complete+=row.complete
        if validation.valid and row.complete and selected==values:
            valid.append(canonical(row.graph))
    recorder.emit('validation','VERIFY','EXACT_LOCAL' if valid else 'NO_EXACT_LOCAL')
    fingerprint=digest([sorted(canonical(row.graph) for row in actual),sorted(valid),analysis.used])
    intervention=tuple(sorted(factors)) if not wrong else tuple(sorted((*factors,'wrong')))
    replay=Replay(record['id'],context.invariant_hash,intervention,bool(valid),float(not valid),fingerprint,
                  'FDA:SL02:'+record['id']+':'+','.join(intervention))
    return replay, dict(generated=len(actual), valid_exact=len(valid), used=analysis.used,
                        limitations=bool(analysis.exhausted), raw_exact=same, complete=complete, issue_counts=issues, observation=recorder.receipt())


def main():
    from dataclasses import asdict
    p=ArgumentParser(description=__doc__)
    for name in ('fda','source','overlay','context-overlay','inputs','prior-execution','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.fda/'fda-task'))
    from adapters.live import load_engine
    from fda.consumers import kva_export
    from fda.interventions import assess
    from fda.core import digest
    frozen=args.fda/'frozen'
    plan={row['id']:row for row in rows(args.inputs)}
    used=[row['id'] for row in rows(args.prior_execution)]
    if len(used)!=68 or len(set(used))!=68 or not set(used)<=plan.keys():
        raise ValueError('Expected exact FDA 68 native handoff membership')
    pins=json.loads((frozen/'FROZEN_REPLAY.json').read_bytes())
    for name,expected in pins['assets'].items():
        if sha(getattr(args,name))!=expected:
            raise ValueError('Frozen asset SHA differs: '+name)
    attempted=Counter()
    def audit(event,_):
        if event.startswith('socket.'):
            attempted[event]+=1
            raise RuntimeError('Offline diagnostic prohibits socket')
    sys.addaudithook(audit)
    engine=load_engine(frozen/'research',checkpoint=frozen/'checkpoint.json',source=args.source,
                       overlay=args.overlay,context_overlay=args.context_overlay)
    dimensions=('layout','lexeme','type')
    cells=tuple(cell for n in range(len(dimensions)+1) for cell in combinations(dimensions,n))
    totals=Counter()
    grid_issues={cell:Counter() for cell in cells}
    search_stages={cell:Counter() for cell in cells}
    started=perf_counter()
    args.out.mkdir(parents=True,exist_ok=False)
    path=args.out/'private_replay.jsonl'
    try:
        with path.open('x',encoding='utf-8',newline='\n') as sink:
            for ident in used:
                record=plan[ident]
                results=[run_cell(engine,record,cell) for cell in cells]
                restore,restore_trace=run_cell(engine,record,())
                restore=replace(restore,receipt_ref=restore.receipt_ref+'restore')
                sham=replace(run_cell(engine,record,())[0],receipt_ref=restore.receipt_ref+'sham')
                wrong,wrong_trace=run_cell(engine,record,dimensions,wrong=True)
                evidence=assess(results[0][0],results[-1][0],restore,sham=sham)
                coalition=kva_export([r for r,_ in results],dimensions,restored=restore,sham=sham)
                for r,ledger in results:
                    grid_issues[r.factors].update(ledger['issue_counts'])
                    search_stages[r.factors].update({k:ledger[k] for k in ('generated','raw_exact','complete')})
                totals.update('cell:'+','.join(r.factors) for r,_ in results if r.target_pass)
                totals['wrong_pass']+=wrong.target_pass
                totals['restored_equal']+=restore.outcome_hash==results[0][0].outcome_hash
                totals[evidence['status']]+=1
                sink.write(json.dumps({'id':ident,'results':[(asdict(r),v) for r,v in results],
                    'restored':asdict(restore),'restore_trace':restore_trace,'sham':asdict(sham),
                    'wrong_control':asdict(wrong),'wrong_trace':wrong_trace,'assessment':evidence,
                    'coalition':coalition},ensure_ascii=False,separators=(',',':'))+'\n')
    finally:
        engine.sources.close()
    receipt={'source':'FDA 68 native training-split occurrences', 'occurrences':len(used),'cells':len(cells),
             'exact_valid_complete_by_factor':{','.join(cell):totals['cell:'+','.join(cell)] for cell in cells},
             'wrong_pass':totals['wrong_pass'],'restored_equal':totals['restored_equal'],
             'joint_rescued':totals['TARGET_RESCUED'],'attempted_socket':attempted,'wall_seconds':perf_counter()-started,
             'stages_by_factor':{','.join(c):search_stages[c] for c in cells},
             'validation_issues_by_factor':{','.join(c):grid_issues[c] for c in cells},
             'work_units':len(used)*(len(cells)+3),'receipt_sha256':sha(path),
             'scope':'gold-derived typed span oracle only; per-role lexical and type support also applied when no layout oracle, local graph only'}
    (args.out/'NATIVE_FACTORIAL.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=='__main__':
    main()
