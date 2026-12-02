"""Codex, 2026-12-03. Replay native role domains with label-free STCN B and frozen FR01 scoring."""
from argparse import ArgumentParser, Namespace
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from gzip import open as gzip_open
from hashlib import file_digest
from pathlib import Path
from shutil import which
from time import perf_counter
import json
import os
import subprocess
import sys


TASK = Path(__file__).resolve().parents[1]
WEIGHTS = "ad84d82fc4cf1ed5415893e01a1f043d592a31d2f3c616b02d2845b131fab50c"
PROMPTS = "181992b735d7d0b0fa7a7fe8dcacad9c108d5fd79add4ab25a138dad824b5687"
REFERENCES = "f198a272ed77140e29f349545ebf1ecc4a62fcc39d7cc517cbbbe3520f4f913d"
E3 = "3bca1fd4369d5fe778ba4e9c1b3b785b57b49001"
REQUESTS = 1050
PROFILE = {"route":"b","budget":768,"beam":16,"r05_knowledge":False,"native_capture_cap":2800}
COMPONENTS = ("stcn/lexical.py","stcn/segment.py","stcn/grammar.py","stcn/bridge.py")


def sha(file):
    with file.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def save(file,data):
    file.write_bytes((json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf8"))


def code_pins():
    return {name:sha(TASK/name) for name in COMPONENTS}


def rows(path):
    with path.open("r",encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def authoritative(build):
    fr01 = build/"fda-repair-01/private"
    training = build/"semantic-learning-02/private"
    return fr01/"panels/native.prompt-only.jsonl",fr01/"panels/native.labels-only.jsonl",training


def verify_prompts(path):
    if sha(path) != PROMPTS:
        raise ValueError("unexpected native prompt custody")
    cases = set()
    for row in rows(path):
        if set(row)!={"id","text"} or not row["text"] or not isinstance(row["text"],str) or row["id"] in cases:
            raise ValueError("worker accepts unique prompt-only inputs")
        cases.add(row["id"])
    if len(cases)!=REQUESTS:
        raise ValueError("unexpected native prompt membership")
    return len(cases)


def asset_pins(build,training):
    app = training/"release-E3/app"
    manifest = read(training/"release-E3/RELEASE_MANIFEST.json")
    if manifest["candidate_commit"]!=E3 or any(
        sha(app/name)!=pin for name,pin in manifest["runtime_and_replay_tools_sha256"].items()
    ):
        raise ValueError("frozen SL02 application hash mismatch")
    epoch = training/"training/epoch3.json"
    source_overlay = training/"release-E3/data/source_overlay.json"
    if sha(epoch)!=WEIGHTS or sha(source_overlay)!=manifest["private_source_overlay_sha256"]:
        raise ValueError("native weights or overlay changed")
    params = read(epoch)
    deployed = read(training/"release-E3/data/release_weights.json")
    if any(params[key]!=deployed[key] for key in ("role_weights","root_weights","event_weights")):
        raise ValueError("epoch3 parameter maps differ from release")
    paths = {"source":build/"semantic-content-02/private/release.sqlite",
             "overlay":build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
             "context_overlay":build/"semantic-conversion-02/private/micls-context-r02.json"}
    return app,epoch,source_overlay,paths,params


def worker(args):
    fixed,_,training = authoritative(args.build)
    if args.inputs!=fixed.resolve() or sha(args.inputs)!=PROMPTS:
        raise ValueError("unexpected prompt-only file")
    if args.shard is None or not 0<=args.shard<args.shards:
        raise ValueError("invalid shard")
    app,epoch,source_overlay,paths,params = asset_pins(args.build,training)
    code = code_pins()
    sys.path[:0] = [str(TASK),str(app),str(app/"tools")]
    from sl02.runtime import deny_network,open_engine,verify_environment
    from stcn.bridge import integrate
    from stcn.grammar import parse
    from stcn.lexical import Lexicon
    from stcn.segment import segment
    from run_research import replay_case,write_line

    frozen,pins,version = verify_environment(args.build/"semantic-learning-02/ref-fda",**paths)
    from fda.core import RunContext,digest
    options = Namespace(cap=PROFILE["native_capture_cap"],training_capture=True,route="b",budget=768,
                        historical_trace=False,run="STCN01-native")
    sockets = deny_network()
    seg_weights = read(args.seg_weights) if args.seg_weights else None
    output = args.out/f"pred-{args.shard}.jsonl.gz"
    tmp=output.with_suffix(".gz.pending")
    if output.exists() or tmp.exists():
        raise FileExistsError("native output already exists")
    stats,drops=Counter(),Counter()
    started=perf_counter()
    with open_engine(frozen,arm="ABCD",knowledge=False,source_overlay=source_overlay,
                     event_weights=params["event_weights"],role_weights=params["role_weights"],
                     root_weights=params["root_weights"],**paths) as engine, gzip_open(
                         tmp,"xt",encoding="utf8",newline="\n",compresslevel=3
                     ) as stream:
        known=frozenset(key for key,frames in engine.frames.items() if frames)
        with Lexicon(engine=engine,ud_index=args.ud_index) as lexicon:
            for offset,row in enumerate(rows(args.inputs)):
                if offset % args.shards != args.shard:
                    continue
                if set(row)!={"id","text"}:
                    raise ValueError("unapproved input field")
                text=row["text"]
                context = RunContext(digest([text]),version,pins,PROFILE | {"arm":"ABCD",
                                     "parameters":WEIGHTS,"student":"STCN01"},route="b")
                paths0=segment(text,lexicon,weights=seg_weights,k=4) if len(text)<=384 else ()
                if paths0:
                    choices=[(candidate,parse(candidate["tokens"],verb_forms=known)) for candidate in paths0]
                    path,forest=max(choices,key=lambda item:item[0]["score"]+
                                    (0.35 if item[1]["clauses"] else 0.))
                    with integrate(engine,text,path["tokens"],forest,mode="counters") as bridge:
                        out,_,trace=replay_case(engine,row["id"],[text],context,options,"full")
                    stats["bridged"]+=1
                    stats["syntax_complete"]+=forest["status"]=="COMPLETE_SYNTAX"
                    stats["syntax_limited"]+=bool(forest["limits"])
                    stats["bridge_solver_graphs"]+=len(bridge.graphs)
                    stats["unknown_segmentation_tokens"]+=path["trace"]["unknown_tokens"]
                else:
                    # Keep registered membership even when the STCN path cannot
                    # supply a legal partition. This is a disclosed E3 fallback.
                    out,_,trace=replay_case(engine,row["id"],[text],context,options,"full")
                    stats["unbridged_missing_path_or_budget"]+=1
                drops.update(trace["parents"])
                state=out["turns"][-1].get("state") or {}
                stats["verified_world_writes"]+=bool(state.get("verified_world_write"))
                stats["external_actions"]+=bool(state.get("external_action"))
                stats["cases"]+=1
                write_line(stream,out)
        if sockets or stats["external_actions"] or stats["verified_world_writes"]:
            raise RuntimeError("unexpected research runtime side effect")
    if code_pins()!=code:
        raise RuntimeError("student code changed during worker replay")
    tmp.rename(output)
    data={"cases":stats["cases"],"input_sha256":PROMPTS,"prediction_sha256":sha(output),
          "stats":stats,"dropped":drops,"socket_attempts":sockets,"profile":PROFILE,
          "upstream":version,"pinned_assets":pins,"weight_sha256":sha(epoch),
          "source_overlay_sha256":sha(source_overlay),
          "ud_train_index_sha256":sha(args.ud_index),"segmentation_delta_sha256":sha(args.seg_weights) if args.seg_weights else None,
          "candidate_source_pins":code,
          "wall_seconds":perf_counter()-started}
    save(output.with_name(output.name+".receipt.json"),data)
    print(args.shard,json.dumps(stats))


def launcher():
    exe=Path(sys.executable)
    result=str(exe) if exe.is_file() else which("python")
    if not result:
        raise RuntimeError("missing Python worker launcher")
    return result


def environment():
    env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1","PYTHONUTF8":"1"}
    env.pop("PYTHONPATH",None)
    return env


def run(args):
    expected,_,_=authoritative(args.build)
    inputs=expected.resolve(strict=True)
    count=verify_prompts(inputs)
    if not args.ud_index or not 1<=args.shards<=8:
        raise ValueError("required train-only POS index or valid shards")
    args.out.mkdir(parents=True,exist_ok=False)
    command=[launcher(),"-B","-X","utf8",str(Path(__file__).resolve()),"worker",
             "--build",str(args.build),"--inputs",str(inputs),"--out",str(args.out),
             "--ud-index",str(args.ud_index),"--shards",str(args.shards)]
    if args.seg_weights:
        command+=["--seg-weights",str(args.seg_weights)]
    start=perf_counter()
    code=code_pins()

    def replay(shard):
        with (args.out/f"native-{shard}.log").open("xb") as log:
            child=subprocess.run([*command,"--shard",str(shard)],cwd=TASK,
                                 stdout=log,stderr=subprocess.STDOUT,env=environment(),
                                 timeout=args.timeout,check=False)
        if child.returncode:
            raise RuntimeError(f"native shard {shard} exited {child.returncode}; inspect private log")
        data=args.out/f"pred-{shard}.jsonl.gz"
        receipt=read(data.with_name(data.name+".receipt.json"))
        if sha(data)!=receipt["prediction_sha256"] or receipt["socket_attempts"] or receipt["candidate_source_pins"]!=code:
            raise ValueError("native worker receipt does not match predictions")
        return receipt

    with ThreadPoolExecutor(max_workers=args.shards) as pool:
        receipts=list(pool.map(replay,range(args.shards)))
    if sum(item["cases"] for item in receipts)!=count or code_pins()!=code:
        raise ValueError("incomplete native inference")
    summary={"status":"PASS","cases":count,"input_sha256":PROMPTS,"predictions":receipts,
             "profile":PROFILE,"predictor_received_references":False,"candidate_source_pins":code,
             "wall_seconds":perf_counter()-start}
    save(args.out/"REPLAY_RECEIPT.json",summary)
    print("ALL LABEL-FREE PREDICTIONS COMPLETE",count,round(summary["wall_seconds"],2))


def grade(args):
    prompt,label,_=authoritative(args.build)
    verified=verify_prompts(prompt)
    if sha(label)!=REFERENCES:
        raise ValueError("frozen grading reference custody mismatch")
    native=read(args.out/"REPLAY_RECEIPT.json")
    if native["cases"]!=verified or native["input_sha256"]!=PROMPTS or native["profile"]!=PROFILE:
        raise ValueError("stale native replay scope")
    fr01=args.build/"fda-repair-01"
    comparator=fr01/"worktree/research/fda-repair-01/tools/grade_native.py"
    scored=args.out/"graded"
    subprocess.run([launcher(),"-B","-X","utf8",str(comparator),"--build",str(args.build),
                   "--inputs",str(prompt),"--labels",str(label),"--out",str(scored),
                   "--arm","E3",str(fr01/"private/native-e3"),
                   "--arm","FR01",str(fr01/"private/native-b-final"),
                   "--arm","STCN01",str(args.out)],cwd=TASK,env=environment(),timeout=args.timeout,check=True)
    summary=read(scored/"NATIVE_METRICS.json")
    for name in ("E3","FR01"):
        actual=summary["arms"][name]["scopes"]["native_fit"]
        if tuple(actual[k] for k in ("cases","correct_joint_domain","legacy_partial_objective","nonzero_gradient"))!=(985,5,10,1):
            raise ValueError("historical scorer did not match frozen published numerator")
    if summary["historical_549_matched"]!=549:
        raise ValueError("historical subset definition changed")
    final=summary["arms"]["STCN01"]["scopes"]["native_fit"]
    counts=Counter()
    for shard in native["predictions"]:
        counts.update(shard["stats"])
    strict=final.get("correct_joint_domain",0)
    gate={"baseline":5,"candidate":strict,"net":strict-5,"target_net":20,
          "status":"PASS" if strict-5>=20 else "NOT_MET",
          "parameter_update_triggered":strict-5>=20 and final.get("nonzero_gradient",0)>0}
    data=summary|{"native_supervision_gate":gate,"default_profile":PROFILE,"e3_release":E3,
                  "forests":"frozen strictly aligned role domains with all projected roles",
                  "inference":{"stats":counts,"reference_supplied":False,"role_calculation_process_separate":True,
                               "os_filesystem_exclusion":False,"predictions_sha256":[x["prediction_sha256"] for x in native["predictions"]],
                               "candidate_pins":native["candidate_source_pins"],"seconds":native["wall_seconds"],
                               "weight_sha256":WEIGHTS,"segmentation_delta_sha256":native["predictions"][0]["segmentation_delta_sha256"]},
                  "reference_preserved":True,"scorer_sha256":sha(comparator)}
    save(args.report,data)
    print("G9",gate)


def explain(args):
    _,reference,_=authoritative(args.build)
    if sha(reference)!=REFERENCES:
        raise ValueError("frozen native reference differs")
    members={row["id"]:row["development_origin"] for row in rows(reference)}
    graded=args.out/"graded"
    baseline={row["id"]:row for row in rows(graded/"E3.private.jsonl")}
    candidate={row["id"]:row for row in rows(graded/"STCN01.private.jsonl")}
    if baseline.keys()!=candidate.keys() or baseline.keys()!=members.keys():
        raise ValueError("native transition membership mismatch")
    flags=("layout_matched","empty_type_guard","role_domain_observed","exact_role_domain",
           "correct_joint_domain","nonzero_gradient")

    def view(case):
        return {"observed_counts":{name:case["scope"].get(name,0) for name in flags},
                "strict_forests":[{key:item[key] for key in ("frame","construction","loss","gradient_l2","forest_counts")}
                                  for item in case["strict_forests"]]}

    changes=[]
    for case in baseline:
        left,right=baseline[case],candidate[case]
        delta={name:int(bool(right["scope"].get(name)))-int(bool(left["scope"].get(name))) for name in flags[-2:]}
        if any(delta.values()):
            changes.append({"cohort":members[case],"delta":delta,"E3":view(left),"STCN01":view(right)})
    summary={"membership":len(members),"changes":changes,"raw_text_or_case_ids_present":False,
             "meaning":"observed role-forest transitions, not a claim that one removed competitor is the sole cause",
             "private_score_sha256":{arm:sha(graded/(arm+".private.jsonl")) for arm in ("E3","STCN01")}}
    save(args.report,summary)
    print("NATIVE TRANSITION RECEIPT", len(changes))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("run","worker","grade","explain"))
    for name in ("build","out","inputs","report","ud-index","seg-weights"):
        p.add_argument("--"+name,type=Path,required=name in {"build","out"})
    p.add_argument("--shards",type=int,default=4)
    p.add_argument("--shard",type=int)
    p.add_argument("--timeout",type=int,default=300)
    args=p.parse_args()
    for key in ("build","out","inputs","report","ud_index","seg_weights"):
        path=getattr(args,key)
        if path is not None:
            setattr(args,key,path.resolve())
    if args.action in {"grade","explain"} and not args.report:
        p.error("the grading phase requires --report")
    {"run":run,"worker":worker,"grade":grade,"explain":explain}[args.action](args)
