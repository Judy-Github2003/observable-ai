"""Codex, 2026-12-02. Score frozen replays from a separate reference process."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
import importlib.util
import json
from pathlib import Path
import sys
from random import Random

from run_research import checksum,read_records,write_line
from train_local import projection_match


def load_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def metric_for_turn(reference,prediction,graph_match, answer_result, fold):
    actual=prediction.get('graph')
    accepted=bool(prediction.get('accepted') if 'accepted' in prediction else (prediction.get('decision') or {}).get('accepted'))
    ref_graph=reference.get('graph')
    checks=Counter()
    if ref_graph:
        if reference.get('legacy_projection') is False:
            checks['structure_only_N']+=1
            checks['structure_only_top1']+=projection_match(ref_graph,prediction.get('top1'),fold,lambda x:x)
        else:
            checks['graph_N']+=1
            checks['generated_unknown']+=prediction.get('generated') is None
            checks['correct_generated']+=any(graph_match(ref_graph,g) for g in prediction.get('generated') or ())
            checks['correct_retained']+=any(graph_match(ref_graph,g) for g in prediction.get('retained') or ())
            checks['correct_top1']+=graph_match(ref_graph,prediction.get('top1'))
            correct=graph_match(ref_graph,actual)
            checks['correct_accepted']+=accepted and correct
            checks['wrong_accepted']+=accepted and not correct
            checks['accepted']+=accepted
            if checks['correct_accepted']:
                checks['stage/accepted']+=1
            elif checks['correct_top1']:
                checks['stage/first_not_accepted']+=1
            elif checks['correct_retained']:
                checks['stage/retained_misranked']+=1
            elif checks['correct_generated']:
                checks['stage/generated_not_retained']+=1
            else:
                checks['stage/missing_observed_correct_root']+=1
    question=reference.get('answer')
    if question and isinstance(question,dict):
        kind=question['mode']
        outcome,passed=answer_result(question,prediction.get('answer'),fold)
        positive=kind=='last_location'
        checks['question_positive_N' if positive else 'question_negative_N']+=1
        checks[outcome]+=1
        checks['question_positive_pass' if positive else 'question_negative_pass']+=passed
        trace=prediction.get('support') or (prediction.get('trace') or {}).get('memory',{})
        checks['question_retrieval_observed']+=bool((trace.get('question') or {}).get('hypotheses'))
    state=prediction.get('state') or {}
    checks['verified_world_writes']+=bool(state.get('verified_world_write'))
    checks['external_actions']+=bool(state.get('external_action'))
    return checks


def receipt_verified(path):
    for candidate in (path.with_name(path.name+'.receipt.json'),path.with_suffix('.run.json')):
        if candidate.is_file():
            receipt=json.loads(candidate.read_bytes())
            expected=receipt.get('prediction_sha256',receipt.get('answer_sha256'))
            if checksum(path)!=expected:
                raise ValueError('Prediction artifact hash mismatch')
            return receipt
    raise FileNotFoundError('No prediction receipt for '+str(path))


def paired_interval(pairs, samples=1000):
    if not pairs:
        return None
    rand=Random(984024)
    size=len(pairs)
    p=[(sum(pairs[rand.randrange(size)] for _ in range(size)))/size for _ in range(samples)]
    p.sort()
    return {'N':size,'delta':sum(pairs)/size,'paired_bootstrap_95pct':[p[25],p[975]]}


def main():
    p=ArgumentParser(description=__doc__)
    for opt in ('fda','references','old-score','out'):
        p.add_argument('--'+opt,type=Path,required=True)
    p.add_argument('--mode',choices=('legacy','challenge','fresh'),default='legacy')
    p.add_argument('--challenge-comparator',type=Path)
    p.add_argument('--expected-reference-sha256',required=True)
    p.add_argument('--arm',nargs='+',action='append',required=True)
    args=p.parse_args()
    if checksum(args.references)!=args.expected_reference_sha256:
        raise ValueError('Reference hash differs')
    sys.path.insert(0,str(args.fda/'frozen/research/semantic-conversion-01/benchmark'))
    from freeze import fold
    from score import full,normalize_operator
    old=load_module('sl01_score_frozen',args.old_score)
    if args.mode=='challenge':
        sys.path.insert(0,str(args.challenge_comparator.parent))
        challenge=load_module('ss02_frozen_metrics',args.challenge_comparator)
        def match(ref,actual):
            return challenge.match(ref,actual)
    else:
        def match(ref,actual):
            return projection_match(ref,actual,fold,normalize_operator) if args.mode=='fresh' else full(ref,actual)
    gold={row['id']:row for row in read_records(args.references)}
    final={}
    individual={}
    confidence={}
    private_path=args.out.with_suffix('.private.jsonl')
    with private_path.open('x',encoding='utf8',newline='\n') as sink:
        for arm_entry in args.arm:
            arm,*shards=arm_entry
            totals=Counter()
            strata=defaultdict(Counter)
            seen={}
            scored_ranks=[]
            receipts=[]
            for shard in map(Path,shards):
                receipts.append(receipt_verified(shard))
                for row in read_records(shard):
                    if row['id'] in seen:
                        raise ValueError('Duplicated evaluation prediction')
                    label=gold[row['id']]
                    ref=label['reference']
                    checks=Counter()
                    if 'turns' in ref:
                        pairs=zip(ref['turns'],row['turns'],strict=True)
                    else:
                        pairs=[(ref,row['turns'][-1])]
                    for j,(reference,pred) in enumerate(pairs):
                        grades=metric_for_turn(reference,pred,match,old.answer_result,fold)
                        checks.update(grades)
                        if grades['graph_N'] and pred.get('top1'):
                            scores=pred.get('scores') or [pred.get('result_score')]
                            value=scores[0]
                            margin=(pred.get('decision') or {}).get('margin',pred.get('margin'))
                            if isinstance(value,(float,int)):
                                scored_ranks.append((value,margin if isinstance(margin,(float,int)) else 0.,
                                                     str(row['id'])+'/'+str(j),bool(grades['correct_top1'])))
                    totals.update(checks)
                    for name in ('group','source','stratum'):
                        field=label.get(name)
                        if isinstance(field,str):
                            strata[name+'/'+field].update(checks)
                    seen[row['id']]=checks
                    write_line(sink,{'id':row['id'],'arm':arm,'score':checks})
            if seen.keys()!=gold.keys():
                raise ValueError('Incomplete frozen exam scope')
            individual[arm]=seen
            confidence[arm]=sorted(scored_ranks,key=lambda r:(-r[0],-r[1],r[2]))
            final[arm]={'cases':len(seen),'totals':totals,'strata':strata,'replay_receipts':receipts}
    pairs={}
    baseline=individual[next(iter(individual))]
    for arm,replay in list(individual.items())[1:]:
        pairs[arm]={}
        for metric,eligible in (('correct_retained','graph_N'),('correct_top1','graph_N'),('correct_accepted','graph_N'),
                                ('wrong_accepted','graph_N'),('question_positive_pass','question_positive_N')):
            changes=[candidate[metric]-baseline[ident][metric] for ident,candidate in replay.items() if candidate[eligible]]
            pairs[arm][metric]={'paired_interval':paired_interval(changes),'gains':sum(v>0 for v in changes),'losses':sum(v<0 for v in changes)}
    cap=min(min(len(rows) for rows in confidence.values()),
            sum(item['accepted'] for item in baseline.values()))
    common={arm:{'selected':cap,'correct':sum(row[3] for row in rows[:cap]),
                 'wrong':sum(not row[3] for row in rows[:cap])} for arm,rows in confidence.items()}
    public={'descriptive_matched_acceptance_by_top_score':common,'mode':args.mode,'reference_sha256':checksum(args.references),'score_frozen_sha256':checksum(args.old_score),
            'cases':len(gold),'arms':final,'pairs_against_first':pairs,'case_output_sha256':checksum(private_path)}
    args.out.write_text(json.dumps(public,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({a:r['totals'] for a,r in final.items()},ensure_ascii=False))


if __name__=='__main__':
    main()
