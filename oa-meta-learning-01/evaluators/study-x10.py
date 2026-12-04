# Codex, 2026-12-04. Independent process-side X10 oracle, holdout separation, and lifecycle contrasts.
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

BASE=Path(__file__).resolve().parents[1]; ROOT=BASE.parents[1]; TREE=BASE/"worktree/oa-fusion"
JAVA=ROOT/"build/oa-fusion-01-prestart/toolchains/jdk28/jdk-28/bin/java.exe"
JAR=TREE/"runtime/build/libs/oa-fusion-runtime.jar"
PHASE=sys.argv[1]
HOME=BASE/("dev/x10" if PHASE=="dev" else "sealed/x10")
GO=(7,15,23,-2,31,41,53,67,79,83)
MAIN="accessMetric"
TRANSFER="inspectionMetric"
ARMS=("empty","only-A","only-B","A-plus-B","manual-reference","from-scratch-C")


def digest(path):
    with path.open("rb") as stream: return hashlib.file_digest(stream,"sha256").hexdigest()


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def tsv(path,header,rows):
    with path.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream,delimiter="\t",lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as stream: return list(csv.DictReader(stream,delimiter="\t"))


def args(reading,armed):
    return "reading=i64:"+str(reading)+",armed=bool:"+str(armed=="on").lower()


def req(purpose,reading,armed):
    return "compose "+purpose+"("+args(reading,armed)+") -> Bool3"


def oracle(n,armed):
    # This integer-and-flag oracle has no dependency on the Kotlin learner or its traces.
    return str(armed=="on" and n in GO).lower()


def expr(op,**kwargs): return {"op":op,**kwargs}

def lit(kind,value): return expr("const",type=kind,value=str(value))

def var(name,kind): return expr("arg",name=name,type=kind)


