"""Label-free SS02 replay. Input JSONL accepts ONLY id and text.
Run in the project environment against pinned readonly runtime assets.
"""
from argparse import ArgumentParser
from pathlib import Path
import json,sys,hashlib,time
from .params import SparseAdaGrad,canonical_digest


def records(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        return [json.loads(line) for line in f if line.strip()]


def file_hash(path):
    if path is None:return None
    with Path(path).open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1<<20),b''):h.update(block)
    return h.hexdigest()


def paths(research):
    root=Path(research).resolve(strict=True)
    for name in ('semantic-conversion-02','semantic-solver-01','semantic-solver-02'):
        path=root/name
        if not path.is_dir():raise FileNotFoundError(path)
        sys.path.insert(0,str(path))
    return root


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--research-root',type=Path,required=True)
    p.add_argument('--prompts',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--checkpoint',type=Path);p.add_argument('--source',type=Path);p.add_argument('--overlay',type=Path)
    p.add_argument('--context-overlay',type=Path);p.add_argument('--source-registry',type=Path)
    p.add_argument('--route',choices=('a','b','joint'),default='b');p.add_argument('--budget',type=int,default=2048)
    p.add_argument('--beam',type=int,default=16);p.add_argument('--capture-cap',type=int,default=4000)
    p.add_argument('--disable-learn',choices=('role','span','join','root'),action='append',default=[])
    p.add_argument('--no-local-capture',action='store_true');args=p.parse_args()
    root=paths(args.research_root)
    rows=records(args.prompts)
    if not rows or any(set(r)!={'id','text'} or not isinstance(r['text'],str) for r in rows):
        raise ValueError('prompt file must contain only id and text, no gold')
    if len({r['id'] for r in rows})!=len(rows):raise ValueError('duplicate prompts')
    state=SparseAdaGrad.restore(json.loads(args.checkpoint.read_text(encoding='utf-8'))) if args.checkpoint else SparseAdaGrad()
    registry=json.loads(args.source_registry.read_text(encoding='utf-8')) if args.source_registry else {}
    audit=[]
    def deny(event,_):
        if event.startswith('socket.'):
            audit.append(event);raise RuntimeError('network denied by Python audit hook')
    sys.addaudithook(deny)
    from .live import LearningEngine
    runtime=LearningEngine(source_path=args.source,overlay=args.overlay,context_overlay=args.context_overlay,
          learned=state.weights,source_registry=registry,capture=not args.no_local_capture,capture_cap=args.capture_cap,
          **{'learn_'+k:k not in args.disable_learn for k in ('role','span','join','root')})
    if args.out.exists():raise FileExistsError(args.out)
    args.out.parent.mkdir(parents=True,exist_ok=True);start=time.perf_counter()
    try:
        with args.out.open('x',encoding='utf-8') as f:
            for row in rows:
                t=time.perf_counter()
                parsed=runtime.parse(row['text'],route=args.route,budget=args.budget,beam=args.beam,diagnostic=True)
                branches=parsed['trace'].get('branches',[])
                observed=any('root_before_beam' in b for b in branches)
                root_graphs=[x['graph'] for b in branches for x in b.get('root_before_beam',())] if observed else None
                receipt={'id':row['id'],'text_sha256':hashlib.sha256(row['text'].encode()).hexdigest(),
                         'result':{'interpretations':parsed['interpretations'],
                                   'sl01_capture':parsed.get('sl01_capture',{})},
                         'generated':root_graphs,'root_stage_observed':observed,
                         'best_id':(parsed.get('best') or {}).get('candidate_id'),
                         'accepted':parsed['decision']['accepted'],'status':parsed['status'],
                         'search_limited':parsed['decision']['search_limited'],
                         'elapsed_ms':1000*(time.perf_counter()-t)}
                f.write(json.dumps(receipt,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n')
    finally:
        if runtime.sources:runtime.sources.close()
    receipt={'kind':'label-free-replay','count':len(rows),'weights_sha256':state.snapshot()['sha256'],
        'prompts_sha256':file_hash(args.prompts),'output_sha256':file_hash(args.out),
        'asset_hashes':{k:file_hash(getattr(args,k)) for k in ('source','overlay','context_overlay','source_registry')},
        'route':args.route,'budget':args.budget,'beam':args.beam,'capture_cap':args.capture_cap,
        'disabled_learn':args.disable_learn,'elapsed_s':time.perf_counter()-start,'socket_events':audit,
        'isolation':'Python audit hook only; not kernel isolation'}
    args.out.with_suffix('.receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
