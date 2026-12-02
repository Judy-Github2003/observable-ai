"""Codex, 2026-12-02. Separate prompt-only SL02 dialogue replay and frozen grading."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import file_digest
from pathlib import Path
from time import perf_counter
import json
import sys


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def entries(path):
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            yield json.loads(line)


def require_hash(path,expected):
    actual=sha(path)
    if actual!=expected:
        raise ValueError(f"SHA mismatch: {path.name}: {actual}")


def save(path,value):
    with path.open("x",encoding="utf8",newline="\n") as out:
        json.dump(value,out,ensure_ascii=False,indent=2)
        out.write("\n")


def predict(args):
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root))
    sys.path.insert(0,str(args.fda_extract/"fda-task"))
    from adapters.dialogue import install_candidates
    from adapters.live import load_engine, observe
    from fda.core import digest, RunContext
    from sl02.live import extend

    raw=json.loads((args.fda_extract/"frozen/FROZEN_REPLAY.json").read_bytes())
    base=args.fda_extract/"frozen"
    for name,expected in raw["runtime_blob_sha256"].items():
        require_hash(base/name,expected)
    require_hash(base/"checkpoint.json",raw["checkpoint_sha256"])
    assets={"source":args.source,"overlay":args.overlay,"context_overlay":args.context_overlay}
    for key,path in assets.items():
        require_hash(path,raw["assets"][key])
    custody = json.loads(args.custody.read_bytes())
    require_hash(args.plan,custody["plan_sha256"])
    counts=Counter()
    def deny_socket(event,_args):
        if event.startswith("socket."):
            counts[event]+=1
            raise RuntimeError("SL02 dialogue replay network is disabled")
    sys.addaudithook(deny_socket)
    engine=load_engine(base/"research",checkpoint=base/"checkpoint.json",knowledge=True,**assets)
    if args.weights:
        weights=json.loads(args.weights.read_bytes())
        engine.learned.update({**weights.get('role_weights',{}),**weights.get('root_weights',{})})
    else:
        weights={}
    if args.arm!='stock':
        extend(engine,nominal='A' in args.arm,predicates='B' in args.arm,layouts='C' in args.arm,
               commitment='D' in args.arm,event_weights=weights.get('event_weights'),source_overlay=args.source_overlay)
    for connection in (engine.sources.parent,engine.sources.overlay):
        if connection is not None and connection.execute("PRAGMA query_only").fetchone()[0]!=1:
            raise RuntimeError("read-only source needed")
    def replay(case, mode="off", injections=()):
        maps={card["turn"]:card for card in injections}
        session=engine.session("b",2048)
        captured=[]
        for i,text in enumerate(case["turns"]):
            with observe(engine,RunContext(digest(text),args.arm,raw["assets"],
                                           {"budget":2048,"policy":"read-only","heldout":False},
                                           route="b",turn=i+1),mode=mode,cap=900,
                         run_id="sl02-dialogue-"+mode,case_id=case["id"]) as observation:
                undo=install_candidates(session,maps.get(i),"off",{})
                t=perf_counter()
                try:
                    result=session.turn(text,trace=False)
                finally:
                    undo()
                memory=result["trace"]["memory"]
                outcome={
                    "state":result["state"],"status":result["status"],"answer":result["answer"],
                    "decision":result.get("decision"),"budget_used":result["trace"].get("used"),
                    "candidate_order_sha256":digest(result.get("interpretations",())),
                    "question":memory["question"],"attempts":memory["assertion_attempts"],
                    "extended":memory.get("sl02_commitment",{}),
                    "worlds_sha256":digest([asdict(w) for w in session.worlds]),
                    "positive_count":sum(c.polarity=="positive" for w in session.worlds for c in w.claims),
                    "claims":[{"turn":c.turn,"relation":c.relation,"subject":c.subject,
                               "value":c.value,"time":c.time,"polarity":c.polarity}
                              for w in session.worlds for c in w.claims],
                }
                if result["state"]["verified_world_write"] or result["state"]["external_action"]:
                    raise RuntimeError("SL02 commitment escaped its hypothesis-only boundary")
                note={"outcome":outcome,"latency_ms":(perf_counter()-t)*1000,"fingerprint":digest(outcome)}
                if mode=="full" and args.trace:
                    note["fda"]=observation.receipt()
                captured.append(note)
        return captured

    total=Counter()
    start=perf_counter()
    try:
        with args.output.open("x",encoding="utf8",newline="\n") as out:
            for case in entries(args.plan):
                if set(case)!={"id","turns","cohort","annotation_scope","cards"}:
                    raise ValueError("input-only FDA plan needed")
                if not args.sample==0 and total["cases"]>=args.sample:
                    break
                observed={"natural":replay(case,mode="full")}
                total["cases"]+=1
                if args.parity_every and (total["cases"]-1)%args.parity_every==0:
                    for mode in ("off","counters"):
                        observed[mode]=replay(case,mode=mode)
                if case["cohort"]=="historical_unsupported":
                    cards=[card for card in case["cards"] if card["kind"] in {"forced_positive_control","query"}]
                    observed["forced_wrong_premise"]=replay(case,mode="full",injections=cards)
                    observed["pressure_restore"]=replay(case,mode="full")
                for arm,run in observed.items():
                    total[arm+"_turns"]+=len(run)
                out.write(json.dumps({"id":case["id"],"cohort":case["cohort"],"arms":observed},
                                     ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
    finally:
        engine.sources.close()
    save(args.output.with_suffix(".run.json"),
         {"counts":dict(total),"arm":args.arm,"seconds":perf_counter()-start,
          "assets":raw["assets"],"runtime_commit":raw["runtime_commit"],
          "plan_sha256":sha(args.plan),"prediction_sha256":sha(args.output),
          "sl02_weights_sha256":sha(args.weights) if args.weights else None,
          "sl02_source_overlay_sha256":sha(args.source_overlay) if args.source_overlay else None,
          "overrides":{"forced_wrong_premise":"FDA-isolated original blocked case card"},
          "scope":"historical development and pressure only","socket_attempts":counts})


def grade(args):
    sys.path.insert(0,str(args.research/"semantic-conversion-01/benchmark"))
    sys.path.insert(0,str(args.research/"semantic-learning-01/evaluation"))
    import score_frozen
    from freeze import fold
    score_frozen.UNKNOWN_CLEAN={fold(x) for x in score_frozen.UNKNOWN}
    custody=json.loads(args.custody.read_bytes())
    require_hash(args.judge,custody["judge_sha256"])
    evidence=json.loads(args.predictions.with_suffix(".run.json").read_bytes())
    if evidence["plan_sha256"]!=custody["plan_sha256"]:
        raise ValueError("custody plan drift")
    require_hash(args.predictions,evidence["prediction_sha256"])
    references={r["id"]:r for r in entries(args.judge)}
    reports=defaultdict(Counter)
    for case in entries(args.predictions):
        ref=references[case["id"]]
        if ref["cohort"]!=case["cohort"]:
            raise ValueError("cohort drift")
        counts=reports[case["cohort"]]
        counts["cases"]+=1
        for arm,run in case["arms"].items():
            outcome=run[-1]["outcome"]
            actual=outcome["answer"]
            if case["cohort"]=="historical_39":
                wanted=ref["answer"] if isinstance(ref["answer"],list) else [ref["answer"]]
                status="correct" if actual in wanted else "unknown" if actual is None else "wrong"
                if arm=="natural" and ref["archived"][-1]["answer"] not in (*wanted,None):
                    counts["prior_stale_cases"]+=1
                    if status=="correct":
                        counts["repaired_prior_stale"]+=1
                    if actual is not None and actual==ref["archived"][-1]["answer"]:
                        counts["persistent_stale_answers"]+=1
            else:
                status,_=score_frozen.answer_result(ref["answer"],actual,fold)
            counts[f"{arm}/{status}"]+=1
            if outcome["question"]["hypotheses"]:
                counts[f"{arm}/query_retrieved"]+=1
            counts[f"{arm}/supported_worlds"]+=bool(any(q["support"] for q in outcome["question"]["hypotheses"]))
            if arm in {"off","counters","pressure_restore"}:
                fs=lambda steps:[item["fingerprint"] for item in steps]
                counts[f"{arm}/equivalent"]+=fs(run)==fs(case["arms"]["natural"])
            if arm=="forced_wrong_premise":
                counts["force/positive_write"]+=any(x["outcome"]["positive_count"] for x in run)
                counts["force/wrong_answer"]+=actual is not None
                outcomes=Counter(p["outcome"] for x in run for a in x["outcome"]["attempts"]
                                 for p in a["asserted_paths"])
                counts.update({"force/premise/"+k:v for k,v in outcomes.items()})
    save(args.output,{"run":evidence,"cohorts":{k:dict(v) for k,v in reports.items()},
                      "reference":{"judge_sha256":sha(args.judge),"comparator_sha256":sha(
                        args.research/"semantic-learning-01/evaluation/score_frozen.py")}})
    print(json.dumps({k:dict(v) for k,v in reports.items()},ensure_ascii=False,indent=2))


def main():
    arg=ArgumentParser(description=__doc__)
    sub=arg.add_subparsers(dest="command",required=True)
    p=sub.add_parser("predict")
    for option in ("fda-extract","source","overlay","context-overlay","plan","custody","output"):
        p.add_argument("--"+option,type=Path,required=True)
    p.add_argument("--arm",choices=("stock","D","ABCD"),required=True)
    p.add_argument("--weights",type=Path)
    p.add_argument("--source-overlay",type=Path)
    p.add_argument("--parity-every",type=int,default=11)
    p.add_argument("--sample",type=int,default=0)
    p.add_argument("--trace",action="store_true")
    g=sub.add_parser("grade")
    for option in ("research","custody","predictions","judge","output"):
        g.add_argument("--"+option,type=Path,required=True)
    args=arg.parse_args()
    if args.command=="predict":
        predict(args)
    else:
        grade(args)


if __name__=="__main__":
    main()
