"""Codex, 2026-12-02. Join E3 targeted observations to private historical FDA stage cohorts."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path
from unicodedata import category, normalize

from semantic_replay import checksum, records, write_line
from semantic_summary import reachable_inputs


def norm(value):
    if isinstance(value, dict):
        value = value.get('name')
    if not isinstance(value, str):
        return None
    return ''.join(c for c in normalize('NFKC', value).casefold() if
                   not c.isspace() and not category(c).startswith('P'))


def target_events(graph):
    if not isinstance(graph, dict):
        return
    frame = graph.get('predicate')
    if frame:
        yield frame, tuple(
            ('experiencer' if frame == 'see' and role == 'agent' else role, name)
            for role, value in graph.get('roles', {}).items()
            if (name := norm(value))
        )
    for child in (*graph.get('args', ()), *graph.get('roles', {}).values()):
        yield from target_events(child)


def outputs(root, name):
    return {row['id']: row for path in sorted(root.glob(name)) for row in records(path)}


def inspect_case(trace, graph):
    expect = list(target_events(graph))
    frames = {frame for frame, _ in expect}
    identities = {node['id']: node for node in trace['nodes']}
    found = Counter()
    graph_values = []
    for event in trace['events']:
        symbol = event['operation']
        if symbol.endswith('._emit_layout') and symbol.startswith('invoke'):
            frame_definitions = (identities[i].get('value') for i in event['inputs'])
            found['sl02_layout_calls'] += 1
            found['layouts_with_expected_frame'] += any(
                isinstance(obj, dict) and {'key', 'forms', 'roles'} <= obj.keys() and obj['key'] in frames
                for obj in frame_definitions
            )
        if symbol.endswith('._sl02_domain'):
            found['sl02_domain_calls'] += 1
            kept = identities[event['outputs'][0]]['value']
            found['empty_observed_sl02_domains'] += not kept
        if symbol.endswith(('.finish', '._emit_layout')) and not symbol.startswith('invoke'):
            candidate = identities[event['outputs'][0]]['value']
            if isinstance(candidate, dict) and isinstance(candidate.get('graph'), dict):
                graph_values.append(candidate['graph'])
    matches = []
    for frame, roles in expect:
        matching = [row for row in graph_values if row.get('predicate') == frame]
        if roles and any(all(norm(row.get('roles', {}).get(role)) == name for role, name in roles)
                         for row in matching):
            matches.append((frame, roles))
    found['actual_event_from_finish_calls'] = len(graph_values)
    found['expected_events_with_matching_values_any_span'] = len(matches)
    found['all_expected_events_with_matching_values_any_span'] = bool(expect) and len(matches) == len(expect)
    found['reference_events'] = len(expect)
    terminals = [row['id'] for row in trace['nodes'] if row['kind'] in ('committed_graph', 'final_answer')]
    back = reachable_inputs(trace, terminals)
    found['final_graph_dependency_reaches_actual_sql'] = any(
        row['id'] in back and row['operation'] == 'execute SQLite bound statement' for row in trace['events']
    )
    return found


def build_replay_index(build, output):
    sl = build / 'semantic-learning-02/private'
    fda = build / 'failure-diagnosis-01/private/local-historical'
    target = build / 'failure-diagnosis-02/private'
    former = outputs(sl / 'final-replays', 'FDA1242-ABCD-*.jsonl.gz')
    reference_file = build / 'semantic-learning-01/private/custody/frozen/references.jsonl'
    gold = {row['id']: row['reference'] for row in records(reference_file)}
    prior_file = fda / 'CAUSE_EVIDENCE_LOCAL.private.jsonl'
    prior = {row['id']: row for row in records(prior_file) if row['source_scope'] == 'strict'}
    assert len(prior) == 770 and len(former) == len(gold) == 1242
    checked = set()
    cohorts = defaultdict(Counter)
    traces = []
    timing = {}
    private_index = output.with_suffix('.private.jsonl')
    with private_index.open('x', encoding='utf8', newline='\n') as sink:
        for shard in range(8):
            folder = target / f'fda770-targeted-{shard}'
            capture_path = folder / 'provenance.jsonl.gz'
            receipt = json.loads((folder / 'RECEIPT.json').read_bytes())
            assert receipt['state'] == 'OK' and checksum(capture_path) == receipt['provenance_sha256']
            traces.append({'relative_private_folder': 'private/' + folder.name, 'cases': receipt['cases'],
                           'trace_sha256': receipt['provenance_sha256'],
                           'output_sha256': receipt['predictions_sha256'], 'bytes': receipt['provenance_zip_bytes']})
            rows = records(folder / 'answers.jsonl.gz')
            for line, (case, wrapped) in enumerate(zip(rows, records(capture_path), strict=True), 1):
                ident = case['id']
                assert ident not in checked and ident == wrapped['id'] and wrapped['validation']['ok']
                checked.add(ident)
                receipt = prior[ident]
                cohort = receipt['failure_frontier']
                graph = gold[ident]
                turn = receipt['turn']
                expected = graph.get('turns', [graph])[turn]['graph']
                v2 = wrapped['v2']
                observations = inspect_case(v2, expected)
                previous = former[ident]
                equal = (previous['turns'] == case['turns'] and previous['memory'] == case['memory'])
                summary = cohorts[cohort]
                summary.update(case_count=1, natural_replay_equal=equal)
                summary.update({key: bool(value) for key, value in observations.items()})
                write_line(sink, {'id': ident, 'former_frontier': cohort, 'gold_turn': turn,
                                  'historical_match': equal, 'opens_at': traces[-1]['relative_private_folder'],
                                  'line': line, 'trace_sha256': v2['sha256'],
                                  'functional_sha256': case['functional'], 'counts': observations,
                                  'for_evaluation_only': True, 'uncaptured_paths_remain_unknown': True})
    assert checked == set(prior)
    for shard in range(4):
        folder = target / f'fda1242-lightpair-{shard}'
        receipt = json.loads((folder / 'RECEIPT.json').read_bytes())
        row = {key: receipt[key] for key in ('cases', 'turns', 'mode_differences', 'modes', 'timing',
                                             'inputs_sha256', 'predictions_sha256', 'provenance_sha256')}
        assert receipt['state'] == 'OK'
        timing[folder.name] = row
    return {
        'targeted_scope': 'Exposed 770 strict scenarios. Runtime E3, full inherited assets, bounded targeted capture.',
        'capture_note': 'All values describe captured operations. A positional role projection does not prove reference alignment.',
        'case_count': 770, 'cohorts_by_old_fda_frontier': dict(cohorts), 'targeted_shard_receipts': traces,
        'historical_e0_labels_private_sha256': checksum(prior_file), 'reference_sha256': checksum(reference_file),
        'private_index_sha256': checksum(private_index),
        'light_mode_equivalence': {
            'case_count': sum(row['cases'] for row in timing.values()),
            'turn_count': sum(row['turns'] for row in timing.values()),
            'differences': sum(row['mode_differences'] for row in timing.values()),
            'paired_shard_receipts': timing,
        }
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--build-root', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    result = build_replay_index(args.build_root, args.out)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'targeted': result['cohorts_by_old_fda_frontier'],
                      'light': {k: v for k, v in result['light_mode_equivalence'].items()
                                if k != 'paired_shard_receipts'}}, ensure_ascii=False))


if __name__ == '__main__':
    main()
