"""Codex, 2026-12-02. Make the semantic replay aggregates and a safe public trace."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from semantic_replay import checksum, digest, records, verify
from semantic_summary import reachable_inputs


def read(path):
    return json.loads(path.read_bytes())


def write(path, row):
    path.write_bytes((json.dumps(row, ensure_ascii=False, indent=2) + '\n').encode())


def sql_lineage(folder, output):
    counters = Counter()
    example = None
    for row in records(folder / 'provenance.jsonl.gz'):
        raw = row['v2']
        targets = [node['id'] for node in raw['nodes'] if node['kind'] in ('final_answer', 'committed_graph')]
        prior = reachable_inputs(raw, targets)
        kinds = {node['kind'] for node in raw['nodes'] if node['id'] in prior}
        operations = {event['operation'] for event in raw['events'] if event['id'] in prior}
        sql = 'execute SQLite bound statement' in operations
        counters.update({
            'cases': 1,
            'sqlite_statement_observed': bool(row['sqlite_events']),
            'terminal_back_to_bound_sql': sql,
            'terminal_back_to_exact_cited_row_in_query_return': 'observed_source_return_ref' in kinds,
            'terminal_back_to_compact_coordinates': 'compact_coordinate_map' in kinds,
        })
        if sql and example is None:
            trace = deepcopy(raw)
            trace['events'] = [event for event in trace['events'] if event['id'] in prior]
            emitted = {output for event in trace['events'] for output in event['outputs']}
            trace['nodes'] = [node for node in trace['nodes'] if node['id'] in prior or node['id'] in emitted]
            chosen_events = {event['id'] for event in trace['events']}
            trace['edges'] = [edge for edge in trace['edges'] if edge['event_id'] in chosen_events]
            for sequence, event in enumerate(trace['events'], 1):
                event['sequence'] = sequence
            for node in trace['nodes']:
                # Keep graph identity and structural evidence while hashing all
                # row IDs and payloads in the public representation.
                node.pop('value', None)
                if 'source' in node['kind'] and node['ref'] is not None:
                    node['ref'] = {'reference_sha256': digest(node['ref'])}
            trace['context']['original_private_trace_sha256'] = trace.pop('sha256')
            trace['context']['public_redaction'] = 'Backward slice; payloads omitted and source refs hashed.'
            trace['sha256'] = digest(trace)
            result = verify(trace)
            example = {'probe': row['id'], 'targets': targets, 'validation': result,
                       'statement_not_published': True}
            write(output / 'SEMANTIC_PUBLIC_TRACE.json', trace)
    if example is None:
        raise ValueError('No real reference-linked SQL witness')
    return {
        'counts': counters, 'public_example': example,
        'normalized_context_scope': 'Raw text to filtered compact offsets with Unicode codepoint indexing',
        'source_scope': 'Matching evidence IDs within the same pinned release retain returned row correspondence',
        'limitations': 'No exact selected reference from every SQL execution. Pre-engine loading and unsupported cache provenance remain gaps.',
        'private_receipt_sha256': checksum(folder / 'RECEIPT.json'),
        'private_trace_sha256': checksum(folder / 'provenance.jsonl.gz'),
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--private', type=Path, required=True)
    cli.add_argument('--public', type=Path, required=True)
    args = cli.parse_args()
    work = args.private
    public = args.public
    raw = read(work / 'SEALED_RUNTIME_SUMMARY.json')
    raw['source_sql_example_followup'] = sql_lineage(work / 'semantic-sql-lineage', public)
    write(public / 'SEMANTIC_RUNTIME.json', raw)
    write(public / 'SEMANTIC_B4.json', read(work / 'B4/SCORE.json'))
    historical = work / 'FDA770_RUNTIME_SUMMARY.json'
    if historical.is_file():
        write(public / 'SEMANTIC_HISTORY.json', read(historical))
    write(public / 'SEMANTIC_PERFORMANCE.json', {
        'first_public_smoke': read(work / 'semantic-first/RECEIPT.json'),
        'fixed_warm_22': read(work / 'semantic-perf-panel/RECEIPT.json'),
        'cohort_sha256': '401e49040b2f7f12acc42380a4207e6655c73a89cb8f9251f9c1a3529d306888',
        'timed_boundary': 'Absolute per-turn parser/session execution. Graph serialization and integrity revalidation contribute to wall time.',
    })
    exact = work / 'semantic-offline-jail-current/RECEIPT.json'
    kernel = read(exact if exact.is_file() else work / 'semantic-offline-jail/RECEIPT.json')
    write(public / 'SEMANTIC_OFFLINE.json', kernel)
    print(json.dumps({'historic': sum(raw['cases'].values()),
                      'source_sql': raw['source_sql_example_followup']['counts'],
                      'isolation_turns': kernel['turns_all_observations']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
