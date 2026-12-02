"""Codex, 2026-12-02. Rebuild development input and label strata from local assets."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
from unicodedata import normalize

from run_research import read_records, write_line, checksum


def compact(text):
    return ''.join(normalize('NFKC',text).split()).strip('。！？!?')


def main():
    opts=ArgumentParser(description=__doc__)
    for opt in ('development','native','out'):
        opts.add_argument('--'+opt,type=Path,required=True)
    args=opts.parse_args()
    counts=Counter()
    sources=[]
    groups=[]
    for name,ip,lp in [
        ('prior_dev',args.development/'prompts.jsonl',args.development/'labels.jsonl'),
        ('native_fit',args.native/'train.prompts.jsonl',args.native/'train.labels.jsonl'),
        ('native_tune',args.native/'dev.prompts.jsonl',args.native/'dev.labels.jsonl'),
    ]:
        sources.append({'source':name,'prompts_sha256':checksum(ip),'labels_sha256':checksum(lp)})
        group={row['id']:row for row in read_records(lp)}
        pairs=list(read_records(ip))
        if set(group)!={row['id'] for row in pairs}:
            raise ValueError('input/label membership differs:'+name)
        groups.append((name,pairs,group))
    args.out.mkdir(exist_ok=False,parents=True)
    already=set()
    with (args.out/'prompts.jsonl').open('x',encoding='utf8',newline='\n') as prompts, \
         (args.out/'labels.jsonl').open('x',encoding='utf8',newline='\n') as labels:
        for name,pairs,group in groups:
            for row in pairs:
                label=group[row['id']]
                text=row['text'] if 'text' in row else row['turns'][0]
                if name=='prior_dev' and not label['references']:
                    continue  # superseded by instrumented all official train/dev projection
                if compact(text) in already:
                    counts[name+'/duplicate']+=1
                    continue
                already.add(compact(text))
                split=label['split'] if name=='prior_dev' else 'fit' if name=='native_fit' else 'tune'
                counts[name+'/'+split]+=1
                if split not in ('fit','tune','calibration') or name=='prior_dev' and not label['references']:
                    raise ValueError('Invalid split in corpus')
                ident=f'{name}/{row["id"]}'
                write_line(prompts,{'id':ident,'text':text})
                write_line(labels,{**label,'id':ident,'split':split,'development_origin':name})
    report={'counts':counts,'sources':sources,'prompts_sha256':checksum(args.out/'prompts.jsonl'),
            'labels_sha256':checksum(args.out/'labels.jsonl'), 'native_test_read':False}
    (args.out/'TRAINING_CUSTODY.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
