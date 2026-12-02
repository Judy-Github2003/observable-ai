"""Offline AS-SRL coverage audit. No prediction input receives gold roles.
Outputs occurrence projections privately, never a runtime lookup table.
"""
import argparse, hashlib, json, sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sl02.native import Mapping, project, occurrence_id
PINS={'train':'9914f7bd5f00a1e1bb37ffed0278bf76585b2d28dfe6ebe99fa9b095affdfd8a','dev':'5795b6b92c8ae89fc5aca39ad144e212b4fe9fcf8b60fbd1ba68884b19ae5bef','test':'f2fcc6caaf781655fb5455e5ed99106f227d11d48b84532cd6ed378b159f1a76'}
LICENSE='c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4'
def hash_file(path):
    h=hashlib.sha256()
    with path.open('rb') as fp:
        for block in iter(lambda:fp.read(1<<20),b''):h.update(block)
    return h.hexdigest()
def records(path):
    with path.open(encoding='utf-8-sig') as f:
        first=next((c for c in iter(lambda:f.read(1),'') if not c.isspace()),'');f.seek(0)
        if first=='[': yield from json.load(f)
        else:
            for line in f:
                if line.strip():yield json.loads(line)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True,type=Path);p.add_argument('--mappings',required=True,type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--splits',nargs='+',choices=tuple(PINS),default=['train'])
    a=p.parse_args()
    if hash_file(a.source/'LICENSE')!=LICENSE:raise ValueError('license pin mismatch')
    mappings=[Mapping(**{**r,'roles':tuple(tuple(pair) for pair in r['roles'])}) for r in json.loads(a.mappings.read_text(encoding='utf-8'))]
    for split in a.splits:
        path=a.source/f'aishell_srl_{split}_data_audio.json'
        if hash_file(path)!=PINS[split]:raise ValueError('source hash mismatch: '+split)
    a.out.mkdir(parents=True,exist_ok=False);report={'mapping_sha256':hash_file(a.mappings),'splits':{}}
    for split in a.splits:
        path=a.source/f'aishell_srl_{split}_data_audio.json';totals=Counter();forms=Counter();unmapped=Counter()
        out=a.out/(split+'.private.jsonl')
        with out.open('x',encoding='utf-8') as f:
            for i,row in enumerate(records(path)):
                totals['sentences']+=1
                for j,o in enumerate(row['srl']):
                    cnt,labels=project(row['sentence'],o,mappings,split=split);totals.update(cnt);forms[o['pred']]+=1
                    if not cnt['mapped_form']:unmapped[o['pred']]+=1
                    f.write(json.dumps({'id':occurrence_id('AS-SRL',split,i,j),'native_id':row['id'],'alternatives':labels},ensure_ascii=False)+'\n')
        report['splits'][split]={'counts':dict(totals),'surface_forms':len(forms),'unmapped_forms':len(unmapped),'private_sha256':hash_file(out),'train_priority':unmapped.most_common(200) if split=='train' else None}
    (a.out/'aggregate.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
