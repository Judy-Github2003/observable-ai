"""Offline fit, never receives sealed references. One outer epoch by default.
Regenerate captures at the new weights between epochs; fixed-domain metrics
are explicitly not the regenerated parser's evaluation.
"""
from argparse import ArgumentParser
from pathlib import Path
from collections import Counter
import json
from .capture import records,file_hash
from .params import SparseAdaGrad
from .training import fit_epoch,evaluate,check_partitions
from .offline import capture_groups
from .diagnostics import diagnose


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--capture',type=Path,required=True);p.add_argument('--labels',type=Path,required=True)
    p.add_argument('--checkpoint-in',type=Path);p.add_argument('--checkpoint-out',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True);p.add_argument('--epochs',type=int,default=1)
    p.add_argument('--seed',type=int,default=20261202);args=p.parse_args()
    if not 1<=args.epochs<=30:raise ValueError('bounded inner epochs')
    caps=records(args.capture);refs=records(args.labels);by_id={r['id']:r for r in refs}
    if len(by_id)!=len(refs) or len({r['id'] for r in caps})!=len(caps) or set(by_id)!={r['id'] for r in caps}:
        raise ValueError('ID mismatch')
    if any(r['split'] not in {'fit','tune','calibration'} for r in refs):raise ValueError('sealed label forbidden')
    # Clusters must already group source documents/dialogues, paraphrases, predicate/
    # construction families and known duplicates as appropriate to experiment.
    split_by_text={}
    for cap in caps:
        split=by_id[cap['id']]['split'];h=cap['text_sha256']
        if split_by_text.setdefault(h,split)!=split:raise ValueError('same exact text across split')
    state=SparseAdaGrad.restore(json.loads(args.checkpoint_in.read_text(encoding='utf-8'))) if args.checkpoint_in else SparseAdaGrad()
    meta=json.loads(args.capture.with_suffix('.receipt.json').read_text(encoding='utf-8'))
    if meta['output_sha256']!=file_hash(args.capture) or meta['weights_sha256']!=state.snapshot()['sha256']:
        raise ValueError('capture/checkpoint lineage mismatch')
    groups=[];diagnostics=[]
    for cap in caps:
        label=by_id[cap['id']];groups.extend(capture_groups(label,cap['result']))
        rows=[{'id':r['candidate_id'],'graph':r['graph'],'features':r['sl01_features'],'offset':r['sl01_offset']}
              for r in cap['result']['interpretations']]
        d=diagnose(label['references'],label['observed_layers'],cap['generated'],rows,cap['best_id'],cap['accepted'])
        diagnostics.append({'id':cap['id'],'split':label['split'],**d})
    check_partitions(groups);before=evaluate(groups,state.weights);history=[]
    for epoch in range(args.epochs):history.append(fit_epoch(groups,state,seed=args.seed+epoch))
    after=evaluate(groups,state.weights)
    report={'objective':'fixed-domain multi-reference NLL; local span/role labels when explicitly aligned',
            'warning':'fixed captured offsets/candidates; not end-to-end derivative or fresh accuracy',
            'data_hashes':{'capture':file_hash(args.capture),'labels':file_hash(args.labels)},
            'before':before,'after':after,'history':history,'diagnostics':diagnostics,
            'failure_counts':dict(Counter(d['reason'] for d in diagnostics)),
            'checkpoint_sha256':state.snapshot()['sha256'],'next':'regenerate candidates with checkpoint, compare frozen engine'}
    for path,data in ((args.checkpoint_out,state.snapshot()),(args.report,report)):
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k!='diagnostics'},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
