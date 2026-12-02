"""Codex, 2026-12-02. Reproduce A-line local coverage and typed source participation."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

# Task entry point also works after source release extraction.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sl02.live import extend


_ASSETS = {
    "source": (Path("semantic-content-02/private/release.sqlite"),
               "42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991"),
    "overlay": (Path("semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"),
                "716e2b4acacf06ca7a769b2b2bc3f5690c04dbdd6956149c034258926540f69f"),
    "context_overlay": (Path("semantic-conversion-02/private/micls-context-r02.json"),
                         "b5468b77c991b138a8654ed170713ae8109df8380577a406aa9456ccb684d675"),
}
_NATIVE = "failure-diagnosis-01/private/native"
_ORIGINAL = (
    ("classifier", "两家沿海企业", "企业", "organization", {"quantity":2, "modifiers":["沿海"]}),
    ("genitive", "公司的技术团队", "团队", "organization", {"modifiers":["技术"], "attributed_to":{"name":"公司"}}),
    ("layered-structure", "这座新型科研楼", "科研楼", "building", {"determiner":"这", "modifiers":["新型"]}),
    ("institution", "北京大学研究中心", "研究中心", "organization", {"attributed_to":{"name":"大学"}}),
    ("coordinate", "油桶和保温杯", "油桶和保温杯", "container", {"members":[{"name":"油桶"},{"name":"保温杯"}]}),
    ("relative-time", "小李刚制作的便携收音机", "收音机", "device",
        {"relative":{"predicate":"manufacture","head_role":"theme","roles":{"agent":{"name":"小李"}},"adverbial":"刚"}}),
    ("hownet-head", "备用扳手", "扳手", "tool", {"modifiers":["备用"]}),
    ("cow-head", "大型快餐店", "快餐店", "restaurant", {"modifiers":["大型"]}),
)
_FULL = (
    ("hownet-head", "老师购买了备用扳手。", "扳手", "备用"),
    ("cow-head", "学生购买了大型快餐店。", "快餐店", "大型"),
    ("determiner-modifier", "小红买了这个便携测量仪。", "测量仪", "便携"),
    ("long-quantity", "老师买了三百二十三件便携设备。", "设备", "便携"),
)
_NEGATIVE = (
    ("unlicensed-classifier", "两名柜子", "柜子", "container", {"quantity":2}),
    ("unlicensed-functional", "研发梨", "梨", "fruit", {"modifiers":["研发"]}),
    ("unsupported-proper-sequence", "冃欬怏嵩", "冃欬怏嵩", "organization", {}),
    ("incompatible-coordination", "苹果和法官", "苹果和法官", "entity", {"members":[{"name":"苹果"},{"name":"法官"}]}),
)


def _sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def _rows(path):
    with path.open(encoding="utf8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def contains(actual,target):
    if isinstance(target,dict):
        return isinstance(actual,dict) and all(k in actual and contains(actual[k],v) for k,v in target.items())
    if isinstance(target,list):
        return isinstance(actual,list) and len(actual)==len(target) and all(
            contains(a,b) for a,b in zip(actual,target))
    return actual==target


def _is_exact(row,target_type,target_form,select):
    from scvc02.teacher import is_a
    graph=row.graph
    return graph.get("name")==target_form and is_a(graph.get("type"),target_type) and contains(graph,select)


def _source_label(row):
    keys=row.evidence
    result=[]
    if any("COW-1.1:" in value for value in keys):
        result.append("COW")
    if any("HOWNET-OPEN:" in value or ":HOWNET:" in value for value in keys):
        result.append("HOWNET")
    if any(":MICLS:" in value or "MiCLS:" in value for value in keys):
        result.append("MICLS")
    return result


def _native_cases(build):
    directory=build/_NATIVE
    evaluated={x["id"] for x in _rows(directory/"handoff-final.private.jsonl")}
    cases=[x for x in _rows(directory/"handoff-final.private.inputs.private.jsonl") if x["id"] in evaluated]
    if len(cases)!=68:
        raise ValueError("FDA native membership differs from the frozen intervention panel")
    return cases


def _normalize(raw):
    from scvc02.engine import SPAN_TRANSLATION
    compact=[]
    boundaries=[0]
    for token in raw:
        if not token.isspace():
            compact.append(token)
        boundaries.append(len(compact))
    return "".join(compact).translate(SPAN_TRANSLATION), boundaries


def run(args):
    fda=args.fda.resolve()
    sys.path.insert(0,str(fda/"fda-task"))
    from adapters.live import load_engine, observe
    from fda.core import RunContext, digest

    attempts=Counter()
    def socket_forbidden(event,_data):
        if event.startswith("socket."):
            attempts[event]+=1
            raise RuntimeError("A-line probe may not access sockets")
    sys.addaudithook(socket_forbidden)
    assets={key:args.build/path for key,(path,expected) in _ASSETS.items()}
    for key,path in assets.items():
        if _sha(path)!=_ASSETS[key][1]:
            raise ValueError("frozen asset changed: "+key)
    stable_cases=_native_cases(args.build)
    snapshot=fda/"frozen"
    checkpoint=snapshot/"checkpoint.json"
    release=json.loads((snapshot/"FROZEN_REPLAY.json").read_bytes())
    if _sha(checkpoint)!=release["checkpoint_sha256"]:
        raise ValueError("wrong checkpoint")
    counts={}
    scope=[]
    public={}
    touched={}
    full_replays={}
    for label, enabled, disabled in (("stock",False,()),("A",True,()),
         ("A_without_COW",True,("COW",)),("A_without_HowNet",True,("HOWNET",)),
         ("A_source_restore",True,())):
        engine=extend(load_engine(snapshot/"research",checkpoint=checkpoint,
                                    disabled=disabled,knowledge=True,**assets),nominal=enabled)
        from sl02.registry import LEXICAL
        from sl02.nominal import EXTRA_LEXICAL

        touched[label] = {
            "teacher_nominal_senses_present":len({item.key for entries in engine.lexicon.values() for item in entries
                                                 if item.key.startswith("OA:SL02:TEACHER:LEX:")}),
            "declared_seed_records":len(LEXICAL), "declared_extended_senses":len(EXTRA_LEXICAL),
        }
        variant=Counter()
        durations=[]
        authored={}
        for family, raw, name, typ, selection in (*_ORIGINAL,*_NEGATIVE):
            work=engine.analysis_type(engine,raw,"b",2048,{},False,24,False,forest=None)
            start=perf_counter()
            local=work.nominal(0,len(raw))
            durations.append((perf_counter()-start)*1000)
            matches=[r for r in local if _is_exact(r,typ,name,selection)]
            authored[family]={"match":bool(matches),"sources":sorted({s for m in matches for s in _source_label(m)}),
                              "certain":any(r.certain for r in matches)}
        for sample in stable_cases:
            ident, raw, proposed=sample["id"],sample["text"],sample["contract"]
            text, offsets = _normalize(raw)
            context=RunContext(digest([raw]),release["runtime_commit"],
                         {name:_ASSETS[name][1] for name in assets},
                         {"budget":2048,"scope":"ROLE_SPAN_ONLY"},route="b")
            with observe(engine,context,"full",1600,run_id="sl02-a-shared-span",case_id=ident) as capture:
                work=engine.fda_work_type(engine,text,"b",2048,{},False,24,False,forest=None)
                frame=engine.frame_contract(proposed["predicate"])
                types={item.name:item for item in frame.roles}
                observed=[]
                start=perf_counter()
                for role in proposed["roles"]:
                    a,b=role["span"]
                    options=work.nominal(offsets[a],offsets[b])
                    strict=[r for r in options if types[role["role"]].accepts(r.graph) and r.certain]
                    variant["roles"]+=1
                    variant["nonempty_role_spans"]+=bool(options)
                    variant["explicit_typed_role_spans"]+=bool(strict)
                    variant["surface_exact_and_typed"]+=any(r.graph.get("name")==text[offsets[a]:offsets[b]]
                                                            for r in strict)
                    for key in {s for r in strict for s in _source_label(r)}:
                        variant["typed_support_from_"+key]+=1
                    observed.append({"role":role["role"],"span":role["span"],
                                     "candidates":[r.graph for r in options],
                                     "certain_typed":[r.graph for r in strict],
                                     "graph_evidence":[list(r.evidence) for r in strict]})
                durations.append((perf_counter()-start)*1000)
            variant["occurrences"]+=1
            variant["all_slots_nonempty"]+=all(r["candidates"] for r in observed)
            variant["all_slots_certain_typed"]+=all(r["certain_typed"] for r in observed)
            variant["candidate_calls"]+=work.used
            chart=getattr(work,"sl02_nominal_chart",None)
            if chart:
                variant["observed_packed_nodes"]+=len(chart.nodes)
                variant["shape_plan_cache_hits"]+=chart.hit
                variant["omitted_witness_edges"]+=chart.omitted_edges
            evidence=capture.receipt()
            scope.append({"case":ident,"arm":label,"candidate_scope":"known nominal span only",
                          "roles":observed,"trace":evidence})
        variant["authored_positive_shapes"] = len(_ORIGINAL)
        variant["authored_positive_hits"] = sum(authored[name]["match"] for name,*_ in _ORIGINAL)
        variant["authored_negative_shapes"] = len(_NEGATIVE)
        variant["authored_negative_hits"] = sum(authored[name]["match"] for name,*_ in _NEGATIVE)
        variant["scope_sample_wall_p50_ms"]=median(durations)
        variant["scope_sample_wall_p95_ms"]=sorted(durations)[int(len(durations)*.95)-1]
        counts[label]=dict(variant)
        public[label]=authored
        full_replays[label]={}
        for route in ("a","b","joint"):
            scoped={}
            for family, raw, head, modifier in _FULL:
                result=engine.parse(raw,route,2048,trace=True,diagnostic=True)
                trace=result["trace"]
                interpretations=result["interpretations"]
                retained=[row for row in interpretations
                          if row["graph"].get("roles",{}).get("theme",{}).get("name")==head
                          and modifier in row["graph"]["roles"]["theme"].get("modifiers",())]
                scoped[family]={"target_retained":bool(retained),
                                "complete_target_candidates":sum(bool(row.get("complete")) for row in retained),
                                "status":result["status"],"used":trace.get("used"),
                                "target_source_evidence":sorted({
                                    source for row in retained for source in ("COW","HOWNET")
                                    if any(source in ref for ref in row.get("evidence",()))
                                }),
                                "trace_hints":[{
                                    key:br["sl02_nominal_chart"][key] for key in ("plan_hits","packed_nodes","lane_steps")
                                } for br in trace.get("branches",()) if "sl02_nominal_chart" in br]}
            full_replays[label][route]=scoped
        engine.sources.close()
    args.out.mkdir(parents=True,exist_ok=False)
    private=args.out/"A_SPAN_OBSERVATIONS.private.jsonl"
    with private.open("x",encoding="utf8",newline="\n") as stream:
        for row in scope:
            stream.write(json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n")
    report={"schema":"fda.sl02.a.span-audit.v1","scope":"FDA-identified 68 training instances with known spans, only candidate-domain probes",
            "fixed_runtime":release["runtime_commit"],"asset_hashes":{key:expected for key,(_,expected) in _ASSETS.items()},
            "checkpoint_sha256":_sha(checkpoint),"observed_socket_attempts":dict(attempts),
            "aggregate":counts,"authored_shapes":public,
            "installed_lexical_scope":touched,"full_parse_authored":full_replays,
            "source_restore_aggregate_exact": {k:v for k,v in counts["A"].items() if "wall_" not in k}
                == {k:v for k,v in counts["A_source_restore"].items() if "wall_" not in k},
            "full_shape_restore_exact":full_replays["A"]==full_replays["A_source_restore"],
            "private_trace_sha256":_sha(private),"private_trace_bytes":private.stat().st_size}
    (args.out/"A_SPAN_AGGREGATE.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(counts,ensure_ascii=False))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--fda",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args())
