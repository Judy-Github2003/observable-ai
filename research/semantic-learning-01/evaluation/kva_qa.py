"""Codex, 2026-12-02. Replay the 32 fixed-W1 coalitions on separate open QA development cases."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from kva_replay import attribution,coalition,install,PLAYERS,SWITCHES,write_json,write_rows
from replay_sl01 import digest,json_lines
from score_frozen import answer_result

PROTOCOL="SL01-KVA-QA-DEVELOPMENT-v1"


def predeclare(args):
    source=args.development
    inputs={r["id"]:r for r in json_lines(source/"inputs.jsonl")}
    groups=defaultdict(list)
    for r in json_lines(source/"labels.jsonl"):
        groups[r["group"]].append(r)
    pick=[]
    for key in sorted(groups):
        ranked=sorted(groups[key],key=lambda r:sha256((PROTOCOL+r["id"]).encode()).digest())
        pick+=ranked[:2]
    if len(pick)!=28 or len(groups)!=14:
        raise ValueError("unexpected QA development inventory")
    write_rows(args.run/"inputs.jsonl",(inputs[r["id"]] for r in pick))
    write_rows(args.run/"labels.jsonl",pick)
    manifest={"protocol":PROTOCOL,"cases":len(pick),"groups":len(groups),
              "origins":dict(Counter(r["origin"] for r in pick)),
              "modes":dict(Counter(r["reference"]["turns"][-1]["answer"]["mode"] for r in pick)),
              "prompt_sha256":digest(args.run/"inputs.jsonl"),"label_sha256":digest(args.run/"labels.jsonl")}
    write_json(args.run/"REGISTERED.json",manifest)
    return manifest


def predict(args):
    install(args.kva/"replays"/"runtime")
    concerns=[]
    def audit(event,_):
        if event.startswith("socket."):
            concerns.append(event)
            raise RuntimeError("No socket allowed in KVA QA.")
    sys.addaudithook(audit)

    from sl01.live import LearningEngine
    from sl01.params import SparseAdaGrad

    checkpoint=args.kva/"replays"/"checkpoint.json"
    values=SparseAdaGrad.restore(json.loads(checkpoint.read_bytes()))
    prompts=list(json_lines(args.run/"inputs.jsonl"))
    if any(set(r)!={"id","turns"} for r in prompts):
        raise ValueError("Only text turns and opaque IDs may cross into prediction.")
    for mask in range(args.index,32,args.workers):
        active=coalition(mask)
        disabled=tuple(flag for player,flags in SWITCHES.items() if player not in active for flag in flags)
        engine=LearningEngine(args.source,overlay=args.overlay,context_overlay=args.context_overlay,
                              knowledge=False,learned=values.weights,disabled=disabled)
        answers=[]
        try:
            for case in prompts:
                session=engine.session("b",768)
                for turn in case["turns"]:
                    result=session.turn(turn)
                trace=result["trace"]["memory"]["question"]
                answers.append({"id":case["id"],"answer":result["answer"],"alternatives":trace["alternatives"],
                                "status":trace["status"],"search_limited":trace["search_limited"],
                                "memory_hypotheses":len(trace["hypotheses"])})
        finally:
            if engine.sources:
                engine.sources.close()
        write_rows(args.run/f"answers-{mask:02}.jsonl",answers)
    if concerns:
        raise ValueError("An attempted network call was detected.")


def report(args,manifest,elapsed):
    sys.path.insert(0,str(args.benchmark))
    from freeze import fold
    import score_frozen
    score_frozen.UNKNOWN_CLEAN={fold(value) for value in score_frozen.UNKNOWN}
    install(args.kva/"replays"/"runtime")
    from sl01.kva_exact import attribute

    labels={r["id"]:r for r in json_lines(args.run/"labels.jsonl")}
    key_answers={key:r["reference"]["turns"][-1]["answer"] for key,r in labels.items()}
    cluster={key:r["group"] for key,r in labels.items()}
    observed=defaultdict(list)
    masks=[]
    for mask in range(32):
        rows={r["id"]:r for r in json_lines(args.run/f"answers-{mask:02}.jsonl")}
        if rows.keys()!=labels.keys():
            raise ValueError("QA replay membership mismatch.")
        tests=defaultdict(dict)
        statuses=Counter()
        for key,r in rows.items():
            expected=key_answers[key]
            mode=expected["mode"]
            value=r["answer"]
            if value is None and mode=="unknown_or_alternatives" and r["status"]=="AMBIGUOUS":
                value=r["alternatives"]
            label,quality=answer_result(expected,value,fold)
            tests["by_mode:"+mode][key]=int(quality)
            tests["all"][key]=int(quality)
            tests["search_limited"][key]=int(r["search_limited"])
            tests["memory_hypotheses"][key]=r["memory_hypotheses"]
            statuses[label]+=1
        masks.append({"mask":mask,"active":sorted(coalition(mask)),"adjudicated_final_answer":dict(statuses)})
        for metric,result in tests.items():
            observed[metric].append(result)
    output={"predeclared":manifest,"parsed_dialogue_requests":32*len(labels),"runtime_scope":
            "Same W1, SS02 knowledge pipeline and B/768 as primary KVA. SL01 contracts are disabled.",
            "disposition":"Only previously authored open contract-development material. Distinct from the primary 100 and all sealed identities.",
            "warning":"Eight answerable QA samples in four developmental families; absence of measured effect does not establish that a source is unimportant.",
            "attribution":{key:attribution(attribute,rows,cluster) for key,rows in observed.items()},
            "coalitions":masks,"elapsed_s":elapsed}
    write_json(args.output,output)
    print(json.dumps({k:{"empty":v["empty"],"full":v["full"],"shapley":v["shapley"]} for k,v in output["attribution"].items()},ensure_ascii=False))


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("all","worker"))
    for name in ("run","kva","development","source","overlay","context-overlay","benchmark","output"):
        p.add_argument("--"+name,type=Path,required=name not in {"development","benchmark","output"})
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--index",type=int,default=0)
    args=p.parse_args()
    if args.command=="worker":
        predict(args)
        return
    args.run.mkdir(parents=True,exist_ok=False)
    manifest=predeclare(args)
    start=perf_counter()
    tasks=[]
    try:
        for idx in range(args.workers):
            cmd=[shutil.which("python") or sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),"worker",
                 "--index",str(idx),"--workers",str(args.workers)]
            for key in ("run","kva","source","overlay","context_overlay"):
                cmd+=["--"+key.replace("_","-"),str(getattr(args,key))]
            log=(args.run/f"worker-{idx}.log").open("x",encoding="utf-8")
            task=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            tasks.append((task,log))
        for task,_ in tasks:
            if task.wait(timeout=360):
                raise ValueError("KVA QA worker failed. See the matching log.")
    finally:
        for task,log in tasks:
            if task.poll() is None:
                task.kill()
                task.wait()
            log.close()
    report(args,manifest,perf_counter()-start)


if __name__=="__main__":
    main()
