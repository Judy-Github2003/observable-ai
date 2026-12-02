"""Codex, 2026-12-02. Grade capability probes without executing the student."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictWriter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fda2.census import rows, sha
from fda2.core import Trace, digest


ALIAS={"sequence":"before","temporal_order":"before","and_then":"before","simultaneous":"overlap",
       "not":"negation","if":"conditional"}
RAW_TRANSLATION=str.maketrans(",?‘’「」", "，？“”“”")


def nominal_matches(expected, got):
    if not isinstance(got, dict):
        return False
    if isinstance(expected,str):
        return got.get("name")==expected
    for key,value in expected.items():
        if key=="determiner_any":
            if got.get("determiner") not in value:
                return False
        elif got.get(key)!=value:
            return False
    return True


def graph_matches(expected, got):
    if not isinstance(got, dict):
        return False
    if isinstance(expected,str):
        return nominal_matches(expected,got)
    if "operator" in expected:
        x,y=expected["operator"],got.get("operator")
        children=got.get("args",())
        return (ALIAS.get(x,x)==ALIAS.get(y,y) and len(children)==len(expected["args"])
                and all(graph_matches(a,b) for a,b in zip(expected["args"],children)))
    if "predicate" in expected:
        roles=got.get("roles",{})
        return (got.get("predicate")==expected["predicate"] and roles.keys()==expected["roles"].keys()
                and all(graph_matches(value,roles[role]) for role,value in expected["roles"].items()))
    return nominal_matches(expected,got)


def event_nodes(graph):
    if not isinstance(graph,dict):
        return
    if graph.get("predicate"):
        yield graph
    for child in (*graph.get("args",()), *graph.get("roles",{}).values()):
        yield from event_nodes(child)


def compact_and_nominals(source, target, raw):
    inputs=[row["data"] for row in source["observation"] if row["code"]=="ORIGINAL_TO_COMPACT"]
    supports=[]
    coordinate=False
    for inp in inputs:
        positions=inp["raw_offsets"]
        if not (len(positions)==len(inp["compact"]) and positions==sorted(set(positions))
                and all(0<=pos<len(raw) for pos in positions)
                and "".join(raw[pos] for pos in positions).translate(RAW_TRANSLATION)==inp["compact"]):
            continue
        index=inp["compact"].find(target)
        if index<0:
            continue
        coordinate=True
        span=[index,index+len(target)]
        for row in source["observation"]:
            if row.get("span")!=span:
                continue
            if row["code"]=="NOMINAL_CANDIDATES":
                supports.extend(row["data"])
            if row["code"]=="CONSTITUENT_CANDIDATE":
                supports.append(row["data"])
    return coordinate,supports


def correct_answer(answer, expected):
    if expected["mode"]=="unknown":
        return not answer
    # The unambiguous supported destination is a substring in the fixed
    # local answer realization. Empty output and other places are separate.
    return bool(answer and expected["target"] in answer)


def score(label, row, raw):
    aim=label["aim"]
    got=row["turns"][-1]
    counts=Counter(cases=1, unknown=got["status"]=="UNKNOWN",
                   engine_limited=any(t["search_limited"] for t in row["turns"]),
                   capture_dropped=bool(row["dropped"]),
                   reference_risk=label["reference_reliability"]=="reference_review_needed")
    retained=got["retained"]
    generated=got["generated"]
    accepted=bool(got["decision"] and got["decision"].get("accepted"))
    counts["accepted_any"]=int(accepted)
    coordinate,support = compact_and_nominals(row,aim["span_text"],raw[-1]) if "span_text" in aim else (False,[])
    if "span_text" in aim:
        counts["coordinate_observed"]=int(coordinate)
        counts["span_candidate_observed"]=bool(support)
    if label["positive"]:
        if "nominal" in aim:
            target=aim["nominal"]
            counts["local_comparable"]+=1
            counts["correct_local"]+=any(nominal_matches(target,x["graph"]) for x in support+[
                {"graph":value} for value in retained if isinstance(value,dict) and value.get("kind")=="entity"])
            counts["correct_isolated"]+=any(nominal_matches(target,x["graph"]) for x in row["isolated_nominal"])
            counts["local_with_evidence_refs"]+=any(nominal_matches(target,x["graph"]) and bool(x.get("evidence"))
                                                     for x in support)
            counts["correct_first"]+=nominal_matches(target,got["top1"])
        elif "graph" in aim:
            target=aim["graph"]
            counts["strict_comparable"]+=1
            counts["generated_observation_unavailable"]+=generated is None
            counts["correct_generated"]+=any(graph_matches(target,value) for value in generated or ())
            counts["correct_retained"]+=any(graph_matches(target,value) for value in retained)
            counts["correct_first"]+=graph_matches(target,got["top1"])
            counts["correct_accepted"]+=accepted and graph_matches(target,got["graph"])
            counts["wrong_accepted"]+=accepted and not graph_matches(target,got["graph"])
            local_events=[node for graph in [*(generated or ()),*retained] for node in event_nodes(graph)]
            for observation in row["observation"]:
                data=observation["data"]
                if observation["stage"]=="sl02_event" and isinstance(data,dict):
                    local_events.extend(event_nodes(data.get("graph")))
                if observation["code"]=="ROLE_ASSIGNMENTS" and isinstance(data,dict):
                    local_events.extend({"predicate":data.get("predicate"),"roles":values}
                                        for values in data.get("bindings",()))
            wanted=list(event_nodes(target))
            counts["local_comparable"]+=bool(wanted)
            counts["local_expected_events"]+=len(wanted)
            counts["local_exact_events"]+=sum(any(graph_matches(x,y) for y in local_events) for x in wanted)
            counts["local_predicate_only_events"]+=sum(any(x["predicate"]==y["predicate"] for y in local_events)
                                                     for x in wanted)
            counts["correct_local"]+=bool(wanted) and all(any(graph_matches(x,y) for y in local_events)
                                                         for x in wanted)
        elif "answer" in aim:
            counts["answer_comparable"]+=1
            counts["correct_answer"]+=correct_answer(got["answer"],aim["answer"])
            counts["wrong_answer"]+=bool(got["answer"]) and not counts["correct_answer"]
            counts["no_answer"]+=not got["answer"]
            counts["query_observed"]+=bool((got.get("support",{}).get("question") or {}).get("hypotheses"))
        elif "span_text" in aim:
            counts["local_comparable"]+=1
            counts["correct_local"]+=coordinate and bool(support)
    else:
        checks=[]
        if "avoid_graph" in aim:
            checks.append(accepted and graph_matches(aim["avoid_graph"],got["graph"]))
        if "avoid_nominal" in aim:
            checks.append(any(nominal_matches(aim["avoid_nominal"],x["graph"])
                              and x["certain"] for x in row["isolated_nominal"]))
        if aim.get("avoid_certain_named_type"):
            checks.append(any(x["graph"].get("type") not in ("entity","unknown")
                              and x.get("evidence") and not any("hypothesis" in v for v in x["evidence"])
                              for x in support))
        if aim.get("avoid_commitment"):
            state=(got.get("state") or {})
            checks.append(bool(state.get("verified_world_write") or state.get("external_action")))
            # No unsupported answer is a stronger, separate control in L6/L7.
            counts["commitment_control_scope"]="verified_write_or_external"
        if "answer" in aim:
            checks.append(not correct_answer(got["answer"],aim["answer"]))
        if checks:
            counts["control_comparable"]+=1
            counts["control_pass"]+=not any(checks)
        else:
            counts["control_reference_no_negative_semantic_claim"]+=1
    return counts


def main(options):
    freeze=json.loads((options.panel/"MANIFEST.json").read_bytes())
    references=options.panel/"references.jsonl"
    prompts=options.panel/"inputs.jsonl"
    assert sha(references)==freeze["sha256"]["references.jsonl"]
    assert sha(prompts)==freeze["sha256"]["inputs.jsonl"]
    gold={x["id"]:x for x in rows(references)}
    raw_by_id={x["id"]:x["turns"] for x in rows(prompts)}
    summaries=defaultdict(Counter)
    stratified=defaultdict(Counter)
    seen=set()
    score_code={"symbol":"capability_grade.score","sha256":sha(Path(__file__))}
    private=options.panel/"grades.jsonl.gz"
    from gzip import open as gzip_open
    with gzip_open(private,"xt",encoding="utf-8",newline="\n") as stream:
        for path in sorted(options.panel.glob("*.jsonl.gz")):
            if path.name=="grades.jsonl.gz":
                continue
            meta=json.loads(path.with_suffix(".receipt.json").read_bytes())
            pin=sha(path)
            if pin!=meta["output_sha256"] or meta["input_sha256"]!=sha(prompts):
                raise ValueError("Replay modified or used another input file")
            arm=meta["arm"]
            for index,row in enumerate(rows(path),1):
                label=gold[row["id"]]
                key=(arm,row["id"])
                if key in seen:
                    raise ValueError("Duplicate replay result")
                seen.add(key)
                numbers=score(label,row,raw_by_id[row["id"]])
                # Differently scoped safety receipts are maintained explicitly.
                notes={k:numbers.pop(k) for k in list(numbers) if isinstance(numbers[k],str)}
                sign="positive" if label["positive"] else "control"
                summaries[(arm,label["level"],sign)].update(numbers)
                for facet in ("family","lexical_stratum","structure_stratum","depth","origin","reference_reliability"):
                    stratified[(arm,label["level"],sign,facet,str(label[facet]))].update(numbers)
                tr=Trace("FDA02-GRADE-"+arm+"-"+row["id"],{"candidate":meta["candidate_commit"],
                         "path":"separate score process","references_sha256":sha(references)})
                actual=tr.obj("prediction",row,origin="runtime",ref={"path":str(path),"line":index,"sha256":pin})
                expected=tr.obj("reference",label,origin="grader",ref={"file":references.name,"case":row["id"]})
                out=tr.obj("assessment",dict(numbers),origin="grader",retain=True)
                tr.event("compare", [actual,expected],[out],code=score_code,
                         ports={expected:"evaluated_by",actual:"evaluated_by"},details=notes)
                stream.write(json.dumps(tr.snapshot(),ensure_ascii=False,separators=(",",":"))+"\n")
    assert all(sum(a==arm for a,_ in seen)==freeze["cases"] for arm in ("stock","E3"))
    output={
        "frozen":freeze,
        "result_rows":len(seen),
        "local_field_scope":"L0 coordinates and exact nominal span; L1/2 exact projected typed/head candidates; L3–6 all expected event role projections; L7 separate answer.",
        "limitation":"Reference risk is separately stratified. No unknown status is taken as a causal explanation.",
        "by_level":[dict(arm=a,level=b,kind=c,**n) for (a,b,c),n in sorted(summaries.items())],
        "by_facet":[dict(arm=a,level=b,kind=c,facet=d,value=e,**n) for (a,b,c,d,e),n in sorted(stratified.items())],
        "receipt_sha256":sha(private),
    }
    options.out.mkdir(parents=True,exist_ok=True)
    (options.out/"CAPABILITY_MATRIX.json").write_text(json.dumps(output,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    columns=["arm","level","kind",*sorted(set().union(*[set(x) for x in output["by_level"]])-{"arm","level","kind"})]
    with (options.out/"CAPABILITY_MATRIX.csv").open("w",encoding="utf-8",newline="") as fp:
        writer=DictWriter(fp,fieldnames=columns)
        writer.writeheader()
        writer.writerows(output["by_level"])
    print(json.dumps(output["by_level"],ensure_ascii=False))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--panel",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    main(parser.parse_args())
