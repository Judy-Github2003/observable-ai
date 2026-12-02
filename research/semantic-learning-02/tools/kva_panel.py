"""Codex, 2026-12-02. Construct the preregistered development-only KVA panel."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from unicodedata import normalize
from run_research import read_records,write_line,checksum


def hashkey(key):
    return sha256(('SL02 mechanism panel|'+key).encode()).hexdigest()


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('dev','fda-local','historical','native-oracle','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args()
    cases={r['id']:r for r in read_records(a.dev/'prompts.jsonl')}
    standards={r['id']:r for r in read_records(a.dev/'labels.jsonl')}
    decisions={r['id']:r['failure_frontier'] for r in read_records(a.fda_local)}
    used={normalize('NFKC',r['text']).strip('。！？?!') for r in read_records(a.native_oracle)}
    scores={}
    selected=[]
    stats=Counter()
    for key in sorted(decisions,key=hashkey):
        label=standards[key]
        if label['split'] not in ('fit','tune') or not label['references']:
            continue
        group=decisions[key]
        shape=normalize('NFKC',cases[key]['text']).strip('。！？?!')
        if shape in used or stats['graph/'+group]>=36 or group.startswith('CORRECT') and stats['graph/positive']>=24:
            continue
        positives=group=='CORRECT_ACCEPTED'
        failures=sum(v for k,v in stats.items() if k.startswith('graph/') and k!='graph/positive')
        if not positives and failures>=156:
            continue
        stats['graph/positive' if positives else 'graph/'+group]+=1
        selected.append({'id':key,'turns':[cases[key]['text']]})
        scores[key]={'id':key,'group':group,'reference':{'graph':label['references'][0]}}
        used.add(shape)
    if sum(v for k,v in stats.items() if k!='graph/positive')!=156 or stats['graph/positive']!=24:
        raise ValueError('Incomplete graph allocation')
    cas={r['id']:r for r in read_records(a.historical/'inputs.jsonl')}
    for row in sorted(read_records(a.historical/'references.jsonl'),key=lambda r:hashkey(r['id'])):
        ref=row['reference']
        last=ref.get('turns',[ref])[-1]
        answer=last.get('answer',{})
        if answer.get('mode') not in ('last_location','unknown'):
            continue
        key='dialogue/'+answer['mode']
        if stats[key]>=24:
            continue
        ident='dialogue/' + row['id']
        selected.append({'id':ident,'turns':cas[row['id']]['turns']})
        scores[ident]={'id':ident,'group':key,'reference':{'answer':answer}}
        stats[key]+=1
    a.out.mkdir(exist_ok=False,parents=True)
    for path,values in [(a.out/'prompts.jsonl',selected),(a.out/'labels.jsonl',scores.values())]:
        with path.open('x',encoding='utf8',newline='\n') as f:
            for row in values:
                write_line(f,row)
    receipt={'counts':stats,'prompts_sha256':checksum(a.out/'prompts.jsonl'),
             'reference_sha256':checksum(a.out/'labels.jsonl'),
             'scope':'FDA observed developmental stage-stratified sample and exposed dialogue; no sealed items'}
    (a.out/'manifest.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=='__main__':
    main()