def fixtures():
    teacher=HOME/"teacher"; student=HOME/"student"; judge=HOME/"judge"
    for p in (teacher,student,judge): p.mkdir()
    # Student receives two independently verified leaf programs. No C AST is supplied in the A+B state.
    accepted=None
    for number in GO:
        match=expr("eq",left=var("reading","Int64"),right=lit("Int64",number))
        accepted=match if accepted is None else expr("or",left=accepted,right=match)
    condition=expr("and",left=var("armed","Bool3"),right=expr("eq",left=var("tag","String"),right=lit("String","amber")))
    middle=expr("if",condition=expr("eq",left=var("reading","Int64"),right=lit("Int64",0)),**{"then":lit("String","blue"),"else":lit("String","neutral")})
    dump(teacher/"A.json",{"op":"if","condition":accepted,"then":lit("String","amber"),"else":middle})
    dump(teacher/"B.json",condition)
    # A examples never contain the permission input. B examples never contain readings.
    validation_A=[-2,7,15,0,4,-7]
    tsv(teacher/"A.tsv",("id","arguments","expected"),[("A"+str(i),"reading=i64:"+str(n),"str:"+("amber" if n in GO else "blue" if n==0 else "neutral")) for i,n in enumerate(validation_A)])
    labels=(("amber","on"),("amber","off"),("blue","on"),("neutral","on"),("neutral","off"),("blue","off"))
    tsv(teacher/"B.tsv",("id","arguments","expected"),[("B"+str(i),"tag=str:"+label+",armed=bool:"+str(flag=="on").lower(),"bool:"+str(label=="amber" and flag=="on").lower()) for i,(label,flag) in enumerate(labels)])
    unlabeled=[(7,"on"),(-9,"on"),(15,"off"),(0,"on")]
    tsv(teacher/"verify-composed-unlabeled.tsv",("id","arguments"),[("U"+str(i),args(n,a)) for i,(n,a) in enumerate(unlabeled)])
    train=[(-6,"off"),(-2,"on"),(0,"off"),(2,"on"),(7,"on"),(11,"off"),(15,"on"),(21,"on"),(23,"off"),(27,"off"),(31,"off"),(41,"off")]
    verify=[(-6,"on"),(-2,"off"),(0,"on"),(7,"off"),(11,"on"),(15,"off"),(21,"off"),(27,"on"),(23,"on"),(31,"on")]
    tsv(teacher/"direct-C.tsv",("id","purpose","partition","fields","expected"),
        [("C"+str(i),MAIN,partition,"reading="+str(n)+",armed="+str(flag=="on").lower(),oracle(n,flag))
         for i,(partition,n,flag) in enumerate([(p,n,f) for p,items in (("TRAIN",train),("VERIFY",verify)) for n,f in items])])
    dev=[(MAIN,-2,"on"),(MAIN,3,"on"),(TRANSFER,15,"off"),(TRANSFER,23,"on")]
    formal=[(MAIN,-31,"on"),(MAIN,79,"on"),(MAIN,83,"on"),(MAIN,35,"on"),(MAIN,53,"off"),(MAIN,41,"on"),(MAIN,19,"off"),(MAIN,53,"on"),
            (TRANSFER,7,"on"),(TRANSFER,67,"on"),(TRANSFER,-2,"off"),(TRANSFER,15,"on"),
            (TRANSFER,-87,"off"),(TRANSFER,1,"on"),(TRANSFER,-2,"on"),(TRANSFER,88,"on")]
    # A directly taught predicate receives the exact same requests, including an untrained purpose and out-of-schema inputs.
    if set(dev).intersection(formal) or {(n,f) for purpose,n,f in formal if purpose==MAIN}.intersection(train+verify):
        raise RuntimeError("formal and development or direct-training cases overlapped")
    paper=dev if PHASE=="dev" else formal
    cases=[("X10-"+str(i+1).zfill(2),req(purpose,n,flag),oracle(n,flag),"COMMIT",purpose,str(n)+"/"+flag)
           for i,(purpose,n,flag) in enumerate(paper)]
    cases.extend((ident,query,"","NO_COMMIT",MAIN,ident) for ident,query in (
        ("X10-wrong","compose accessMetric(reading=str:notAnInteger,armed=bool:true) -> Bool3"),
        ("X10-numeric-string","compose accessMetric(reading=str:7,armed=bool:true) -> Bool3"),
        ("X10-bad-wire","compose accessMetric(reading=i64:bad,armed=bool:true) -> Bool3"),
        ("X10-missing","compose accessMetric(reading=i64:7) -> Bool3")))
    tsv(student/"X10.tsv",("id","domain","args"),[(ident,"LOGIC",query) for ident,query,*_ in cases])
    tsv(judge/"gold.tsv",("id","expected","category","purpose","cluster"),[(ident,value,category,purpose,cluster) for ident,_,value,category,purpose,cluster in cases])
    tsv(student/"one-development-probe.tsv",("id","domain","args"),[("lifecycle-1","LOGIC",req(MAIN,7,"on"))])
    return {p.relative_to(HOME).as_posix():digest(p) for parent in (teacher,student,judge) for p in parent.iterdir()}


def run(directory,label,*arguments):
    child=[str(JAVA),"-Xms16m","-Xmx256m","-Dfile.encoding=UTF-8","-jar",str(JAR),*map(str,arguments)]
    stdout=directory/(label+".stdout.txt"); stderr=directory/(label+".stderr.txt")
    start=monotonic()
    with stdout.open("wb") as out, stderr.open("wb") as err:
        p=subprocess.run(child,env=os.environ,cwd=directory,stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=35)
    commands.append({"arm":directory.name,"action":label,"exit":p.returncode,"wall_ms":round((monotonic()-start)*1000,3)})
    if p.returncode!=0:
        raise RuntimeError(directory.name+"/"+label+" failed, exit "+str(p.returncode)+": "+stderr.read_text(encoding="utf-8",errors="replace")[-600:])
    return stdout.read_text(encoding="utf-8").splitlines()


