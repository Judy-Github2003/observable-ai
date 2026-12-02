"""Codex, 2026-12-02. Publish reproducible aggregates from frozen SL02 evidence."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from run_research import checksum,read_records


def publish(path,payload):
    path.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


def get(path):
    return json.loads(path.read_bytes())


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--private',type=Path,required=True)
    parser.add_argument('--public',type=Path,required=True)
    a=parser.parse_args()
    selection=get(a.private/'TRAINING_SELECTION.json')
    rows=[]
    for epoch in range(1,5):
        card=get(a.private/f'training/epoch{epoch}.json')
        fit=card['round']-1
        native=Counter()
        index=a.private/f'training/epoch{epoch}.private-cases.jsonl'
        for record in read_records(index):
            if not record['id'].startswith(('native_fit/','native_tune/')):
                continue
            group=record['split']
            score=record['score']
            native[group+'/prompts']+=1
            native[group+'/prompts_with_role_reference_path']+=bool(score.get('roles/OK'))
            native[group+'/prompts_with_aligned_but_missing_gold']+=bool(score.get('roles/NO_REFERENCE_ASSIGNMENT'))
        weighted=card['optimizers']
        rows.append({'measured_checkpoint':fit,'raw_replays':card['cases'],'raw_label_sha256':card['labels_sha256'],
                     'epochs_parameters_updated':bool(card['changed_parameters']),
                     'learning_groups_with_nonzero_gradient':card['cases_with_gradient'],
                     'changed_parameters':card['changed_parameters'],'native_cases':native,
                     'replays':card['replays'],'objective_scope':card['gradient_scope'],'by_split':card['by_split'],
                     'private_case_summary_sha256':card['private_case_summary_sha256'],
                     'optimizer_state_identity':{k:v['sha256'] for k,v in weighted.items()},
                     'measured_epoch_file_sha256':checksum(a.private/f'training/epoch{epoch}.json')})
    data={'task':'SL02','training_custody':get(a.private/'corpus-expanded/TRAINING_CUSTODY.json'),
          'rounds':rows,'selection':selection,'parameter_updates':sum(row['epochs_parameters_updated'] for row in rows),
          'candidate_regeneration_replays':sum(row['raw_replays'] for row in rows),
          'sealed_labels_seen_by_training':False,
          'objective_distinction':'captured lexical and role search domains are finite. EBP is exact for the certified role subforest. Global beam and candidate generation are evaluated by raw input replay.',
          'private_path':'build/semantic-learning-02/private/training/'}
    publish(a.public/'TRAINING_LEDGER.json',data)
    publish(a.public/'NATIVE_FUNNEL.json',{'compiled_train_dev_test':get(a.private/'b/expanded/NATIVE_FUNNEL.json'),
         'fda_causal_68':get(a.private/'r00-native-final/NATIVE_FACTORIAL.json'),
         'candidate_positive_local_role_domains':rows[-1]['native_cases'],
         'source_and_runtime_evidence':'evidence/B_SOURCE_EVIDENCE.json'})
    shutil_kva=get(a.private/'KVA_REPORT.json')
    publish(a.public/'KVA_REPORT.json',shutil_kva)
    ablation=a.private/'weight-comparison/FIT_ABLATION.json'
    if ablation.is_file():
        publish(a.public/'evidence/FIT_ABLATION.json',get(ablation))
    publish(a.public/'INTERVENTIONS.json',{'native_68_actual_factorial':get(a.private/'r00-native-final/NATIVE_FACTORIAL.json'),
             'native_validation_first_failure':'evidence/R00_NATIVE_FIRST_FAILURE.json',
             'a_source_on_off_restore':'evidence/A_NOMINAL_AGGREGATE.json',
             'd_pressure_and_restore':'evidence/D_COMMITMENT_AGGREGATE.json',
             'kva':{'sizes':shutil_kva['sizes'],'restored':shutil_kva['restore_assessments'],
                    'stock':shutil_kva['per_arm']['stock'],'ABCD':shutil_kva['per_arm']['ABCD']},
             'weight_ablation':'evidence/FIT_ABLATION.json' if ablation.is_file() else None,
             'cohorts':{'targeted_development_graph_failures_distinct':156,'targeted_official_train_native_occurrences':68,
                        'targeted_graph_positive_controls':24,'historical_dialogue_in_kva':48},
             'scope':'Source slot diagnostics, independent code-switch interventions and source ablation are scoped reports. Full oracle graphs never enter normal prediction.'})
    print(json.dumps({'measurements':len(rows),'replays':data['candidate_regeneration_replays'],
                      'native_fit_reference_present':rows[-1]['native_cases']},ensure_ascii=False))


if __name__=='__main__':
    main()
