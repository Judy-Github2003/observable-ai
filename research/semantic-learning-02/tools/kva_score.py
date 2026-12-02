"""Codex, 2026-12-02. Exact staged utility and restores across the 16 actual arms."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from itertools import combinations
import json
from pathlib import Path
import sys

from grade_research import load_module,metric_for_turn,receipt_verified
from run_research import checksum,read_records,write_line
from train_local import projection_match
from sl02.runtime import connect_fda


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('fda','panel','replays','old-score','out'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    frozen=connect_fda(a.fda)
    sys.path.insert(0,str(frozen/'research/semantic-learning-01'))
    sys.path.insert(0,str(frozen/'research/semantic-conversion-01/benchmark'))
    from sl01.kva_exact import attribute
    from freeze import fold
    from score import normalize_operator
    from fda.core import digest
    from fda.interventions import Replay, assess
    from fda.consumers import kva_export
    old=load_module('sl01_score_frozen',a.old_score)
    groups=('A','B','C','D')
    cells={''.join(subset) or 'stock':tuple(subset)
           for n in range(5) for subset in combinations(groups,n)}
    source={}
    runtime_cost={}
    inputs=json.loads((a.panel/'manifest.json').read_bytes())
    if checksum(a.panel/'labels.jsonl')!=inputs['reference_sha256']:
        raise ValueError('Frozen mechanism reference SHA mismatch')
    for label in (*cells,'restore','sham'):
        path=a.replays/(label+'.jsonl.gz')
        receipt=receipt_verified(path)
        if receipt['input_sha256']!=inputs['prompts_sha256']:
            raise ValueError('Counterfactual request membership changed')
        runtime_cost[label]=receipt['timing']['off']
        source[label]={row['id']:row for row in read_records(path)}
    metrics=('correct_generated','correct_retained','correct_top1','correct_accepted','wrong_accepted',
             'correct_positive','wrong_positive','correct_unknown')
    summaries=defaultdict(Counter)
    totals=defaultdict(Counter)
    transitions=defaultdict(Counter)
    restored=Counter()
    group_sizes=Counter()
    aid=a.out.with_suffix('.private.jsonl')
    with aid.open('x',encoding='utf8',newline='\n') as sink:
        for label in read_records(a.panel/'labels.jsonl'):
            ident=label['id']
            scope='dial' if 'answer' in label['reference'] else 'graph'
            group_sizes[scope]+=1
            invariant=digest([ident,inputs['prompts_sha256'],inputs['reference_sha256'],'b',2048])
            records={key:source[key][ident] for key in source}
            values={key:metric_for_turn(label['reference'],records[key]['turns'][-1],
               lambda exp,got:projection_match(exp,got,fold,normalize_operator),old.answer_result,fold) for key in records}
            for cell in values:
                totals[cell].update(values[cell])
            def entry(cell,factors,metric):
                score=int(values[cell][metric]>0)
                return Replay(ident,invariant,factors,bool(score),float(1-score),digest(records[cell]),
                              'SL02:KVA:'+cell)
            metric='correct_accepted' if scope=='graph' else ('correct_positive' if label['reference']['answer']['mode']=='last_location' else 'correct_unknown')
            bas=entry('stock',(),metric)
            res=entry('restore',(),metric)
            sham=entry('sham',('sham',),metric)
            actual=[entry(cell,cells[cell],metric) for cell in cells]
            directly=assess(bas,actual[-1],res,sham=sham)
            restored[directly['status']]+=1
            export=kva_export(actual,groups,restored=res,sham=sham,value='target_pass')
            for metric in metrics:
                vals={frozenset(factors):values[key][metric] for key,factors in cells.items()}
                at=attribute(groups,vals)
                for factor,number in at['shapley'].items():
                    summaries[scope+'/'+metric]['shapley/'+factor]+=number
                for factor,number in at['interaction'].items():
                    summaries[scope+'/'+metric]['interaction/'+factor]+=number
                transitions[scope+'/'+metric][f'{int(vals[frozenset()])}->{int(vals[frozenset(groups)])}']+=1
            write_line(sink,{'id':ident,'grades':values,'fda':export,'restore_assessment':directly})
    report={'groups':groups,'sizes':group_sizes,'per_arm':totals,'real_curves':runtime_cost,'transitions':transitions,
            'shapley_and_interactions_sums':summaries,'restore_assessments':restored,'panel':inputs,
            'private_index_sha256':checksum(aid),'note':'exact per-case paired 16-cell utilities, no use of independent exam; cost summarized per arm'}
    a.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps({'sizes':group_sizes,'restored':restored,'stock':totals['stock'],'ABCD':totals['ABCD']},ensure_ascii=False))


if __name__=='__main__':
    main()
