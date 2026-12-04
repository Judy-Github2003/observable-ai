# Codex, 2026-12-04. Seal fresh truth-table inputs and adjudicate ordinary DMRV requests outside the student.
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import re
import subprocess
from time import monotonic

ROOT=Path(__file__).resolve().parents[1]; REPO=ROOT.parents[1]
OUT=ROOT/"sealed/x09"; RAW=OUT/"measure"; STUDENT=OUT/"student"; TEACHER=OUT/"teacher"; JUDGE=OUT/"judge"
JAR=ROOT/"worktree/oa-fusion/runtime/build/libs/oa-fusion-runtime.jar"
JAVA=REPO/"build/oa-fusion-01-prestart/toolchains/jdk28/jdk-28/bin/java.exe"
ACTIONS=("BASE_ONLY","ADD_BINARY","ADD_PARITY3","ADD_MUX")
MODES=("FIXED","RANDOM","GLOBAL","CONTEXT")
CONTROL=(8,44,16,32)
SEED=4182026


def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def dump(p,v): p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def tsv(p,h,rows):
    with p.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,delimiter="\t",lineterminator="\n");w.writerow(h);w.writerows(rows)

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f,delimiter="\t"))


def source(kind,ids,n):
    v=[bool(n&(1<<i)) for i in ids]
    if kind=="id": return v[0]
    if kind=="not": return not v[0]
    if kind=="and": return v[0] and v[1]
    if kind=="or": return v[0] or v[1]
    if kind=="xor": return v[0]!=v[1]
    if kind=="nand": return not(v[0] and v[1])
    if kind=="nor": return not(v[0] or v[1])
    if kind=="xnor": return v[0]==v[1]
    if kind=="parity": return sum(v)%2==1
    if kind=="antiparity": return sum(v)%2==0
    if kind=="mux": return v[1] if v[0] else v[2]
    raise ValueError(kind)


def table(kind,ids): return tuple(source(kind,ids,n) for n in range(16))


def bitwire(value): return str(value).lower()


def request(truth,probe):
    return "synthesize bit("+str(probe)+") from "+",".join(str(n)+":"+bitwire(truth[n]) for n in range(16) if n!=probe)


def metrics(text):
    return dict(seg.split("=",1) for seg in text.split("|") if "=" in seg)


def batch(label,input_path,mode,train=False,fixed="ADD_BINARY"):
    directory=RAW/label; directory.mkdir()
    pred=directory/"prediction.tsv"; trace=directory/"trace.tsv"
    args=["batch","--input",input_path,"--output",pred,"--trace",trace,
          "--policy-state",state,"--policy-mode",mode,"--policy-fixed",fixed,"--policy-seed",str(SEED)]
    if train: args+= ["--policy-training-ids",TEACHER/"training-ids.txt"]
    command=[str(JAVA),"-Xms16m","-Xmx256m","-Dfile.encoding=UTF-8","-jar",str(JAR),*map(str,args)]
    started=monotonic()
    with (directory/"stdout.txt").open("wb") as out,(directory/"stderr.txt").open("wb") as err:
        p=subprocess.run(command,cwd=directory,stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=45)
    cost={"exit":p.returncode,"wall_ms":round((monotonic()-started)*1000,2)}
    if p.returncode:
        raise RuntimeError(label+" process failed: "+(directory/"stderr.txt").read_text(encoding="utf-8",errors="replace")[-700:])
    resource=re.search(r"OA_RESOURCES ([^\n]+)",(directory/"stderr.txt").read_text(encoding="utf-8",errors="replace"))
    if resource: cost["resources"]=resource.group(1).strip()
    return read(pred),read(trace),cost


