"""Codex, 2026-12-02. Capture real proposal domains with no reference access."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from time import perf_counter
import os
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve()
RESEARCH=HERE.parents[2]
for root in (HERE.parents[1],RESEARCH/"semantic-solver-02",RESEARCH/"semantic-solver-01",
             RESEARCH/"semantic-conversion-02"):
    sys.path.insert(0,str(root))
from sl01.capture import records,file_hash
from sl01.live import LearningEngine
from sl01.params import SparseAdaGrad
from scvc02.engine import canonical


def audit_network():
    attempts=[]
    def deny(event,_):
        if event.startswith("socket."):
            attempts.append(event)
            raise RuntimeError("external runtime communication forbidden: "+event)
    sys.addaudithook(deny)
    return attempts


def fingerprint(root=None):
    root=Path(root) if root else HERE.parents[1]/"sl01"
    return {p.name:file_hash(p) for p in sorted(root.glob("*.py"))}


def compact_graphs(choices, cap):
    pool={}
    total=0
    for graph in choices:
        key=canonical(graph)
        total+=1
        if key in pool:
            continue
        if len(pool)>=cap:
            continue
        pool[key]=graph
    return list(pool.values()),total


def selected_roots(result):
    rows=result.get("interpretations",())
    return [{"id":row["candidate_id"],"graph":row["graph"],
             "features":row["sl01_features"],"offset":row["sl01_offset"],"score":row["score"]}
            for row in rows]


def worker(args):
    values=loads(args.checkpoint.read_bytes()) if args.checkpoint else SparseAdaGrad().snapshot()
    state=SparseAdaGrad.restore(values)
    audits=audit_network()
    engine=LearningEngine(args.source,overlay=args.overlay,context_overlay=args.context_overlay,
                         learned=state.weights,capture=True,capture_local=False,capture_roots=args.roots,
                         knowledge=args.knowledge,capture_cap=args.capture_cap,disabled=tuple(args.disable),
                         **{"learn_"+key:key not in args.disable_learn for key in ("role","span","join","root")})
    start=perf_counter()
    status=Counter()
    path=args.output
    with path.open("x",encoding="utf-8",newline="\n") as out:
        for idx,case in enumerate(records(args.prompts)):
            if idx%args.workers!=args.index:
                continue
            instrument=bool(case.get("local",False)) or idx%17==0
            engine.capture_local=instrument
            layouts=[]
            def observe(layout):
                if len(layouts)<28:
                    layouts.append(layout)
            engine.domain_observer=observe if instrument else None
            tick=perf_counter()
            parsed=engine.parse(case["text"],args.route,args.budget,beam=args.beam)
            elapsed=(perf_counter()-tick)*1000
            all_rows=selected_roots(parsed)
            root_pool,total=compact_graphs((r["graph"] for b in parsed["trace"].get("branches",())
                                            for r in b.get("root_before_beam",())),args.root_cap)
            keys=sorted({row["id"] for row in all_rows})
            roots_traced=any("root_before_beam" in b for b in parsed["trace"].get("branches",()))
            data={"id":case["id"],"status":parsed["status"],"accepted":parsed["decision"]["accepted"],
                  "candidate_hash":sha256("\n".join(keys).encode()).hexdigest(),
                  "forced_graph":all_rows[0]["graph"] if all_rows else None,
                  "accepted_graph":parsed.get("graph"),"best_id":all_rows[0]["id"] if all_rows else None,
                  "rows":all_rows[:args.training_cap],"retained":[row["graph"] for row in all_rows],
                  "generated":root_pool if roots_traced else None,
                  "generated_events":total,"retained_count":len(all_rows),"elapsed_ms":elapsed,
                  "generated_scan_capped":total>args.root_cap,
                  "scope_budget_limited":parsed["decision"]["search_limited"]}
            if engine.capture_local:
                data["sl01_capture"]=parsed["sl01_capture"]
                data["role_layouts"]=layouts
            status[parsed["status"]]+=1
            out.write(dumps(data,ensure_ascii=False,separators=(",",":"))+"\n")
    if engine.sources:
        engine.sources.close()
    path.with_suffix(".receipt.json").write_text(dumps({
        "rows":sum(status.values()),"statuses":status,"elapsed_s":perf_counter()-start,"network_events":audits,
        "weights":values["sha256"],"output_sha256":file_hash(path)},indent=2)+"\n",encoding="utf-8")


def many(args):
    out=args.output
    out.mkdir(exist_ok=False,parents=True)
    input_hash=file_hash(args.prompts)
    checkpoint_hash=SparseAdaGrad.restore(loads(args.checkpoint.read_bytes())).snapshot()["sha256"] if args.checkpoint else SparseAdaGrad().snapshot()["sha256"]
    count=sum(1 for _ in records(args.prompts))
    start=perf_counter()
    code=fingerprint()
    launches=[]
    try:
        for i in range(args.workers):
            target=out/("capture-%02d.jsonl"%i)
            opts=["--prompts",str(args.prompts),"--output",str(target),"--workers",str(args.workers),
                  "--index",str(i),"--budget",str(args.budget),"--route",args.route,"--beam",str(args.beam),
                  "--capture-cap",str(args.capture_cap),"--root-cap",str(args.root_cap),
                  "--training-cap",str(args.training_cap)]
            for opt in ("checkpoint","source","overlay","context_overlay"):
                value=getattr(args,opt)
                if value is not None:
                    opts+=["--"+opt.replace("_","-"),str(value)]
            for flag in ("roots","knowledge"):
                if getattr(args,flag):
                    opts+=["--"+flag]
            for flag in ("disable","disable_learn"):
                for setting in getattr(args,flag):
                    opts+=["--"+flag.replace("_","-"),setting]
            log=(out/("worker-%02d.log"%i)).open("x",encoding="utf-8")
            executable=shutil.which("python") if os.name=="nt" else sys.executable
            process=subprocess.Popen([executable,"-B","-X","utf8",str(HERE),"worker",*opts],stdout=log,
                                     stderr=subprocess.STDOUT)
            launches.append((process,target,log))
        for process,target,_ in launches:
            if process.wait(timeout=2400):
                raise RuntimeError(f"worker failed; see adjacent log {target.name}")
    finally:
        for process,_,log in launches:
            if process.poll() is None:
                process.kill()
                process.wait()
            log.close()
    receipts=[loads(target.with_suffix(".receipt.json").read_bytes()) for _,target,_ in launches]
    assert sum(row["rows"] for row in receipts)==count
    assert all(not r["network_events"] and r["weights"]==checkpoint_hash for r in receipts)
    receipt={"prompts_sha256":input_hash,"frozen_checkpoint":checkpoint_hash,"code":code,
             "launcher_sha256":file_hash(HERE),
             "count":count,"workers":args.workers,"budget":args.budget,"beam":args.beam,"route":args.route,
             "elapsed_s":perf_counter()-start,"shards":receipts,"root_trace":args.roots,
             "source_paths_supplied":all((args.source,args.overlay,args.context_overlay)),
             "knowledge":args.knowledge,"disable":args.disable,"disabled_learning_stages":args.disable_learn}
    (out/"REPLAY.json").write_text(dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(dumps({k:v for k,v in receipt.items() if k not in {"shards","code"}},ensure_ascii=False),flush=True)


def parse_args():
    p=ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("many","worker"))
    for name in ("prompts","output","checkpoint","source","overlay","context-overlay"):
        p.add_argument("--"+name,type=Path,required=name in {"prompts","output"})
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--index",type=int,default=0)
    p.add_argument("--route",choices=("a","b","joint"),default="b")
    p.add_argument("--budget",type=int,default=768)
    p.add_argument("--beam",type=int,default=16)
    p.add_argument("--capture-cap",type=int,default=240)
    p.add_argument("--root-cap",type=int,default=96)
    p.add_argument("--training-cap",type=int,default=32)
    p.add_argument("--roots",action="store_true")
    p.add_argument("--knowledge",action="store_true")
    p.add_argument("--disable",action="append",default=[])
    p.add_argument("--disable-learn",action="append",default=[])
    return p.parse_args()


if __name__=="__main__":
    args=parse_args()
    (worker if args.command=="worker" else many)(args)
