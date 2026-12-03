"""Codex independent examiner, 2026-12-03. Teacher-only development diagnostics."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json

# Independently selected action readings. These are for withheld diagnostic trials only.
# Each line gives actor, predicate, theme, source-independent agreement.
TV = (
    ("瓷匠","焙烧","釉面"), ("联络员","传阅","简报"), ("船工","锚定","浮标"),
    ("管理员","撤收","灯架"), ("徒工","劈碎","木柴"), ("巡护员","巡护","栈桥"),
    ("账房","摊销","费用"), ("清运员","收拢","落叶"), ("通讯员","摘编","演讲稿"),
    ("火车司机","甩挂","车厢"), ("洗车人","喷淋","车窗"), ("文书","译校","章程"),
    ("人事员","考核","职工"), ("仪器师","调谐","天线"), ("织工","缝纫","帆布"),
    ("包装工","扎束","条带"), ("小区","聘请","护院"), ("管道工","对接","软管"),
    ("统计员","普查","住户"), ("电台","转播","比赛"),
)
IV = (
    ("积冰","崩解"), ("湿纸","回潮"), ("浮土","结壳"), ("客船","搁浅"),
)

POS="NOUN"
V="VERB"
PUNCT="PUNCT"


def expectation(actor,pred,obj,marker=None,*,status="ACCEPT"):
    point=(obj is not None)
    roles=dict(agent=actor)
    if point:
        roles["theme"]=obj
    scopes={"neg":["NEGATION"],"wish":["WISH"]}.get(marker)
    return {"status":status,"syntax_status":"COMPLETE" if status=="ACCEPT" else "INCOMPLETE",
            "support":None,"base_concept":None,"kind":"SVO" if point else "SV",
            "modifiers":([{"kind":"ASPECT","target":pred,"value":"了"}] if marker=="aspect" else None),
            "objects":[obj] if point else [],"predicate":pred,"roles":roles,"scopes":scopes,
            "subject":actor,"voice":"ACTIVE","unknowns":None}


def direct(actor,verb,obj=None,marker=None):
    if marker=="aspect":
        words,tags=[actor,verb,"了"],[POS,V,"PART"]
        predicate=1
        markers={"aspect":2}
    elif marker in ("neg","wish"):
        cue,tag=("没","ADV") if marker=="neg" else ("想","AUX")
        words,tags=[actor,cue,verb],[POS,tag,V]
        predicate=2
        markers={marker:1}
    else:
        words,tags=[actor,verb],[POS,V]
        predicate=1
        markers={}
    obj_index=len(words) if obj is not None else None
    if obj is not None:
        words.append(obj)
        tags.append(POS)
    punct=len(words)
    words.append("。")
    tags.append(PUNCT)
    return {"object":{"kind":"SVO" if obj else "SV","markers":markers,"object":obj_index,
                       "predicate":predicate,"punctuation":[punct],"subject":0},
            "tokens":words,"text":"".join(words),"pos":tags,
            "gold":expectation(actor,verb,obj,marker),"valid":True}


def valency(index,a,b,c):
    """Teaching V contract is per predicate reading, without a span or sentence plan."""
    known={"form":b,"family":"transitive","required":["object"],"optional":[],
           "unsettled":[],"pos":"VERB","source":"SSE02-INDEPENDENT-TEACHER-COMPATIBILITY"}
    cases=[
        ("licensed_aspect",True,[a,b,"了",c,"。"],[POS,V,"PART",POS,PUNCT],"ACCEPT"),
        ("same_verb_missing_object",True,[a,b,"了","。"],[POS,V,"PART",PUNCT],"REJECT"),
        ("same_verb_missing_subject",True,[b,"了",c,"。"],[V,"PART",POS,PUNCT],"REJECT"),
        ("neutral_unrelated_valency",False,[a,b,c,"。"],[POS,V,POS,PUNCT],"ACCEPT"),
        ("same_verb_wish",True,[a,"想",b,c,"。"],[POS,"AUX",V,POS,PUNCT],"ACCEPT"),
    ]
    for j,(factor,eligible,words,pos,status) in enumerate(cases,1):
        contract=known if eligible else known|{"form":"欣赏"}
        yield {"id":f"SSE02-V{index:02}-{j}","pair_group":f"SSE02-V{index:02}",
               "text":"".join(words),"tokens":words,"pos":pos,
               "teacher_valency":contract,"tag":factor,"teacher_target_eligible":eligible,
               "expected":{"status":status,"scopes":["WISH"] if factor=="same_verb_wish" else None},
               "exam_scope":"development_teacher_diagnostic_only"}


def write(out,name,records):
    items=list(records)
    with (out/name).open("w",encoding="utf8",newline="\n") as f:
        for r in items:
            f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n")
    return Counter(str(r.get("valid",r.get("tag",""))) for r in items)


def main(out):
    arms=[]
    for i,names in enumerate(TV,1):
        item=direct(*names,marker=(None,"aspect","neg","wish")[(i-1)%4])
        arms.append(item|{"id":f"SSE02-D{i:02}"})
    for i,names in enumerate(IV,1):
        item=direct(*names,marker="aspect" if i%2 else None)
        arms.append(item|{"id":f"SSE02-D{20+i:02}"})
    # Keep full independently authored trees unchanged. Negative D2 controls
    # mutate one explicitly present node's category or source-span position.
    failures=[]
    for i,(item,corruption) in enumerate(zip(arms[:4],("missing_subject","wrong_subject_index",
                                                       "wrong_predicate_index","wrong_category"),strict=True),1):
        spec=item["object"].copy()
        if corruption=="missing_subject":
            spec["subject"]=None
        elif corruption=="wrong_subject_index":
            spec["subject"]=spec["object"]
        elif corruption=="wrong_predicate_index":
            spec["predicate"]=spec["punctuation"][0]
        else:
            spec["kind"]="SV"
        failures.append(item|{"id":f"SSE02-D2-{i:02}","object":spec,"valid":False,
                              "paired_valid_id":item["id"],"corruption":corruption})
    out.mkdir(parents=True,exist_ok=True)
    print(dict(write(out,"development.direct.jsonl",arms+failures)))
    print(dict(write(out,"development.valency.jsonl",(r for index,names in enumerate(TV,1)
                                                    for r in valency(index,*names)))))


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,required=True)
    main(ap.parse_args().out)
