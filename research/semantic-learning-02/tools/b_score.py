"""Codex, 2026-12-02. Compare exact local AS-SRL spans after label-free replay."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from gzip import open as gzip_open
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.audit_native import hash_file


def rows(path):
    opener=gzip_open if path.suffix=='.gz' else open
    with opener(path,'rt',encoding='utf8') as stream:
        for line in stream:
            yield json.loads(line)


def references(labels):
    groups=defaultdict(dict)
    for label in labels:
        key=(label['predicate'],tuple(label['anchor']),tuple(label['clause']))
        role=label['role']
        ref=tuple(label['span']), label['references'][0]['name']
        if role in groups[key] and groups[key][role]!=ref:
            groups[key][role]=None
        else:
            groups[key][role]=ref
    return groups


def compare(labels, raw):
    events=raw['training']['local']
    groups=references(labels)
    slots_by_key=defaultdict(list)
    domains_by_key=defaultdict(list)
    local_graphs_by_key=defaultdict(list)
    for event in events:
        step=event['event']
        data=event['data']
        key=(data.get('frame',data.get('predicate')),tuple(data.get('anchor',())))
        if step=='sl02_layout' and 'slots' in data:
            slots_by_key[key].append((event['span'],data))
        elif step=='sl02_event' and 'slots' in data:
            local_graphs_by_key[key].append((event['span'],data))
        elif step=='constraints' and 'domains' in data:
            domains_by_key[key].append(data)
    stats=Counter()
    for (frame,anchor,clause),roles in groups.items():
        stats['projection_references']+=1
        if not all(roles.values()):
            stats['inconsistent_same_anchor_reference']+=1
            continue
        key=(frame,anchor)
        stats['matches_frame_and_anchor_some_constraint']+=bool(domains_by_key[key])
        scoped=[d for bounds,d in slots_by_key[key] if tuple(bounds)==clause]
        stats['scoped_layouts_observed']+=bool(scoped)
        def matches_layout(data):
            actual={k:tuple(span) for k,span in data['slots']}
            return all(actual.get(name)==span for name,(span,_) in roles.items())
        matching=[d for d in scoped if matches_layout(d)]
        stats['same_frame_anchor_clause_joint_slot_spans']+=bool(matching)
        good_supervision_domains=set()
        any_matching_domain=False
        all_matching_in_one_layout=False
        for domain in domains_by_key[key]:
            joint=set()
            for role,(span,value) in roles.items():
                if any(tuple(d.get('span') or ())==span and d['graph'].get('name')==value
                       for d in domain['domains'].get(role,())):
                    joint.add(role)
            any_matching_domain|=bool(joint)
            all_matching_in_one_layout|=len(joint)==len(roles)
            good_supervision_domains.update(joint)
        stats['at_least_one_exact_slot_candidate']+=any_matching_domain
        stats['joint_role_candidates_same_observed_layout']+=all_matching_in_one_layout
        stats['exact_role_candidates']+=len(good_supervision_domains)
        stats['supervisable_roles']+=len(roles)
        graph_rows=[v for bounds,v in local_graphs_by_key[key] if tuple(bounds)==clause and matches_layout(v)]
        stats['file_scope_compared_event']+=bool(graph_rows)
        def correct_local(row):
            bindings=row['graph'].get('roles',{})
            return all(bindings.get(name,{}).get('name')==value for name,(_,value) in roles.items())
        stats['joint_same_scope_and_role_values_local_graph']+=any(map(correct_local,graph_rows))
    stats['parse_cases']+=1
    stats['observer_cap_inputs']+=bool(raw['training']['parents'])
    return stats


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--labels',required=True,type=Path)
    p.add_argument('--replay',nargs='+',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    labels={o['id']:o['local_labels'] for o in rows(args.labels)}
    tally=Counter();seen=set()
    known=[]
    for part in args.replay:
        receipt=json.loads(part.with_suffix(part.suffix+'.receipt.json').read_bytes())
        if hash_file(part)!=receipt['prediction_sha256']:
            raise ValueError('prediction output does not match actual runtime SHA')
        for found in rows(part):
            ident=found['id']
            if ident in seen:
                raise ValueError('duplicate replay across shards')
            seen.add(ident)
            tally.update(compare(labels[ident],found))
        known.append({"arm":receipt['arm'],"prediction_sha256":receipt['prediction_sha256'],
                      "input_sha256":receipt['input_sha256'],"cases":receipt['cases'],"timing":receipt['timing'],
                      "socket_attempts":receipt['socket_attempts']})
    if seen!=set(labels):
        raise ValueError('scope differs from comparable local input list')
    payload={'counts':dict(tally),'local_labels_sha256':hash_file(args.labels),'receipts':known,
             'scope':'Existing frozen FDA domains must match compact predicate anchor and value/span. SL02 local candidates additionally match exact audited envelope. No full-graph gold provided.'}
    with args.output.open('x',encoding='utf8') as out:
        json.dump(payload,out,ensure_ascii=False,indent=2)
    print(json.dumps(tally,ensure_ascii=False))


if __name__=='__main__':
    main()
