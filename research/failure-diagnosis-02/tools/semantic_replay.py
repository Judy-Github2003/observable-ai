"""Codex, 2026-12-02. Label-free replays on an immutable, pinned SL02 runtime."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import nullcontext
from gzip import open as gzip_open
from hashlib import file_digest
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fda2.core import digest, verify
from fda2.semantic import SemanticTap


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def records(path):
    opener = gzip_open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8-sig') as source:
        yield from map(json.loads, (line for line in source if line.strip()))


def write_line(file, row):
    file.write(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')


def cases(path, shard, shards, limit):
    seen = set()
    seen_count = 0
    for index, row in enumerate(records(path)):
        if set(row) not in ({'id', 'turns'}, {'id', 'text'}):
            raise ValueError('Only prompt inputs are permitted in the student process')
        identity = row['id']
        raw = row.get('turns', [row.get('text')])
        if not identity or identity in seen or not raw or not isinstance(raw, list) or not all(
            isinstance(turn, str) for turn in raw
        ):
            raise ValueError('Invalid case identity or turn payload')
        seen.add(identity)
        if index % shards == shard:
            yield identity, raw
            seen_count += 1
            if limit and seen_count >= limit:
                break


def pins(args):
    if args.build_root:
        base = args.build_root
        sl02 = base / 'semantic-learning-02'
        release = sl02 / 'private/release-E3'
        for name, default in {
            'sl02_app': release / 'app',
            'fda': sl02 / 'ref-fda',
            'release_manifest': release / 'RELEASE_MANIFEST.json',
            'weights': release / 'data/release_weights.json',
            'source': base / 'semantic-content-02/private/release.sqlite',
            'overlay': base / 'semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite',
            'context_overlay': base / 'semantic-conversion-02/private/micls-context-r02.json',
            'source_overlay': release / 'data/source_overlay.json',
        }.items():
            if getattr(args, name) is None:
                setattr(args, name, default)
    if not all(getattr(args, name) for name in ('sl02_app', 'fda', 'release_manifest')):
        raise ValueError('Supply --build-root or the exact frozen runtime, archive and release manifest')
    manifest = read_json(args.release_manifest)
    runtime = manifest['runtime_and_replay_tools_sha256']
    if manifest['candidate_commit'] != '3bca1fd4369d5fe778ba4e9c1b3b785b57b49001':
        raise ValueError('Unexpected SL02 candidate commit')
    for name, pin in runtime.items():
        path = args.sl02_app / name
        if checksum(path) != pin:
            raise ValueError('Frozen SL02 runtime root differs: ' + name)
    for attr, key in (('weights', 'weights_sha256'), ('source_overlay', 'private_source_overlay_sha256')):
        path = getattr(args, attr)
        if path is not None and checksum(path) != manifest[key]:
            raise ValueError('Frozen SL02 asset SHA differs: ' + attr)
    if args.arm == 'E3' and not args.weights:
        raise ValueError('E3 requires the exact checkpoint')
    sys.path.insert(0, str(args.sl02_app.resolve()))
    from sl02.runtime import verify_environment
    frozen, assets, ancestor = verify_environment(args.fda, args.source, args.overlay, args.context_overlay)
    if ancestor != manifest['frozen_sl01_runtime']:
        raise ValueError('Frozen inherited runtime differs')
    for name, key in (('weights', 'weights_sha256'), ('source_overlay', 'private_source_overlay_sha256')):
        if getattr(args, name) is not None and (args.arm == 'E3' or name == 'source_overlay'):
            assets[name] = manifest[key]
    return frozen, assets, manifest


def lean(projection):
    keys = ('status', 'graph', 'top1', 'answer', 'state', 'decision', 'generated')
    return {**{k: projection[k] for k in keys}, 'retained': [row['graph'] for row in projection['retained']],
            'budget': projection['used'], 'support': projection['memory'],
            'scores': [row['score'] for row in projection['retained']]}


def process(engine, args, identity, turns, context, mode):
    from adapters.live import observe
    from fda.core import RunContext
    from tools.run_live import memory_state, portable_detail, projection
    v1_context = RunContext(context['input_sha256'], context['runtime_sha256'], context['assets'],
                            context['policy'], route=args.route, release=args.arm)
    manager = (observe(engine, v1_context, 'counters', args.cap,
                       run_id=args.run, case_id=identity)
               if mode in ('counters', 'full', 'targeted') else nullcontext(None))
    tap = (SemanticTap(args.run + ':' + identity + ':' + mode, context, mode,
                       quota=args.quota)
           if mode in ('full', 'targeted') else None)
    rows, times = [], []
    # Capture does not call the interpreter a second time or modify the E3
    # module. The session is fresh for each observed mode.
    with manager as observer:
        session = engine.session(args.route, args.budget) if len(turns) > 1 else None
        with tap.observing(engine, context['assets']) if tap else nullcontext():
            for raw in turns:
                before = memory_state(session)
                if tap:
                    tap.enter_turn(raw, before)
                started = perf_counter()
                original = (session.turn(raw, trace=True) if session else
                            engine.parse(raw, args.route, args.budget, trace=True,
                                         diagnostic=True, beam=args.beam))
                times.append((perf_counter() - started) * 1000)
                view = portable_detail(projection(original))
                if tap:
                    tap.finish_turn(view, memory_state(session), actual=original)
                rows.append(view)
        memory = memory_state(session)
    detail = observer.receipt()['recorder'] if observer else {}
    out = {'id': identity, 'turns': [lean(row) for row in rows], 'memory': memory,
           'functional': digest([rows, memory])}
    sidecar = None
    if mode != 'off':
        sidecar = {'id': identity, 'mode': mode, 'functional': out['functional'],
                   'v1_scopes': detail, 'v2': None}
    if tap:
        payload = tap.snapshot()
        sidecar.update(payload)
        sidecar['validation'] = verify(payload['v2'])
    return out, sidecar, times


def parser():
    cli = ArgumentParser(description=__doc__)
    for name in ('build-root', 'fda', 'sl02-app', 'release-manifest', 'weights', 'source', 'overlay',
                 'source-overlay', 'context-overlay', 'inputs', 'out'):
        cli.add_argument('--' + name, type=Path, required=name in {'inputs', 'out'})
    cli.add_argument('--arm', choices=('stock', 'E0', 'E3'), default='E3')
    cli.add_argument('--route', choices=('a', 'b', 'joint'), default='b')
    cli.add_argument('--budget', type=int, default=2048)
    cli.add_argument('--beam', type=int, default=16)
    cli.add_argument('--mode', choices=('off', 'counters', 'full', 'targeted'), default='counters')
    comparison = cli.add_mutually_exclusive_group()
    comparison.add_argument('--paired', action='store_true')
    comparison.add_argument('--light-paired', action='store_true')
    comparison.add_argument('--target-paired', action='store_true')
    cli.add_argument('--cap', type=int, default=120)
    cli.add_argument('--quota', type=int, default=4)
    cli.add_argument('--limit', type=int, default=0)
    cli.add_argument('--shard', type=int, default=0)
    cli.add_argument('--shards', type=int, default=1)
    cli.add_argument('--run', default='fda02-replay')
    cli.add_argument('--profile-warm', type=int, default=0,
                     help='Prefix of assigned prompts used for mode warm-up, outside recorded panel')
    return cli


def main():
    args = parser().parse_args()
    if not 0 <= args.shard < args.shards or args.cap < 0 or args.quota < 1 or args.limit < 0:
        raise ValueError('Invalid capture limits')
    frozen, assets, manifest = pins(args)
    from sl02.runtime import deny_network, open_engine
    from tools.run_live import rss, timing
    taps = deny_network()
    options = {key: getattr(args, key) for key in ('source', 'overlay', 'context_overlay', 'source_overlay')}
    parameters = read_json(args.weights) if args.arm == 'E3' else {}
    arm = '' if args.arm == 'stock' else 'ABCD'
    mode_names = (('off', 'counters', 'full', 'targeted') if args.paired else
                  ('off', 'counters') if args.light_paired else
                  ('off', 'targeted') if args.target_paired else (args.mode,))
    paired = len(mode_names) > 1
    begin = perf_counter()
    args.out.mkdir(parents=True, exist_ok=False)
    count = turn_count = differences = 0
    counts, dropped, error_counts = Counter(), Counter(), Counter()
    elapsed = {name: [] for name in mode_names}
    projections = args.out / 'answers.jsonl.gz'
    traces = args.out / 'provenance.jsonl.gz'
    recorded_scope = {'route': args.route, 'budget': args.budget, 'beam': args.beam,
                      'arm': args.arm, 'observed_modes': list(mode_names), 'uses_references': False}
    with open_engine(frozen, arm=arm, **options,
                     event_weights=parameters.get('event_weights'), root_weights=parameters.get('root_weights'),
                     role_weights=parameters.get('role_weights')) as engine, \
         gzip_open(projections, 'xt', encoding='utf-8', newline='\n', compresslevel=3) as output, \
         gzip_open(traces, 'xt', encoding='utf-8', newline='\n', compresslevel=3) as journal:
        def ctx(raw):
            return {'input_sha256': digest(raw), 'runtime_sha256': manifest['runtime_hash'],
                    'assets': assets, 'policy': recorded_scope, 'release': args.arm,
                    'python': platform.python_version(), 'notice': 'prediction labels absent'}
        for identity, raw in cases(args.inputs, args.shard, args.shards, args.profile_warm) if args.profile_warm else ():
            for mode in mode_names:
                process(engine, args, identity, raw, ctx(raw), mode)
        for identity, raw in cases(args.inputs, args.shard, args.shards, args.limit):
            start = count % len(mode_names)
            views = {}
            for mode in (*mode_names[start:], *mode_names[:start]):
                view, scope, times = process(engine, args, identity, raw, ctx(raw), mode)
                views[mode] = view
                elapsed[mode].extend(times)
                if scope:
                    counts.update(scope['v1_scopes'].get('totals', {}))
                    if scope['v2']:
                        counts.update(event['code_symbol'] for event in scope['v2']['events'])
                    for turn in scope.get('turn_receipts', []):
                        dropped.update(turn['omitted'])
                    error_counts.update(row['type'] for row in scope.get('observation_errors', []))
                    write_line(journal, scope)
            same = len({view['functional'] for view in views.values()}) == 1
            differences += not same
            selected = views['off'] if paired else views[args.mode]
            if not same:
                selected['mode_mismatch'] = {name: view['functional'] for name, view in views.items()}
            write_line(output, selected)
            count += 1
            turn_count += len(raw)
    if count == 0:
        raise ValueError('Empty selected shard')
    receipt = {'state': 'OK' if not error_counts and not differences else 'REVIEW_FAILED',
               'cases': count, 'turns': turn_count, 'mode_differences': differences if paired else None,
               'modes': list(mode_names), 'counts': counts, 'drops': dropped, 'observer_errors': error_counts,
               'declared_scope': recorded_scope, 'socket_attempts': taps, 'timing': {k: timing(v) for k, v in elapsed.items()},
               'wall_seconds': perf_counter() - begin,
               'inputs_sha256': checksum(args.inputs), 'source_hashes': assets,
               'predictions_sha256': checksum(projections), 'provenance_sha256': checksum(traces),
               'provenance_zip_bytes': traces.stat().st_size, 'shard': args.shard,
               'shards': args.shards, 'runtime': manifest['candidate_commit'],
               'warmup_requested': args.profile_warm, **rss()}
    (args.out / 'RECEIPT.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: v for k, v in receipt.items() if k not in ('drops','counts')}, ensure_ascii=False))
    return bool(error_counts or differences)


if __name__ == '__main__':
    raise SystemExit(main())
