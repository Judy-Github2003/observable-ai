"""Codex, 2026-12-02. Closed-family W1 refit with fresh parser candidates in three isolation arms."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from replay_sl01 import digest,json_lines
from kva_replay import write_json,write_rows

ARMS={"full":(),"without_hownet":("HowNet",),"without_scope":("scope-contracts","scope-constraints")}
GRAPH_METRICS=("targets","top_correct","oracle","accepted_correct","accepted_wrong","generated_correct","search_limited")
LOCAL_METRICS=("native_inputs","native_annotations","native_domains","native_domains_with_gold")


def freeze_evaluator(args,runtime):
    sources={"research/semantic-learning-01/evaluation/capture_live.py",
             "research/semantic-learning-01/evaluation/fit_live.py",
             "research/semantic-conversion-01/benchmark/controlled.py",
             "research/semantic-conversion-01/benchmark/freeze.py",
             "research/semantic-conversion-01/benchmark/score.py"}
    hashes={}
    for name in sorted(sources):
        source=args.worktree/name
        target=runtime/name
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source,target)
        hashes[name]=digest(target)
        if digest(source)!=hashes[name]:
            raise ValueError("The inherited development evaluation source changed during copy.")
    return hashes


def call(script,positional, options, log, cwd):
    executable=shutil.which("python") or sys.executable
    with log.open("x",encoding="utf-8") as f:
        subprocess.run([executable,"-B","-X","utf8",str(script),*positional,*[str(value) for value in options]],
                       cwd=cwd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                       check=True,timeout=300)


def captured(args, capture, cwd, name, prompts, state, switches):
    target=cwd/name
    opts=["--prompts",prompts,"--output",target,"--checkpoint",state,"--source",args.source,
          "--overlay",args.overlay,"--context-overlay",args.context_overlay,"--route","b","--budget","768",
          "--beam","16","--workers","2","--roots"]
    for switch in switches:
        opts.extend(("--disable",switch))
    call(capture,("many",),opts,cwd/(name+".log"),cwd)
    return target


def subset(run,cohort,development):
    labels={row["id"]:row for row in json_lines(cohort/"labels.jsonl")}
    prompts={row["id"]:row for row in json_lines(development)}
    originals=list(json_lines(cohort/"inputs.jsonl"))
    if {row["id"] for row in originals}!=set(labels):
        raise ValueError("Refit cohort labels and prompts differ.")
    for row in originals:
        if prompts[row["id"]]["text"]!=row["text"]:
            raise ValueError("Refit requested text differs from the frozen KVA subset.")
    path=run/"inputs.jsonl"
    write_rows(path,(prompts[row["id"]] for row in originals))
    return path


def summaries(path):
    obj=json.loads(path.read_bytes())
    metrics=obj["actual_runtime_metrics"]
    count=lambda names,split:{name:sum(metrics[key].get(name,0) for key in split) for name in names}
    return {"fit":count((*GRAPH_METRICS,*LOCAL_METRICS),("fit",)),
            "calibration_and_tune":count((*GRAPH_METRICS,*LOCAL_METRICS),("calibration","tune")),
            "input_captured_checkpoint":obj["replayed_runtime"]["frozen_checkpoint"],
            "output_optimizer_checkpoint":obj["checkpoint_sha256"],
            "touched_parameters":sum(row["touched_parameters"] for row in obj["optimization"]),
            "paired_regeneration":obj["paired_regeneration"]}


def main():
    p=ArgumentParser(description=__doc__)
    for key in ("run","worktree","kva","development-prompts","weights","source","overlay","context-overlay","output"):
        p.add_argument("--"+key,type=Path,required=True)
    args=p.parse_args()
    args.run.mkdir(parents=True,exist_ok=False)
    started=perf_counter()
    root=args.run/"snapshot"
    shutil.copytree(args.kva/"replays"/"runtime",root/"research")
    evaluator_hashes=freeze_evaluator(args,root)
    fixed=args.run/"w1.json"
    shutil.copyfile(args.weights,fixed)
    if digest(fixed)!=json.loads((args.kva/"replays"/"REPLAY.json").read_bytes())["weight_sha256"]:
        raise ValueError("Refit is required to begin from the conditional W1.")
    path=args.kva/"cohort"
    prompts=subset(args.run,path,args.development_prompts)
    labels=path/"labels.jsonl"
    evaluation=root/"research"/"semantic-learning-01"/"evaluation"
    capture=evaluation/"capture_live.py"
    fitter=evaluation/"fit_live.py"
    values={}
    for arm,switches in ARMS.items():
        cwd=args.run/arm
        cwd.mkdir(exist_ok=False)
        before=captured(args,capture,cwd,"before",prompts,fixed,switches)
        initial=cwd/"pre-fit.json"
        weights=cwd/"refit.json"
        call(fitter,(),["--capture",before,"--labels",labels,"--checkpoint-in",fixed,
                         "--checkpoint-out",weights,"--report",initial,"--epochs","1",
                         "--min-support","6","--objective","nll"],cwd/"fit.log",cwd)
        after=captured(args,capture,cwd,"after",prompts,weights,switches)
        fresh=cwd/"post-fit.json"
        call(fitter,(),["--capture",after,"--labels",labels,"--checkpoint-in",weights,
                         "--report",fresh,"--previous",initial.with_suffix(".private-cases.json"),
                         "--epochs","0","--min-support","6","--objective","nll"],cwd/"evaluation.log",cwd)
        values[arm]={"switches":switches,"before":summaries(initial),"after":summaries(fresh),
                     "refit_file_sha256":digest(weights)}
        print(json.dumps({arm:values[arm]},ensure_ascii=False),flush=True)
    write_json(args.output,{
        "protocol":"SL01-KVA-FIXED-W1-REFIT-CONDITIONAL-v1","cases":100,"fresh_parse_requests":600,
        "input_prediction_sha256":digest(prompts),"labels_sha256":digest(labels),
        "w1_file_sha256":digest(fixed),"source_runtime_reference":digest(args.kva/"replays"/"REPLAY.json"),
        "frozen_evaluator":evaluator_hashes,"engine":{"route":"b","budget":768,"beam":16,"SL01_contracts":False},
        "cohort_role":"A closed-family conditional sensitivity study, no sealed cases and no update transferred to the frozen candidate.",
        "procedure":"Each arm generates candidates at W1, replays one fit-only epoch (support≥6 and NLL), then regenerates candidates at refit weights. Calibration and tune are grouped diagnostics.",
        "seconds":perf_counter()-started,"arms":values})


if __name__=="__main__":
    main()