def teaching(arm,state,name,ver=1):
    teach=HOME/"teacher"
    input_schema,out_type,purpose=("reading=Int64","String","classifyReading") if name=="A" else ("tag=String,armed=Bool3","Bool3","allowBand")
    row=run(arm,"teach-"+name,"meta-capability","teach",state,name+"-typed",ver,purpose,input_schema,out_type,teach/(name+".json"),teach/(name+".tsv"))[0].split("\t")
    if row[0]!="ACTIVE": raise RuntimeError("leaf teaching failed: "+repr(row))
    return {"id":row[1],"version":row[2],"sha256":row[3],"evidence":row[5],"verified":int(row[6]),"sized":int(row[7])}


def score(pred,paper):
    if len(pred)!=len(paper) or len({r["id"] for r in pred})!=len(pred) or {r["id"] for r in pred} != {r["id"] for r in paper}: raise RuntimeError("prediction ids mismatched")
    by_id={x["id"]:x for x in pred}
    pairs=[]
    for g in paper:
        p=by_id[g["id"]]
        ok=(p["status"]=="OK" and p["value"]==g["expected"]) if g["category"]=="COMMIT" else p["status"]!="OK"
        pairs.append((g,p,ok))
    return {"positive_correct":sum(ok for g,p,ok in pairs if g["category"]=="COMMIT"),
            "positive_cases":sum(g["category"]=="COMMIT" for g,p,ok in pairs),
            "transfer_correct":sum(ok for g,p,ok in pairs if g["purpose"]==TRANSFER),
            "transfer_cases":sum(g["purpose"]==TRANSFER for g,p,ok in pairs),
            "negative_no_commit":sum(ok for g,p,ok in pairs if g["category"]=="NO_COMMIT"),
            "negative_explicit_rejected":sum(p["status"]=="REJECTED" for g,p,ok in pairs if g["category"]=="NO_COMMIT"),
            "statuses":dict(Counter(p["status"] for g,p,ok in pairs)),
            "negative_statuses":{g["id"]:[p["status"],p["reason"]] for g,p,ok in pairs if g["category"]=="NO_COMMIT"}}


if PHASE not in {"dev","formal"}: raise SystemExit("dev or formal only")
if HOME.exists() and PHASE=="dev" and not (HOME/"X10_RESULT.json").is_file():
    HOME.rename(HOME.with_name("x10-failed-"+datetime.now(timezone.utc).strftime("%H%M%S%f")))
HOME.mkdir(parents=True,exist_ok=False)
source_hash=digest(JAR)
if PHASE=="formal" and json.loads((BASE/"FORMAL_CANDIDATE.json").read_text(encoding="utf-8"))["student_jar_sha256"]!=source_hash:
    raise RuntimeError("formal deployment differs from the predeclared candidate")
sealed=fixtures()
dump(HOME/"PREREGISTRATION.json",{"phase":PHASE,"student_jar_sha256":source_hash,"frozen_inputs":sealed,"arms":ARMS,
     "teacher_in_A_plus_B":["A.json","A.tsv","B.json","B.tsv"],"oracle_disconnected_from_student_process":True,
     "goal_exposures": "C labels only in the separately scoped direct-teaching arm; compositional persistence consumes unlabeled public inputs.",
     "research_inference":"Score configurations, independently observe true parent execution and version pin. Do not infer independent general-purpose program induction."})
