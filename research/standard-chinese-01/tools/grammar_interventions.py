"""Codex, 2026-12-03. Attribute grammar, token, POS and evidence changes on the real B route."""
from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn import bridge
from stcn.grammar import parse
from grammar_probe import lexical, projection, sha


def result(engine, row, *, mode="full", enabled=True, bad_evidence=False, forced=None, hint=None, legacy=True):
    tokens = lexical(engine,row)
    if forced:
        for token in tokens:
            if token["id"] in forced:
                token["pos"]=forced[token["id"]]
    forest = parse(tokens,engine.frames,syntax_hint=hint)
    t0=perf_counter()
    with patch.object(bridge,"EVIDENCE_PREFIX","" if bad_evidence else "OA:"):
        with bridge.integrate(engine,row["text"],tokens,forest,enabled=enabled,mode=mode,
                              legacy=legacy) as transaction:
            answer=engine.parse(row["text"], "b", 2048, trace=True, diagnostic=True)
    info=transaction.summary()
    checked=answer["trace"].get("validations",())
    return {"status":answer["status"], "projection_sha256":bridge.digest(projection(answer)),
            "answer_graph_sha256":bridge.digest(answer["graph"]) if answer.get("graph") else None,
            "syntax":forest["status"], "node_count":len(forest["nodes"]),
            "hints":forest["hint_receipt"], "candidate_count":len(answer["candidates"]),
            "actual_bridge_graphs":len(info["graph_sha256"]), "counts":info["counts"],
            "validator_issues":sorted({issue["code"] for v in checked for issue in v["issues"]}),
            "phrase_graph_sha256":bridge.digest(transaction.phrase_graph) if transaction.phrase_graph else None,
            "phrase_alternatives_n":len(transaction.nominal_values), "seconds":perf_counter()-t0,
            "verified_world_permission":answer["decision"].get("use_permissions",{}).get("verified_world"),
            "external_action_permission":answer["decision"].get("use_permissions",{}).get("external_actions")}


def coalesce(row,i):
    copy=dict(row)
    tokens=[dict(x) for x in row["tokens"]]
    first,second=tokens[i:i+2]
    first.update(text=first["text"]+second["text"],end=second["end"])
    copy["tokens"]=tokens[:i+1]+tokens[i+2:]
    return copy


def authored(words):
    pos,tokens=0,[]
    for index,word in enumerate(words):
        tokens.append({"id":f"t{index}","text":word,"start":pos,"end":pos+len(word)})
        pos+=len(word)
    return {"text":"".join(words),"tokens":tokens}


def main(args):
    root=args.build/"semantic-learning-02"
    e3=root/"private/release-E3"
    sys.path.insert(0,str(args.app or e3/"app"))
    from sl02.runtime import verify_environment,open_engine,load_json,deny_network
    kwargs={"overlay":args.build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
            "context_overlay":args.build/"semantic-conversion-02/private/micls-context-r02.json"}
    f, assets, v=verify_environment(root/"ref-fda",**kwargs)
    network=deny_network()
    public={r["id"]:r for r in map(json.loads,args.inputs.read_text(encoding="utf-8").splitlines())}
    suites={}
    with open_engine(f,arm="ABCD",source_overlay=e3/"data/source_overlay.json",
                     **kwargs,**load_json(e3/"data/release_weights.json")) as engine:
        row=public["STCN-PUB-011"]
        base=result(engine,row,enabled=False)
        malformed=result(engine,row,bad_evidence=True)
        fixed=result(engine,row)
        sham=result(engine,row)
        restored=result(engine,row,enabled=False)
        suites["R6-RULE-PROVENANCE"]={"baseline":base,"bad_evidence":malformed,"repair":fixed,"sham":sham,
                                     "restore":restored,"restore_matches":base["projection_sha256"]==restored["projection_sha256"],
                                     "sham_matches":fixed["projection_sha256"]==sham["projection_sha256"],
                                     "cause":"same emitted run domain rejected by frozen evidence contract when research rule namespace lacks OA"}
        row=public["STCN-PUB-012"]
        original=result(engine,row)
        merged=result(engine,coalesce(row,0))
        restored=result(engine,row)
        base=result(engine,row,enabled=False)
        base_merged=result(engine,coalesce(row,0),enabled=False)
        verb=next(token["id"] for token in row["tokens"] if token["text"] in engine.frames)
        forced=result(engine,row,forced={verb:"NOUN"})
        suites["R6-PREDICATE-BOUNDARY"]={"baseline":base,"boundaries":original,"wrong_boundaries":merged,
                                        "sham":base_merged,"restore":restored,"wrong_pos":forced,
                                        "sham_matches":base["projection_sha256"]==base_merged["projection_sha256"],
                                        "restore_matches":original["projection_sha256"]==restored["projection_sha256"],
                                        "cause":"prediction consumes explicit token endpoints and ordinary verb hypothesis; coalescing hides the real anchor"}
        probes=["STCN-PUB-001","STCN-PUB-002","STCN-PUB-005","STCN-PUB-008","STCN-PUB-012",
                "STCN-PUB-017","STCN-PUB-023","STCN-PUB-030","STCN-PUB-031","STCN-PUB-033"]
        modes=("off","counters","targeted","full")
        comparable=[]
        for key in probes:
            by_mode={mode:result(engine,public[key],mode=mode) for mode in modes}
            fields=("projection_sha256","phrase_graph_sha256","phrase_alternatives_n")
            stable=len({tuple(item[field] for field in fields) for item in by_mode.values()})==1
            comparable.append({"id":key,"identical":stable,"modes":by_mode})
        suites["R6-MODE-EQUIVALENCE"]={"panel":comparable,
                                       "matched":sum(row["identical"] for row in comparable),"request_count":len(comparable)}
        anchors = {
            "active":("小王","吃","了","苹果","。"),
            "passive":("苹果","被","小王","吃","了","。"),
            "disposal":("小王","把","苹果","吃","了","。"),
            "typed-negative":("石头","吃","了","苹果","。"),
            "double-object":("老师","给","了","同学","一","本","书","。"),
        }
        shapes={key:result(engine,authored(words),legacy=False) for key,words in anchors.items()}
        suites["R4-VOICE-ONLY"]={
            "inputs":anchors,"arms":shapes,
            "shared_core_graph":len({shapes[key]["answer_graph_sha256"] for key in
                                     ("active","passive","disposal")})==1 and shapes["active"]["answer_graph_sha256"] is not None,
            "scope":"legacy event generators disabled; the frozen target role solver and independent validator remained active",
        }
    report={"suites":suites,"scope":"Public authored development with frozen E3 light replay assets; non-blind.",
            "frozen_upstream":v,"pins":assets,"weights_sha256":sha(e3/"data/release_weights.json"),
            "network_attempts":dict(network),"case_evaluation":"single-turn parse; no session/fact writing entry"}
    args.out.write_bytes((json.dumps(report,ensure_ascii=False,indent=2)+"\n").encode("utf-8"))
    print({key:{k:x.get("status") if isinstance(x,dict) else x for k,x in row.items() if k!="panel"}
           for key,row in suites.items()})


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("build","inputs","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--app",type=Path)
    main(p.parse_args())
