"""Codex, 2026-12-02. Grade historical B4, then isolate grading-only score interventions."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

from semantic_replay import checksum, records, write_line


def decision_inputs(trace):
    chosen = [event for event in trace['events'] if event['operation'] == 'solver02.scoring.choose']
    if len(chosen) != 1:
        return None
    node = {row['id']: row for row in trace['nodes']}
    event = chosen[0]
    args = {}
    for key in event['inputs']:
        row = node[key]
        value = row['value']
        argument = (row['ref'] or {}).get('argument')
        if argument in {'strict_graph', 'strict_status', 'limited', 'min_margin', 'min_score'}:
            args[argument] = value
        if isinstance(value, list) and value and all(
            isinstance(candidate, dict) and {'graph', 'complete', 'score'} <= candidate.keys()
            for candidate in value
        ):
            args['ranked'] = value
    args.setdefault('strict_graph', None)
    if args.get('strict_status') == 'RESOLVED' and args['strict_graph'] is None:
        return None
    if args.keys() != {'ranked', 'strict_graph', 'strict_status', 'limited', 'min_margin', 'min_score'}:
        return None
    return args, node[event['outputs'][0]]['value']


def intervene(trace, reference, matcher, choose):
    parsed = decision_inputs(trace)
    if parsed is None:
        return {'status': 'INPUTS_INCOMPLETE'}
    inputs, observed = parsed
    natural = choose(**inputs)
    if natural != observed:
        return {'status': 'CHOICE_REPLAY_DIFFERS'}
    rows = inputs['ranked']
    common = {k: v for k, v in inputs.items() if k != 'ranked'}
    score_limit, margin = common['min_score'], common['min_margin']
    matches = [i for i, c in enumerate(rows) if matcher(reference, c['graph'])]
    output = {
        'status': 'OBSERVED_FIXED_CANDIDATES',
        'retained_complete_inputs': len(rows), 'best_margin': natural['margin'],
        'threshold_margin': margin, 'threshold_score': score_limit, 'natural_status': natural['status'],
        'natural_accepted': natural['accepted'], 'correct_preserved_ranks': matches,
        'restore': choose(**deepcopy(inputs)) == natural,
        'sham': choose(**{**common, 'ranked': list(rows)}) == natural,
    }
    if not matches:
        output['reason'] = 'NO_CORRECT_CANDIDATE_IN_CAPTURED_FIXED_CHOOSER_INPUT'
        return output

    def evaluate(index, adjust):
        active = [dict(row) for row in rows]
        selected = active.pop(index)
        delta = 0.0
        if adjust:
            rival = max((row['score'] for row in active), default=selected['score'])
            score = max(score_limit + 1e-9, rival + margin + 1e-9, selected['score'])
            delta = score - selected['score']
            selected['score'] = score
        decision = choose([selected, *active], **common)
        return {'status': decision['status'], 'accepted': decision['accepted'], 'score_change': delta,
                'correct_adoption': decision['accepted'] and index in matches}

    output['correct_reorder_only'] = evaluate(matches[0], False)
    output['correct_score_promotion'] = evaluate(matches[0], True)
    control = next((i for i in range(len(rows)) if i not in matches), None)
    output['wrong_score_promotion'] = evaluate(control, True) if control is not None else None
    return output


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--build-root', type=Path, required=True)
    cli.add_argument('--panel', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    build = args.build_root
    sl = build / 'semantic-learning-02'
    archive = sl / 'ref-fda/frozen/research'
    released = sl / 'private/release-E3'
    for path in (released / 'app/tools', released / 'app', archive / 'semantic-conversion-01/benchmark',
                 archive / 'semantic-solver-02', archive / 'semantic-solver-01', archive / 'semantic-conversion-02'):
        sys.path.insert(0, str(path))
    from freeze import fold
    from score import normalize_operator
    from solver02.scoring import choose
    from train_local import projection_match
    from grade_research import load_module, metric_for_turn
    old_score = load_module('sl01_frozen_score', sl / 'worktree/research/semantic-learning-01/evaluation/score_frozen.py')
    ref_path = released / 'grading-only/references.jsonl'
    manifest = json.loads((released / 'RELEASE_MANIFEST.json').read_bytes())
    if checksum(ref_path) != manifest['blind']['references_sha256']:
        raise ValueError('Reference SHA differs')
    gold = {row['id']: row['reference'] for row in records(ref_path)}

    def matcher(reference, actual):
        return projection_match(reference, actual, fold, normalize_operator)

    variants = ('base', 'budget', 'beam', 'joint', 'sham', 'restore')
    replay = {name: {row['id']: row for row in records(args.panel / name / 'answers.jsonl.gz')}
              for name in variants}
    if any(set(value) != set(replay['base']) for value in replay.values()):
        raise ValueError('Panel membership changed')
    receipt = {name: json.loads((args.panel / name / 'RECEIPT.json').read_bytes()) for name in variants}
    same = ('arm', 'route', 'uses_references')
    pinned = receipt['base']
    for name in variants:
        run = receipt[name]
        if run['state'] != 'OK' or run['socket_attempts'] or any(
            run['declared_scope'][key] != pinned['declared_scope'][key] for key in same
        ) or any(run[key] != pinned[key] for key in ('source_hashes', 'inputs_sha256', 'runtime')):
            raise ValueError('B4 invariants violated: ' + name)
    natural_traces = {row['id']: row['v2']
                      for row in records(args.panel / 'base/provenance.jsonl.gz')}
    summaries = {name: Counter() for name in variants}
    private = args.out.with_suffix('.private.jsonl')
    cases_table = []
    with private.open('x', encoding='utf8', newline='\n') as sink:
        for identity, base in replay['base'].items():
            scores = {}
            for name in variants:
                row = replay[name][identity]
                scores[name] = metric_for_turn(gold[identity], row['turns'][0], matcher, old_score.answer_result, fold)
                summaries[name].update(scores[name])
            same_results = {name: base['functional'] == replay[name][identity]['functional'] for name in variants[1:]}
            decision = intervene(natural_traces[identity], gold[identity]['graph'], matcher, choose)
            record = {'case_id_sha256': hashlib.sha256(identity.encode()).hexdigest(),
                      'scores': scores, 'natural_result_equal': same_results, 'decision_counterfactual': decision}
            write_line(sink, {'id': identity, **record})
            cases_table.append({k: v for k, v in record.items() if k != 'case_id_sha256'})
    result = {
        'scope': 'Historic targeted panel. Frozen B route. Single-turn exact beam/budget treatment. Fixed-list score oracle runs only in grader.',
        'status': 'OBSERVED_WITH_GRADING_ORACLE',
        'cases': len(cases_table), 'by_arm': summaries, 'individual_anonymous': cases_table,
        'restore_equal': sum(r['natural_result_equal']['restore'] for r in cases_table),
        'sham_equal': sum(r['natural_result_equal']['sham'] for r in cases_table),
        'receipt_sha256': {name: checksum(args.panel / name / 'RECEIPT.json') for name in variants},
        'prediction_sha256': {name: row['predictions_sha256'] for name, row in receipt.items()},
        'private_case_index_sha256': checksum(private), 'references_sha256': checksum(ref_path),
        'limits': 'Oracle promotion changes decision input; does not demonstrate naturally recoverable scores. Missing roots in bounded search do not establish missing knowledge.',
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'by_arm': summaries, 'restore_equal': result['restore_equal'],
                      'sham_equal': result['sham_equal']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