commands=[]
counts={}
parent_receipts={}
student=HOME/"student"
measures=HOME/"measure"; measures.mkdir()
for arm in ARMS:
    directory=measures/arm; directory.mkdir(); state=directory/"state.sqlite"
    parents={n:teaching(directory,state,n) for n in (("A","B") if arm in {"A-plus-B","manual-reference"} else ("A",) if arm=="only-A" else ("B",) if arm=="only-B" else ())}
    parent_receipts[arm]=parents
    opts=("--training",HOME/"teacher/direct-C.tsv","--learning-algorithm","HISTORICAL") if arm=="from-scratch-C" else ()
    pred=directory/"prediction.tsv"
    if arm=="manual-reference":
        pins=["@".join((p["id"],p["version"],p["sha256"])) for p in parents.values()]
        values=[]
        for row in read(student/"X10.tsv"):
            if row["id"]=="X10-bad-wire":
                # The ordinary parser must reject malformed input before a reference plan can run.
                rec=run(directory,"manual-"+row["id"],"run","--state",state,"LOGIC",row["args"])[0].split("\t")
            else:
                rec=run(directory,"manual-"+row["id"],"meta-capability","manual",state,*pins,row["args"],directory/(row["id"]+"-trace.tsv"))[0].split("\t")
            values.append((row["id"],"LOGIC",*rec[:3]))
        tsv(pred,("id","domain","status","value","reason"),values)
    else:
        run(directory,"batch","batch","--state",state,"--input",student/"X10.tsv","--output",pred,"--trace",directory/"trace.tsv",*opts)
    counts[arm]=score(read(pred),read(HOME/"judge/gold.tsv"))
    traces=[x for name in (["trace.tsv"] if arm!="manual-reference" else list(p.name for p in directory.glob("*-trace.tsv"))) for x in read(directory/name)]
    observed=[]
    pins={"id="+p["id"]+"|version="+p["version"]+"|sha256="+p["sha256"] for p in parents.values()}
    for edge in traces:
        if edge.get("mechanism")=="B0-INTERPRET" and edge.get("event")=="CONSUMED" and edge.get("reason","") in pins:
            observed.append(edge["reason"])
    counts[arm]["parent_consumes"]=len(observed)
    counts[arm]["exact_parent_pins_seen"]=dict(Counter(observed))
    counts[arm]["composition_modes"]=dict(Counter(x.get("reason","").split("|",1)[0] for x in traces if x.get("mechanism")=="B0-COMBINE" and x.get("event")=="PRODUCED" and "|bridge=" in x.get("reason","") and x.get("reason","").startswith("mode=")))

stage=measures/"A-plus-B"; db=stage/"state.sqlite"; a=parent_receipts["A-plus-B"]["A"]
shared=req(MAIN,7,"on")
lifecycle={}
def persist(version):
    return run(stage,"persist-C-"+str(version),"meta-capability","persist",db,"composed-C",version,shared,HOME/"teacher/verify-composed-unlabeled.tsv")[0].split("\t")
def ordinary(label):
    return run(stage,label,"run","--state",db,"--trace",stage/(label+".trace.tsv"),"LOGIC",shared)[0].split("\t")[:3]
lifecycle["persist_v1"]=persist(1)
lifecycle["active_v1"]=ordinary("active-v1")
lifecycle["revoke_A1"]=run(stage,"revoke-A1","meta-capability","revoke",db,a["id"],a["version"],a["evidence"])[0].split("\t")
lifecycle["invalidated"]=ordinary("invalidated")
lifecycle["restore_A2"]=run(stage,"restore-A2","meta-capability","restore",db,a["id"],1,2,HOME/"teacher/A.tsv")[0].split("\t")
lifecycle["old_C_still_invalid"]=ordinary("old-C-still-invalid")
lifecycle["persist_v2"]=persist(2)
lifecycle["restored_C"]=ordinary("restored-C")
if source_hash!=digest(JAR) or any(digest(HOME/name)!=value for name,value in sealed.items()): raise RuntimeError("sealed inputs or candidate changed")
report={"phase":PHASE,"candidate_sha256":source_hash,"arms":counts,"lifecycle":lifecycle,"parents_verified":parent_receipts,"commands":commands}
dump(HOME/"X10_RESULT.json",report)
print("OA_META_X10_"+PHASE.upper()+" "+json.dumps({"arms":counts,"lifecycle":{k:v[:3] for k,v in lifecycle.items()}},ensure_ascii=False),flush=True)
