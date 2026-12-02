"""Codex, 2026-12-02. Label-free, streamed SL01 capture and observation-mode checks."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import nullcontext
import ctypes
from gzip import open as gzip_open
from hashlib import file_digest
import json
from math import ceil, isfinite
from pathlib import Path
import statistics
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.live import load_engine, observe
from fda.core import RunContext, digest


def file_hash(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def records(path):
    opener = gzip_open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8-sig') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def dump(row):
    return json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(',',':'))


def projection(result):
    # Full score vectors, candidates, interpretation order, resource-accounting
    # fields and memory outcomes. Time and optional historical display are separate.
    trace = result['trace']
    best = result.get('best') or {}
    rows = result.get('interpretations', ())
    return {'status': result['status'], 'graph': result.get('graph'), 'top1': best.get('graph'),
            'answer': result.get('answer'), 'state': result.get('state'), 'decision': result.get('decision'),
            'memory': trace.get('memory'), 'used': trace.get('used'), 'coverage': trace.get('coverage'),
            'retained': [{key: row.get(key) for key in ('graph','score','candidate_id','evidence',
                         'hard_rejected','issues','derivations','sl01_offset','sl01_features','sl01_delta')}
                         for row in rows], 'display': [row['graph'] for row in result['candidates']],
            'generated': [row['graph'] for branch in trace['branches'] for row in branch['root_before_beam']]
                         if any('root_before_beam' in branch for branch in trace.get('branches', ())) else None,
            'strict_reference_status': trace.get('strict_reference_status'),
            'routes': [(b.get('route'), b.get('operations'),b.get('clause_candidates'),b.get('pruning'))
                       for b in trace.get('branches', ())], 'lexical_views': result.get('lexical_views')}


def portable_detail(value):
    # A nonfinite diagnostic numeric bound is expressible losslessly as a string.
    if isinstance(value, dict):
        return {k: portable_detail(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [portable_detail(v) for v in value]
    if isinstance(value, float) and not isfinite(value):
        return str(value)
    return value


def workset(args):
    cases = []
    ids = set()
    for row in records(args.inputs):
        if set(row) not in ({'id','turns'}, {'id','text','local'}):
            raise ValueError('Worker accepts prompt-only rows')
        turns = row.get('turns') or [row.get('text')]
        if not row['id'] or row['id'] in ids or not all(isinstance(s,str) for s in turns):
            raise ValueError('Duplicate case ID or invalid turn text')
        cases.append((row['id'], turns))
        ids.add(row['id'])
    if args.sample:
        # Deterministic, label-free coverage of singles and multi-turn inputs.
        singles = sorted((c for c in cases if len(c[1]) == 1), key=lambda c:digest(c[0]))
        multis = sorted((c for c in cases if len(c[1]) > 1), key=lambda c:digest(c[0]))
        return singles[:args.sample] + multis[:args.sample]
    return cases


def memory_state(session):
    from dataclasses import asdict
    return digest([asdict(world) for world in session.worlds]) if session else None


def process(engine, args, identity, turns, label, assets):
    context = RunContext(digest(turns), args.commit, assets,
                         {'route':args.route,'budget':args.budget,'beam':16,
                          'knowledge':args.knowledge,'historical_trace':args.historical_trace},
                         release='SL01 W1' if args.checkpoint else 'SL01 W0', route=args.route)
    results, elapsed = [], []
    manager = (nullcontext(None) if label == 'stock' else
               observe(engine, context, label, args.cap, run_id=args.run, case_id=identity))
    with manager as observation:
        session = engine.session(args.route,args.budget) if len(turns) > 1 else None
        for raw in turns:
            start = perf_counter()
            result = (session.turn(raw,trace=args.historical_trace) if session else
                      engine.parse(raw,args.route,args.budget,trace=args.historical_trace,diagnostic=True))
            elapsed.append((perf_counter()-start)*1000)
            results.append(projection(result))
        world = memory_state(session)
    trace = observation.receipt() if observation else None
    return {'id':identity,'turns':results,'session_state_sha256':world}, elapsed, trace


def rss():
    if sys.platform == 'win32':
        from ctypes import wintypes
        class Memory(ctypes.Structure):
            _fields_ = [('size',wintypes.DWORD),('faults',wintypes.DWORD)]+[
                (name,ctypes.c_size_t) for name in ('peak_rss','rss','peak_pool','pool','peak_nonpaged',
                                                    'nonpaged','pagefile','peak_pagefile')]
        memory = Memory()
        memory.size = ctypes.sizeof(memory)
        process = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(process),
                                                   ctypes.byref(memory),memory.size):
            return {'rss_bytes':memory.rss,'process_peak_rss_bytes':memory.peak_rss}
    return {'rss_bytes':None,'process_peak_rss_bytes':None}


def timing(values):
    sorted_values=sorted(values)
    return {'count':len(values),'p50_ms':statistics.median(values),
            'p95_ms':sorted_values[ceil(.95*len(values))-1],
            'total_ms':sum(values),'turns_per_second':len(values)*1000/sum(values)}


def run(args):
    taps = Counter()
    def deny_network(event, _):
        if event.startswith('socket.'):
            taps[event] += 1
            raise RuntimeError('Offline diagnostic runtime denies socket use')
    sys.addaudithook(deny_network)
    frozen = json.loads(args.manifest.read_bytes())
    assets = {}
    for name in ('source','overlay','context_overlay'):
        path = getattr(args,name)
        if path:
            assets[name] = file_hash(path)
            if assets[name] != frozen['assets'][name]:
                raise ValueError(f'Frozen {name} asset SHA mismatch')
    if args.checkpoint:
        assets['weights'] = file_hash(args.checkpoint)
        if assets['weights'] not in {frozen['checkpoint_sha256'],args.alternate_weights_sha256}:
            raise ValueError('Frozen weights SHA mismatch')
    runtime = {}
    for name, expected in frozen['runtime_blob_sha256'].items():
        path = args.research.parent / name
        actual = file_hash(path)
        if actual != expected:
            raise ValueError(f'Frozen runtime member SHA mismatch: {name}')
        runtime[name] = actual
    args.commit = frozen['runtime_commit']
    cases = workset(args)
    if not cases:
        raise ValueError('Empty prompt scope')
    args.out.mkdir(parents=True,exist_ok=False)
    engine_opts = {name:getattr(args,name) for name in ('checkpoint','source','overlay','context_overlay','knowledge')}
    mode_names = ('stock','off','counters','full') if args.pairs else (args.mode,)
    engines = {name:load_engine(args.research, instrumented=name!='stock', **engine_opts) for name in mode_names}
    modes = {name:[] for name in engines}
    changed, healthy = [], 0
    stage_counts, dropped, limited = Counter(), Counter(), Counter()
    capture_rows = capture_bytes = 0
    input_hash = file_hash(args.inputs)
    started = perf_counter()
    if args.pairs:
        for name, engine in engines.items():
            for identity, turns in cases[:min(8,len(cases))]:
                process(engine,args,identity,turns,name,assets)
    answers = args.out / 'answers.jsonl.gz'
    traces = args.out / 'trace.jsonl.gz'
    try:
        with gzip_open(answers,'xt',encoding='utf-8',newline='\n',compresslevel=3) as answer_sink, \
             gzip_open(traces,'xt',encoding='utf-8',newline='\n',compresslevel=3) as trace_sink:
            for idx, (identity, turns) in enumerate(cases):
                set_of_modes = tuple(engines)
                start_at = idx % len(set_of_modes)
                outputs = {}
                for name in (*set_of_modes[start_at:],*set_of_modes[:start_at]):
                    view, elapsed, trace = process(engines[name],args,identity,turns,name,assets)
                    modes[name].extend(elapsed)
                    outputs[name] = view
                    if name == 'full' and trace:
                        recorder = trace['recorder']
                        stage_counts.update(recorder['totals'])
                        dropped.update(recorder['dropped'])
                        limited.update(recorder['limits'])
                        line = dump(portable_detail(trace))+'\n'
                        trace_sink.write(line)
                        capture_bytes += len(line.encode('utf-8'))
                        capture_rows += 1
                if args.pairs:
                    reference = digest(outputs['stock'])
                    errors = [name for name in ('off','counters','full') if digest(outputs[name]) != reference]
                    if errors:
                        changed.append({'id':identity,'modes':errors,
                                        'diff_fields':{name:sorted({k for originals, observations in
                                          zip(outputs['stock']['turns'], outputs[name]['turns']) for k in originals
                                          if originals[k] != observations[k]}) for name in errors}})
                    else:
                        healthy += 1
                answer_sink.write(dump(portable_detail(outputs[mode_names[-1]]))+'\n')
    finally:
        for engine in engines.values():
            if engine.sources:
                engine.sources.close()
    receipt = {'run':args.run, 'cases':len(cases),'turns':sum(len(turns) for _,turns in cases),
               'capture_rows':capture_rows,'historical_trace':args.historical_trace,'knowledge':args.knowledge,
               'cap':args.cap,'stage_counts':stage_counts,'capture_dropped_events':dropped,
               'limited_recorders_by_stage':limited,'route':args.route,'budget':args.budget,
               'runtime_commit':args.commit,'verified_runtime_files':len(runtime),'runtime_sha256':digest(runtime),
               'input_sha256':input_hash,'assets':assets,'sample_per_turn_group':args.sample,
               'paired_equal_cases':healthy if args.pairs else None,'paired_changed_cases':len(changed) if args.pairs else None,
               'protected_private_mismatches':bool(changed),'timing':{k:timing(v) for k,v in modes.items()},
               'capture_utf8_bytes':capture_bytes,'capture_gzip_bytes':traces.stat().st_size,
               'answer_sha256':file_hash(answers),'capture_sha256':file_hash(traces),
               'socket_events':taps,'host_offline_mode':'CPython audit hook',
               'seconds':perf_counter()-started, **rss()}
    if changed:
        (args.out/'mismatches.private.json').write_text(dump(changed)+'\n',encoding='utf-8')
    (args.out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(dump(receipt))
    return bool(changed)


def main():
    p = ArgumentParser(description=__doc__)
    for name in ('research','inputs','manifest','out','checkpoint','source','overlay','context-overlay'):
        p.add_argument('--'+name,type=Path,required=name in ('research','inputs','manifest','out'))
    p.add_argument('--run',required=True)
    p.add_argument('--mode',choices=('off','counters','full'),default='full')
    p.add_argument('--cap',type=int,default=1200)
    p.add_argument('--budget',type=int,default=2048)
    p.add_argument('--route',choices=('a','b','joint'),default='b')
    p.add_argument('--sample',type=int,default=0)
    p.add_argument('--alternate-weights-sha256')
    p.add_argument('--pairs',action='store_true')
    p.add_argument('--historical-trace',action='store_true')
    p.add_argument('--knowledge',action='store_true')
    return run(p.parse_args())


if __name__ == '__main__':
    raise SystemExit(main())
