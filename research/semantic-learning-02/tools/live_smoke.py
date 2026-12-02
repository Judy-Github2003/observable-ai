"""Run the real public reference probes with paired frozen and extended engines."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sl02.live import extend

def main():
    p=argparse.ArgumentParser();p.add_argument('--fda-extract',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.fda_extract/'fda-task'))
    from adapters.live import load_engine
    root=a.fda_extract/'frozen'
    base=load_engine(root/'research',checkpoint=root/'checkpoint.json')
    new=extend(load_engine(root/'research',checkpoint=root/'checkpoint.json'),nominal=True,predicates=True,layouts=True,commitment=True)
    texts=['老师选购了一本书。','企业设立海外研发部门。','老师购买了备用设备。','小红把苹果放进盒子。','盒子在教室。']
    report={'scope':'public authored probes, no private resources, not a generalization benchmark','graphs':[],'dialogue':{}}
    for text in texts:
        row={'text':text}
        for name,e in [('baseline',base),('candidate',new)]:
            r=e.parse(text,'b',2048);row[name]={k:r.get(k) for k in ('status','graph')}
        report['graphs'].append(row)
    for name,e in [('baseline',base),('candidate',new)]:
        session=e.session('b',2048);rows=[]
        for text in ['小红把苹果放进盒子。','盒子在教室。','我刚才说错了，盒子其实在办公室。','苹果在哪里？']:
            r=session.turn(text);rows.append({'text':text,'answer':r.get('answer'),'answer_status':r['state']['answer_status']})
        report['dialogue'][name]=rows
    with a.out.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
if __name__=='__main__':main()
