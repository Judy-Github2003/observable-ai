"""Codex, 2026-12-02. Reconcile historical outputs and index exact observed boundaries."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from semantic_replay import checksum, records, write_line


def reachable_inputs(graph, outputs):
    parents = defaultdict(list)
    for edge in graph['edges']:
        parents[edge['to']].append(edge['from'])
    todo = list(outputs)
    seen = set(todo)
    while todo:
        target = todo.pop()
        for identity in parents[target]:
            if identity not in seen:
                seen.add(identity)
                todo.append(identity)
    return seen


def boundary(expected, terminal, v1):
    """
    Historical exact grading is reconciled with actual output outside the
    student process. This function locates observations, not causal findings.
    """
    if expected.get('graph_N'):
        if expected.get('correct_top1') and not expected.get('correct_accepted'):
            return 'CORRECT_FIRST_NOT_ACCEPTED'
        if expected.get('correct_retained') and not expected.get('correct_top1'):
            return 'CORRECT_RETAINED_NOT_FIRST'
        if expected.get('correct_generated') and not expected.get('correct_retained'):
            return 'CORRECT_GENERATED_NOT_RETAINED'
        if not expected.get('correct_generated'):
            return ('OTHER_COMPLETE_GRAPH_OBSERVED' if terminal['generated'] else
                    'NO_COMPLETE_GRAPH_OBSERVED')
        return 'CORRECT_ADOPTED'
    if expected.get('question_positive_N'):
        if expected.get('question_positive_pass'):
            return 'CORRECT_QUERY_ANSWER'
        if (terminal.get('support') or {}).get('question', {}).get('hypotheses'):
            return 'RETRIEVAL_HYPOTHESES_WITHOUT_CORRECT_ANSWER'
        if v1.get('totals', {}).get('query_parse'):
            return 'QUERY_PATH_NO_FINAL_HYPOTHESES_OBSERVED'
        return 'QUERY_STAGE_UNOBSERVED'
    if expected.get('question_negative_pass'):
        return 'CORRECT_CONTROL_REFUSAL'
    return 'REFERENCE_OR_TARGET_NOT_COMPARABLE'


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--build-root', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    sl02 = args.build_root / 'semantic-learning-02/private'
    root = args.build_root / 'failure-diagnosis-02/private'
    old_outputs = {}
    for path in sorted((sl02 / 'final-replays').glob('sealed-ABCD-*.jsonl.gz')):
        for row in records(path):
            old_outputs[row['id']] = row
    old_score = {row['id']: row['score']
                 for row in records(sl02 / 'final-replays/SEALED_SCORE.private.jsonl') if row['arm'] == 'E3'}
    if len(old_outputs) != 650 or set(old_outputs) != old_score.keys():
        raise ValueError('Historical inputs and grade membership mismatch')
    refs = {row['id']: row for row in records(sl02 / 'release-E3/grading-only/references.jsonl')}
    gold_sha = checksum(sl02 / 'release-E3/grading-only/references.jsonl')
    sizes = Counter()
    graph_boundary = defaultdict(Counter)
    methods = Counter()
    observed_path = Counter()
    detail_versions = Counter()
    sharded = []
    differences = Counter()
    seen = set()
    private = args.out.with_suffix('.private.jsonl')
    with private.open('x', encoding='utf8', newline='\n') as index:
        for shard in range(6):
            folder = root / f'sealed-targeted-{shard}'
            receipt = json.loads((folder / 'RECEIPT.json').read_bytes())
            captured = folder / 'provenance.jsonl.gz'
            predicted = folder / 'answers.jsonl.gz'
            if (receipt['predictions_sha256'] != checksum(predicted) or
                    receipt['provenance_sha256'] != checksum(captured)):
                raise ValueError('Prediction or trace receipt mismatch')
            sharded.append({
                'output': f'build/failure-diagnosis-02/private/{folder.name}',
                'cases': receipt['cases'], 'turns': receipt['turns'],
                'provenance_sha256': receipt['provenance_sha256'],
                'predictions_sha256': receipt['predictions_sha256'],
                'trace_bytes': receipt['provenance_zip_bytes'],
            })
            for line, (case, capture) in enumerate(zip(records(predicted), records(captured), strict=True), 1):
                identity = case['id']
                assert identity not in seen and identity == capture['id']
                assert capture['validation']['ok'] and not capture['observation_errors']
                seen.add(identity)
                old = old_outputs[identity]
                frame = capture['v2']
                group = refs[identity]['group']
                sizes[group] += 1
                same = case['turns'] == old['turns'] and case['memory'] == old['memory']
                if not same:
                    differences[group] += 1
                    changed = Counter()
                    for new, prior in zip(case['turns'], old['turns'], strict=True):
                        changed.update(k for k in new if new[k] != prior[k])
                else:
                    changed = {}
                frontier = (boundary(old_score[identity], case['turns'][-1], capture['v1_scopes'])
                            if same else 'REPLAY_DIFFERS_REQUIRE_REVIEW')
                graph_boundary[group][frontier] += 1
                methods.update(set(event['code_symbol'] for event in frame['events']))
                end = [row['id'] for row in frame['nodes'] if row['kind'] in ('final_answer', 'committed_graph')]
                upstream = reachable_inputs(frame, end)
                node_kinds = {row['kind'] for row in frame['nodes'] if row['id'] in upstream}
                event_by_kind = {event['operation']: event['id']
                                 for event in frame['events'] if event['id'] in upstream}
                checks = {
                    'final_to_original_input': 'original_turn' in node_kinds,
                    'final_to_session_state': 'session_state' in node_kinds,
                    'final_to_executed_SQL': 'execute SQLite bound statement' in event_by_kind,
                    'final_to_cited_evidence': 'source_record_ref' in node_kinds,
                    'final_to_choose': 'solver02.scoring.choose' in event_by_kind,
                    'any_sql_executed': bool(capture['sqlite_events']),
                    'final_to_compact_scope': bool({'compact_coordinate_map', 'compact_span_lattice'} & node_kinds),
                }
                observed_path.update({key: int(value) for key, value in checks.items()})
                detail_versions.update({row['code_sha256'] for row in frame['events']
                                        if row['operation'] == 'project executed turn'})
                write_line(index, {
                    'case_id': identity, 'source': sharded[-1]['output'], 'shard_line': line,
                    'trace_sha256': frame['sha256'], 'functional_sha256': case['functional'],
                    'group': group, 'historical_equal': same, 'old_changed_fields': changed,
                    'observed_boundary': frontier, 'cause': 'UNLOCALIZED',
                    'frozen_reference_sha256': gold_sha,
                    'positive_and_negative_domains_separate': True,
                    'capture_partial': True, 'missing_candidate_is_not_capability_absence': True,
                    'paths': checks, 'selected_event_ids': event_by_kind,
                })
    if seen != set(old_score):
        raise ValueError('Missing sealed case replay')
    summary = {'scope': 'SL02 historical exposed 650. Targeted method receipts; frozen inputs and scores.',
               'cases': dict(sizes), 'replay_differences': differences,
               'by_group_frontier': dict(graph_boundary),
               'known_dependencies': observed_path, 'per_symbol_case_support': methods,
               'observer_versions_by_case': detail_versions, 'shard_receipts': sharded,
               'private_index_sha256': checksum(private), 'reference_sha256': gold_sha,
               'historical_case_score_sha256': checksum(sl02 / 'final-replays/SEALED_SCORE.private.jsonl'),
               'limitation': 'Bounded Python payloads and per-symbol quotas. Observed frontier is not causal or evidence of complete candidate enumeration.'}
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: summary[k] for k in ('cases','replay_differences','by_group_frontier',
                                             'known_dependencies','observer_versions_by_case')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
