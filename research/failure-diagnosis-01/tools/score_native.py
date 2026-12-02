"""Codex, 2026-12-02. Offline evaluator for native span labels and FDA lexical trace."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda.local import role_domain
from tools.run_live import dump, file_hash, records


def events(trace, stage, code=None, *, first_parse=False):
    detail = trace['private_detail']
    for row in trace['recorder']['events']:
        if row['stage'] == stage and (code is None or row['code'] == code):
            data = detail[row['event_id']]
            if not first_parse or data['parse'] == 1:
                yield data


def compact_span(raw_span, offsets):
    if raw_span is None:
        return None
    lo, hi = raw_span
    hits = [index for index, old in enumerate(offsets) if lo <= old < hi]
    if hits and offsets[hits[0]] == lo and offsets[hits[-1]] + 1 == hi:
        return [hits[0],hits[-1]+1]
    return None


def score(trace, labels):
    counts, found = Counter(), []
    axes = trace['recorder']
    offsets = next(events(trace,'input','ORIGINAL_TO_COMPACT',first_parse=True), {}).get('data',{}).get('raw_offsets')
    anchors = [r for event in events(trace,'predicate','ANCHOR_SCAN',first_parse=True) for r in event['data']]
    layouts = [evt['data'] for evt in events(trace,'constraints','AFTER_CONSTRAINT_FILTER',first_parse=True)]
    relevant_limits = ('argument','binding','search','lexical')
    counts['replayed_sentences'] = 1
    counts['capture_cap_inputs'] = bool(axes['dropped'])
    counts['search_or_lexical_limit_inputs'] = bool(set(axes['limits']).intersection(relevant_limits))
    for occurrence in labels:
        if not occurrence['roles']:
            continue
        counts['occurrences_with_projectable_roles'] += 1
        anchor = compact_span(occurrence['raw_span'],offsets or [])
        predicate = occurrence['predicate']
        anchor_hit = bool(anchor and any(r['span']==anchor and r['frame']==predicate for r in anchors))
        counts['anchors_same_position_and_identity_observed'] += anchor_hit
        outcomes=[]
        for role in occurrence['roles']:
            counts['projectable_roles'] += 1
            role_span = compact_span(role['span'],offsets or [])
            if not role_span or not anchor:
                view={'state':'UNKNOWN','reason':'OFFSET_PROFILE_UNVERIFIED'}
            else:
                view=role_domain(layouts,frame_id=predicate,role_id=role['role'],anchor=anchor,
                                 expected_span=role_span, visibility='BOUNDED',
                                 offset_profile='fda.sl01.raw-codepoint-map.v1',
                                 actual_offset_profile='fda.sl01.raw-codepoint-map.v1')
            counts[view['reason']] += 1
            counts['matching_role_span_in_selected_assignment_observed'] += bool(view.get('selected_matching_observed'))
            outcomes.append({**role,'observation':view})
        found.append({'predicate':predicate,'anchor':anchor,'anchor_observed':anchor_hit,'roles':outcomes})
    return counts, found


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('native',type=Path)
    args=p.parse_args()
    base=args.native
    publication=json.loads((base/'conversion.json').read_bytes())
    for split, report in publication['raw_split_audit'].items():
        members=base/f'{split}.private.jsonl'
        trace=base/f'{split}-replay'/'trace.jsonl.gz'
        receipt=json.loads(trace.with_name('receipt.json').read_bytes())
        if file_hash(members) != report['membership_sha256'] or file_hash(trace) != receipt['capture_sha256']:
            raise ValueError('Native labels or trace SHA mismatched')
        native={row['id']:row['observations'] for row in records(members)
                if any(o['roles'] for o in row['observations'])}
        counts=Counter()
        remaining=set(native)
        member_path=base/f'{split}.role-evidence.private.jsonl'
        with member_path.open('x',encoding='utf-8',newline='\n') as out:
            for row in records(trace):
                identity=row['recorder']['case_id']
                remaining.remove(identity)
                stages,evidence=score(row,native[identity])
                counts.update(stages)
                out.write(dump({'id':identity,'stages':stages,'evidence':evidence})+'\n')
        if remaining or counts['projectable_roles'] != report['counts']['role_span_side_compatible']:
            raise ValueError('Native role/case coverage differs')
        report.update(actual_local_replay=dict(counts), role_evidence_sha256=file_hash(member_path),
                      parser_receipt=receipt)
    (base/'conversion-with-replay.json').write_text(json.dumps(publication,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for key, v in publication['raw_split_audit'].items():
        print(key,dump(v['actual_local_replay']))


if __name__ == '__main__':
    main()
