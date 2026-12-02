"""Codex, 2026-12-02. Batched, label-free SL02 replay and scoped FDA capture."""
from argparse import ArgumentParser
from collections import Counter
from gzip import open as gzip_open
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sl02.runtime import ARMS,checksum,deny_network,load_json,open_engine,verify_environment


def read_records(path):
    opener=gzip_open if Path(path).suffix=='.gz' else open
    with opener(path,'rt',encoding='utf-8-sig') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def write_line(stream,value):
    stream.write(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')


def inputs(path, lane, lanes):
    seen=set()
    for index,row in enumerate(read_records(path)):
        if set(row) not in ({'id','turns'},{'id','text','local'},{'id','text'}):
            raise ValueError('Prediction input must not contain references')
        ident=row['id']
        turns=row.get('turns',[row.get('text')])
        if ident in seen or not ident or not turns or any(not isinstance(s,str) for s in turns):
            raise ValueError('Invalid or duplicate input')
        seen.add(ident)
        if index%lanes==lane:
            yield ident,turns


def _lean(turn):
    return dict(status=turn['status'],graph=turn['graph'],top1=turn['top1'],answer=turn['answer'],state=turn['state'],
                decision=turn['decision'],retained=[r['graph'] for r in turn['retained']],generated=turn['generated'],
                budget=turn['used'],support=turn['memory'],scores=[r['score'] for r in turn['retained']])


def replay_case(engine, ident, turns, context, args, mode):
    from adapters.live import observe
    from tools.run_live import portable_detail, projection, memory_state
    result=[]
    milliseconds=[]
    private={}
    with observe(engine,context,mode,args.cap,run_id=args.run,case_id=ident) as observer:
        # Local gradients require actual emitted upstream rows. Avoid keeping
        # unrelated FDA payloads while retaining existing hooks and weights.
        if args.training_capture and mode=='full':
            original=observer.event
            def local_event(stage,*elems,**kw):
                if stage in {'sl02_event','sl02_layout','constraints'}:
                    return original(stage,*elems,**kw)
            observer.event=local_event
        session=engine.session(args.route,args.budget) if len(turns)>1 else None
        for turn in turns:
            start=perf_counter()
            raw=(session.turn(turn,trace=args.historical_trace) if session else
                 engine.parse(turn,args.route,args.budget,trace=args.historical_trace,diagnostic=True))
            milliseconds.append((perf_counter()-start)*1000)
            view=projection(raw)
            if args.training_capture:
                private.setdefault('ranked',[]).append(view['retained'])
            result.append(_lean(view))
        memory=memory_state(session)
    if args.training_capture:
        trace=observer.receipt()
        private['parents']=trace['recorder']['dropped']
        details=trace['private_detail']
        private['local']=[{'event':e['stage'],'code':e['code'],**details[e['event_id']]} for e in trace['recorder']['events']]
    elif mode!='off':
        private['recorder']={k:v for k,v in observer.receipt()['recorder'].items() if k!='events'}
    return portable_detail({'id':ident,'turns':result,'memory':memory,
                            **({'training':private} if args.training_capture else {})}),milliseconds,private


def run(args):
    from fda.core import digest,RunContext
    from tools.run_live import timing,rss
    socket_attempts=deny_network()
    pins=args.paths
    time_entries={}
    mismatch=Counter()
    count=turn_count=0
    traces=Counter()
    sources={key:getattr(args,key) for key in ('source','overlay','context_overlay','source_overlay')}
    start=perf_counter()
    modes=('off','counters','full') if args.paired else ('full',) if args.training_capture else (args.mode,)
    dst=args.out
    if dst.exists():
        raise FileExistsError(dst)
    stage=dst.with_suffix(dst.suffix+'.pending')
    checkpoint=load_json(args.weights) if args.weights else {}
    with open_engine(pins,arm=ARMS[args.arm],event_weights=checkpoint.get('event_weights'),
                     root_weights=checkpoint.get('root_weights'),role_weights=checkpoint.get('role_weights'),knowledge=args.knowledge,**sources) as engine, \
         gzip_open(stage,'xt',encoding='utf8',newline='\n',compresslevel=3) as output:
        for ident,turns in inputs(args.inputs,args.shard,args.shards):
            context=RunContext(digest(turns),args.version,args.assets,
                 {'route':args.route,'budget':args.budget,'arm':args.arm,'knowledge':args.knowledge,
                  'parameters':args.weight_sha},route=args.route)
            views={}
            for mode in modes:
                structured,elapsed,private=replay_case(engine,ident,turns,context,args,mode)
                views[mode]=structured
                time_entries.setdefault(mode,[]).extend(elapsed)
                if mode=='full':
                    traces.update(private.get('recorder',{}).get('dropped',{}))
            if args.paired:
                consistent=all(digest(row)==digest(views['off']) for row in views.values())
                mismatch['mismatch']+=not consistent
            write_line(output,views[modes[-1]])
            count+=1
            turn_count+=len(turns)
    if not count:
        raise ValueError('No prediction records')
    stage.rename(dst)
    receipt={'run':args.run,'arm':args.arm,'input_sha256':checksum(args.inputs),'prediction_sha256':checksum(dst),
       'cases':count,'turns':turn_count,'paired':args.paired,'inconsistent':mismatch['mismatch'],
       'route':args.route,'budget':args.budget,'knowledge_R05':args.knowledge,'asset_hashes':args.assets,
       'parameters_file_sha256':args.weight_sha,'source_contracts_overlay_sha256':checksum(args.source_overlay) if args.source_overlay else None,
       'socket_attempts':socket_attempts,'trace_capture_dropped':traces,'wall_seconds':perf_counter()-start,
       'timing':{mode:timing(vals) for mode,vals in time_entries.items()},'shard':args.shard,
       'frozen_runtime_commit':args.version,**rss()}
    dst.with_name(dst.name+'.receipt.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))
    return bool(receipt['inconsistent'])


def main():
    p=ArgumentParser(description=__doc__)
    for option in ('fda','inputs','out','source','overlay','context-overlay','source-overlay','weights'):
        p.add_argument('--'+option,type=Path,required=option in {'fda','inputs','out'})
    p.add_argument('--arm',choices=ARMS,required=True)
    p.add_argument('--run',required=True)
    p.add_argument('--mode',choices=('off','counters','full'),default='off')
    p.add_argument('--route',choices=('a','b','joint'),default='b')
    p.add_argument('--budget',type=int,default=2048)
    p.add_argument('--cap',type=int,default=1800)
    p.add_argument('--shard',type=int,default=0)
    p.add_argument('--shards',type=int,default=1)
    p.add_argument('--knowledge',action=ArgumentParserBoolean,default=True)
    p.add_argument('--historical-trace',action='store_true')
    p.add_argument('--training-capture',action='store_true')
    p.add_argument('--paired',action='store_true')
    args=p.parse_args()
    if args.training_capture and args.paired or not 0<=args.shard<args.shards:
        raise ValueError('Invalid capture or sharding configuration')
    args.paths,args.assets,args.version=verify_environment(args.fda,args.source,args.overlay,args.context_overlay)
    args.weight_sha=checksum(args.weights) if args.weights else None
    return run(args)


from argparse import BooleanOptionalAction as ArgumentParserBoolean

if __name__=='__main__':
    raise SystemExit(main())
