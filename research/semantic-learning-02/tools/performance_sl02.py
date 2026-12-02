"""Codex, 2026-12-02. Repeat the exact SS02/SL01 fixed warm performance panel."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import perf_counter
import importlib.util
import json

from run_research import ARMS,checksum,deny_network,load_json,open_engine,verify_environment


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('fda','source','overlay','context-overlay','source-overlay','weights','legacy-panel','output'):
        p.add_argument('--'+name,type=Path,required=name in ('fda','legacy-panel','output'))
    p.add_argument('--arm',choices=ARMS,required=True)
    p.add_argument('--budget',type=int,default=2048)
    p.add_argument('--rounds',type=int,default=5)
    args=p.parse_args()
    spec=importlib.util.spec_from_file_location('frozen_panel',args.legacy_panel)
    panel=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel)
    pin=panel.stable_sha(panel.CASES)
    if len(panel.CASES)!=22 or pin!='401e49040b2f7f12acc42380a4207e6655c73a89cb8f9251f9c1a3529d306888':
        raise ValueError('Performance cohort changed')
    denied=deny_network()
    frozen,assets,version=verify_environment(args.fda,args.source,args.overlay,args.context_overlay)
    params=load_json(args.weights) if args.weights else {}
    begin=perf_counter()
    measurements=[]
    hashes=[]
    query_counts=Counter()
    work=Counter()
    options={k:getattr(args,k) for k in ('source','overlay','context_overlay','source_overlay')}
    with open_engine(frozen,arm=ARMS[args.arm],event_weights=params.get('event_weights'),
                     role_weights=params.get('role_weights'),root_weights=params.get('root_weights'),**options) as engine:
        init_ms=(perf_counter()-begin)*1000
        if engine.sources:
            for name in ('parent','overlay'):
                conn=getattr(engine.sources,name)
                if conn is not None:
                    conn.set_trace_callback(lambda _,ref=name: query_counts.update((ref,)))
        for iteration in range(args.rounds+1):
            timings=[]
            outputs=[]
            for text in panel.CASES:
                clock=perf_counter()
                result=engine.parse(text,'b',args.budget)
                timings.append((perf_counter()-clock)*1000)
                projection=(result['status'],result.get('graph'),[(r['graph'],r['score']) for r in result['candidates']])
                outputs.append(projection)
                if iteration:
                    count,positive=panel.observed(result)
                    work.update(count)
                    work['accepted']+=positive
                    for branch in result['trace'].get('branches',()):
                        side=branch.get('sl02_nominal_chart') or {}
                        for key in ('reused','spans','hits','generated','pruned'):
                            value=side.get(key)
                            if isinstance(value,int):
                                work['nominal_chart/'+key]+=value
            measurements.append(timings)
            hashes.append(panel.stable_sha(outputs))
        rss=panel.peak_rss()
    report={'arm':args.arm,'budget':args.budget,'route':'b','cohort_sha256':pin,'warm_requests':22*args.rounds,
            'warm_p50_p95_p99_ms':panel.distribution([x for group in measurements[1:] for x in group]),
            'first_pass_p50_p95_p99_ms':panel.distribution(measurements[0]),'init_ms':init_ms,
            'peak_process_rss_bytes':rss,'raw_asset_queries':query_counts,'work':work,
            'deterministic':len(set(hashes[1:]))==1,'socket_attempts':denied,'assets':assets,'runtime':version,
            'weights_sha256':checksum(args.weights) if args.weights else None,
            'warm_output_sha256':hashes[1]}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
