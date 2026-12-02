"""Codex, 2026-12-02. Assemble published aggregates and a local evidence catalog."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fda.taxonomy import TAXONOMY
from tools.run_live import dump, file_hash, records


BUCKETS = {
    'development_live': ('local-dev/LOCAL_STAGE_CENSUS.json','live-dev/receipt.json'),
    'historical_live': ('local-historical/LOCAL_STAGE_CENSUS.json','live-historical/receipt.json'),
    'challenge_live': ('local-challenge/LOCAL_STAGE_CENSUS.json','live-challenge/receipt.json'),
    'native': ('native/conversion-with-replay.json','native/handoff-final.private.receipt.json'),
    'graph': ('graph/census-pinned/GRAPH_CENSUS.json','graph/score-pinned/GRAPH_INTERVENTIONS.json'),
    'dialogue': ('dialogue/run03/DIALOGUE_DIAGNOSIS.json',),
}
PRIVATE_INDEX = (
    'graph/census-pinned/CAUSE_EVIDENCE_GRAPH.jsonl',
    'graph/score-pinned/GRAPH_INTERVENTION_EVIDENCE.jsonl',
    'local-dev/CAUSE_EVIDENCE_LOCAL.private.jsonl', 'local-historical/CAUSE_EVIDENCE_LOCAL.private.jsonl',
    'local-challenge/CAUSE_EVIDENCE_LOCAL.private.jsonl', 'dialogue/run03/cause_evidence.jsonl',
    'native/old_screen.private.jsonl', 'native/train.private.jsonl', 'native/dev.private.jsonl',
    'native/test.private.jsonl', 'native/train.role-evidence.private.jsonl', 'native/dev.role-evidence.private.jsonl',
    'native/test.role-evidence.private.jsonl', 'native/handoff-final.private.jsonl',
)


def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--private',type=Path,required=True)
    p.add_argument('--public',type=Path,required=True)
    p.add_argument('--index-out',type=Path,required=True)
    args=p.parse_args()
    reports={key:[json.loads((args.private/name).read_bytes()) for name in paths] for key,paths in BUCKETS.items()}
    file_catalog={}
    for name in PRIVATE_INDEX:
        path=args.private/name
        file_catalog[name]={'sha256':file_hash(path),'bytes':path.stat().st_size}
    with args.index_out.open('x',encoding='utf8',newline='\n') as index:
        for name,row in file_catalog.items():
            path=args.private/name
            count=0
            for lineno,item in enumerate(records(path),1):
                ident=item.get('case_id',item.get('id',item.get('unit_id')))
                index.write(dump({'evidence_file':name,'line':lineno,'case_id':ident,'turn':item.get('turn'),
                    'arm':item.get('arm'),'cohort':item.get('cohort',item.get('source_scope')),
                    'evidence_file_sha256':row['sha256']})+'\n')
                count+=1
            row['rows']=count
    graph,experiment=reports['graph']
    dialogue,=reports['dialogue']
    support=experiment['source_aware_cause_support_nonexclusive']
    reason={code:{'technical_name':name,'description_zh':zh,'validated_scopes':{}}
            for code,(name,zh) in TAXONOMY.items()}
    reason['F12']['validated_scopes']['graph_stratified_panel_450']=support['F12']
    reason['F15']['validated_scopes']['graph_stratified_panel_450']=support['F15']
    reason['F16']['validated_scopes']['historical_correction_regressions_16']=10
    reason['F10']['validated_scopes']['forced_wrong_graph_negative_controls_128']=18
    reason['F03']['observed_missing_surface_mapping_occurrences']={split:v['counts']['predicate_occurrences']-
        v['counts']['predicate_form_has_teacher_contract'] for split,v in reports['native'][0]['raw_split_audit'].items()}
    reason['F13']['actual_vector_and_offset_collisions']={
        'development_W1':{'eligible':61,'observed':0},'historical_strict_SL01':{'eligible':5,'observed':0}}
    reason['UNLOCALIZED']['unique_primary_cause_unidentified']={
        k:v.get('cause/UNLOCALIZED',0) for k,v in graph['totals'].items() if k in (
          'development/W0/strict','development/W1/strict','historical_custody/SL01/strict','challenge/SL01/strict')}
    reason['UNLOCALIZED']['unique_primary_cause_unidentified'].update(historical_positive_dialogue=181,
        historical_39_dialogue_failures=22)
    # Use a stable public data receipt. Per-unit hashes and membership remain local.
    data={'schema_version':'fda.research.census.v1','task':'FDA-01','scope':'historical diagnostics; cohorts can overlap',
          'reason_census':reason,'by_observed_stage':{key:reports[key][0] for key in BUCKETS if key.endswith('_live')},
          'frozen_graph_counts':graph['totals'],'dialogue_scope_sizes':dialogue['scope_sizes'],
          'dialogue_archive_parity':{k:v['archive_parity'] for k,v in dialogue['cohorts'].items()},
          'private_evidence_index':{'sha256':file_hash(args.index_out),'shards':file_catalog,
             'rows_are_scoped_observations_not_distinct_requests':sum(v['rows'] for v in file_catalog.values())},
          'interpretation':'Empty validated_scopes means no distinct causal estimate, not zero prevalence. Effective effects are nonexclusive; includes a negative stress cohort separately.'}
    write(args.public/'FAILURE_CENSUS.json',data)
    write(args.public/'evidence'/'LIVE_RECEIPTS.json',{key:reports[key][1] for key in BUCKETS if key.endswith('_live')})
    write(args.public/'evidence'/'SOURCE_CONVERSION.json',{'conversion':reports['native'][0],
                                                          'handoff':reports['native'][1]})
    print(dump({'private_observation_index_rows':data['private_evidence_index']['rows_are_scoped_observations_not_distinct_requests'],
                'file_catalog_entries':len(file_catalog),'unique_primaries':reason['UNLOCALIZED']}))


if __name__ == '__main__':
    main()