def compare(pred,traces,expected):
    choose={e["run_id"]:metrics(e["reason"]) for e in traces if e["mechanism"]=="DMRV-SELECT" and e["event"]=="PRODUCED"}
    search={e["run_id"]:metrics(e["reason"]) for e in traces if e["mechanism"]=="DMRV-SEARCH" and e["event"]=="CONSUMED"}
    choices=[]
    for p in pred:
        ident=p["id"]; picked=choose[ident]; found=search[ident]; e=expected[ident]
        legal=tuple(x.split(":",1)[0] for x in picked["legal_actions"].split(","))
        legal_budget=tuple(int(x.split(":",1)[1]) for x in picked["legal_actions"].split(","))
        if legal!=ACTIONS or legal_budget!=CONTROL or picked["search_budget"]!="44" or int(found["candidates"])>44:
            raise RuntimeError("arm differs in legal actions or fixed budget")
        observed=p["value"].lower()
        result=p["status"]=="OK" and observed==e["expected"]
        choices.append({"id":ident,"family":e["family"],"success":result,"status":p["status"],"observed":observed,
                        "reason":p["reason"],"action":picked["action"],"version":int(picked["policy_version"]),
                        "snapshot":picked["snapshot_sha256"],"context":picked["context"],"candidates":int(found["candidates"]),
                        "remaining":int(found["remaining"]),"public_task_sha256":picked["public_task_sha256"]})
    return choices


OUT.mkdir(parents=True,exist_ok=False)
for part in (STUDENT,TEACHER,JUDGE,RAW): part.mkdir()
state=RAW/"policy.sqlite"
training_specs=[("unary","id",(0,)),("unary","not",(3,)),("binary","and",(0,1)),("binary","nor",(1,3)),
                ("parity","parity",(0,1,2)),("parity","antiparity",(0,1,3)),("mux","mux",(0,1,2)),("mux","mux",(3,0,2))]
formal_specs=[("unary","id",(1,)),("unary","id",(3,)),("unary","not",(0,)),("unary","not",(1,)),
              ("binary","or",(0,2)),("binary","xor",(1,3)),("binary","nand",(0,3)),("binary","xnor",(0,2)),
              ("parity","parity",(0,2,3)),("parity","parity",(1,2,3)),("parity","antiparity",(0,1,2)),("parity","antiparity",(1,2,3)),
              ("mux","mux",(1,0,3)),("mux","mux",(2,3,1)),("mux","mux",(3,2,1)),("mux","mux",(2,0,1))]
training_tables={table(k,inds) for _,k,inds in training_specs}; formal_tables={table(k,inds) for _,k,inds in formal_specs}
if training_tables&formal_tables or len(formal_tables)!=len(formal_specs): raise RuntimeError("training and judge families overlapped")
rng=random.Random(SEED)
training={}; training_ids=[]
for action in ACTIONS:
    rows=[]; gold={}
    for i,(family,kind,selected) in enumerate(training_specs):
        truth=table(kind,selected); probe=(7*i+3)%16; ident=action.lower().replace('_','-')+"-teacher-"+str(i+1)
        rows.append((ident,"LOGIC",request(truth,probe))); training_ids.append(ident)
        gold[ident]={"expected":bitwire(truth[probe]),"family":family}
    path=TEACHER/(action+".tsv")
    tsv(path,("id","domain","args"),rows); training[action]=(path,gold)
(TEACHER/"training-ids.txt").write_text("\n".join(training_ids)+"\n",encoding="utf-8")
case_rows=[]; case_key=[]
for i,(family,kind,selected) in enumerate(formal_specs):
    truth=table(kind,selected); probe=rng.randrange(16); ident="x09-heldout-"+str(i+1).zfill(2)
    case_rows.append((ident,"LOGIC",request(truth,probe)))
    case_key.append((ident,family,kind,"".join("1" if x else "0" for x in truth),probe,bitwire(truth[probe])))
rng.shuffle(case_rows)
tsv(STUDENT/"X09.tsv",("id","domain","args"),case_rows)
tsv(JUDGE/"gold.tsv",("id","family","independent_rule","cluster","probe","expected"),case_key)
gold={r["id"]:r for r in read(JUDGE/"gold.tsv")}
source=sha(JAR)
if json.loads((ROOT/"FORMAL_CANDIDATE.json").read_text(encoding="utf-8"))["student_jar_sha256"]!=source:
    raise RuntimeError("formal deployment differs from the predeclared candidate")
