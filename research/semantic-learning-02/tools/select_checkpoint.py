"""Codex, 2026-12-02. Freeze a checkpoint using development and calibration only."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from run_research import checksum, read_records


def summary(path):
    data=json.loads(path.read_bytes())
    tune=data['by_split']['tune/prior_dev']
    calib=data['by_split']['calibration/prior_dev']
    return {'measured_round':data['round']-1,'path_sha256':checksum(path),
            'tune_N':tune['cases'],'calibration_N':calib['cases'],
            'tune_retained':tune['correct_retained'],'tune_top1':tune['correct_top1'],
            'tune_correct':tune['correct_accepted'],'tune_wrong':tune['wrong_accepted'],
            'calibration_correct':calib['correct_accepted'],'calibration_wrong':calib['wrong_accepted'],
            'role_positive_fit_native':data['by_split']['fit/native_fit'].get('roles/OK',0)}


def unchanged(old,new):
    a={row['id']:row for row in read_records(old)}
    stats=Counter()
    for row in read_records(new):
        orig=a.pop(row['id'])
        stats.update([row['split']+'/N'])
        for name in ('candidate_sha256','root_identity_sha256','generated_sha256'):
            stats[row['split']+'/'+name+'_changed']+=orig[name]!=row[name]
    if a:
        raise ValueError('Training regeneration membership differs')
    return stats


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--training',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--receipt',type=Path,required=True)
    a=p.parse_args()
    paths=[a.training/f'epoch{i}.json' for i in range(1,5)]
    series=[summary(path) for path in paths]
    limit=series[0]['calibration_wrong']
    eligible=[r for r in series if r['calibration_wrong']<=limit]
    winner=max(eligible,key=lambda r:(r['tune_retained'],r['tune_top1'],r['tune_correct'],-r['tune_wrong'],-r['measured_round']))
    w=winner['measured_round']
    params={} if not w else json.loads(paths[w-1].read_bytes())
    payload={kind:params.get(kind,{}) for kind in ('event_weights','role_weights','root_weights')}
    a.output.write_text(json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf8')
    receipt={'train_runs':series,'chosen':winner,'weight_sha256':checksum(a.output),
             'selection_policy':'maximize held development correct-retained, then top1 and correct acceptance, then fewer tune wrong accepts. Calibration wrong count <= E0. Ties prefer earlier.',
             'compared_to_no_update':[unchanged(paths[0].with_suffix('.private-cases.jsonl'),path.with_suffix('.private-cases.jsonl'))
                                       for path in paths[1:]],'sealed_results_read':False,
             'selection_stage_notice':'candidate and generated digests are order-sensitive; top1 is separately compared'}
    a.receipt.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=='__main__':
    main()