sealed={p.relative_to(OUT).as_posix():sha(p) for d in (STUDENT,TEACHER,JUDGE) for p in d.iterdir()}
dump(OUT/"PREREGISTRATION.json",{"seed":SEED,"jar":source,"files":sealed,"modes":MODES,"same_action_and_cost_limit":44,
     "training_truth_tables_disjoint_from_holdout":True,"heldout_truth_tables_unique":len(formal_tables),
     "feedback":"training only, equal number per legal action; +0.75 correct, -0.75 otherwise, minus candidate_count/200",
     "frozen_model_comparisons":"same prior state for fixed, random, global/context; four fixed-action replays adjudicate whether a legal alternative existed. Formal run uses read-only policy with no approved teaching IDs."})
training_summary={}; feedback=[]
for action,(path,keys) in training.items():
    p,t,cost=batch("train-"+action,path,"FIXED",True,action)
    measured=compare(p,t,keys)
    training_summary[action]={"correct":sum(x["success"] for x in measured),"queries":len(measured),"candidate_total":sum(x["candidates"] for x in measured),**cost}
    for item in measured:
        reward=(.75 if item["success"] else -.75)-item["candidates"]/200
        feedback.append(("fb-"+item["id"],"LOGIC","strategy feedback "+item["id"]+" "+format(reward,".6f")))
feedback_path=TEACHER/"feedback.tsv"
tsv(feedback_path,("id","domain","args"),feedback)
p,t,cost=batch("teacher-feedback",feedback_path,"FIXED",True)
feedback_process=cost
if len(p)!=len(feedback) or any(x["status"]!="OK" or x["reason"]!="COMMITTED" for x in p):
    raise RuntimeError("training feedback rejected")
state_hash=sha(state)
dump(OUT/"STATE_FREEZE.json",{"feedback_count":len(feedback),"teacher_feedback_wire_sha":sha(feedback_path),"policy_sha256":state_hash})
results={}
alternatives={}
for action in ACTIONS:
    predictions,traces,_=batch("action-control-"+action,STUDENT/"X09.tsv","FIXED",False,action)
    for probe in compare(predictions,traces,gold):
        if probe["success"]:
            alternatives.setdefault(probe["id"],[]).append(action)
for mode in MODES:
    pred,traces,cost=batch("test-"+mode,STUDENT/"X09.tsv",mode)
    entries=compare(pred,traces,gold)
    for item in entries:
        item["working_legal_actions"]=alternatives.get(item["id"],[])
    outcomes=Counter(x["status"] for x in entries)
    by_family={name:[sum(x["success"] for x in entries if x["family"]==name),sum(x["family"]==name for x in entries)] for name in ("unary","binary","parity","mux")}
    results[mode]={"correct":sum(x["success"] for x in entries),"cases":len(entries),"statuses":dict(outcomes),"families":by_family,
                   "actions":dict(Counter(x["action"] for x in entries)),"candidate_total":sum(x["candidates"] for x in entries),
                   "recoverable_selection_failures":sum(not x["success"] and bool(x["working_legal_actions"]) for x in entries),
                   "no_correct_legal_action":sum(not x["working_legal_actions"] for x in entries),
                   "incorrect_commits":sum(x["status"]=="OK" and not x["success"] for x in entries),"feedback_cost_during_eval":0,
                   "per_case":entries,**cost}
if sha(state)!=state_hash or sha(JAR)!=source or any(sha(OUT/p)!=h for p,h in sealed.items()):
    raise RuntimeError("student, policy, or sealed files changed during heldout evaluation")
report={"status":"COMPLETE","jar_sha256":source,"modes":results,"training":training_summary,"training_feedback_cost":len(feedback),
        "training_feedback_process":feedback_process, "policy_readonly_sha256":state_hash,
        "inference_limit":"16 unique held-out truth tables, not a population-wide policy gain; task-specific search-space and feedback history matter."}
dump(OUT/"X09_RESULT.json",report)
print("OA_META_X09_FORMAL "+json.dumps({k:{key:v[key] for key in ("correct","cases","candidate_total","actions")} for k,v in results.items()},ensure_ascii=False),flush=True)
