"""Codex, 2026-12-02. Execute label-free capability probes through frozen SL02."""
from argparse import ArgumentParser
from dataclasses import asdict, is_dataclass
from gzip import open as gzip_open
import json
from pathlib import Path
import sys
from time import perf_counter


KEEP = {
    "input": {"ORIGINAL_TO_COMPACT"},
    "lexical": {"NOMINAL_CANDIDATES"},
    "sl02_nominal": {"CONSTITUENT_CANDIDATE"},
    "binding": {"ROLE_ASSIGNMENTS"},
    "sl02_event": None,
    "root_pre_forest": {"RANKED_INPUT_TO_FOREST"},
    "root_before_beam": {"INHERITED_PREBEAM_ROOT"},
    "validation": None,
    "query_parse": {"MEMORY_QUESTION_ROWS"},
    "retrieval": None,
    "state": {"PRIVATE_SESSION_SNAPSHOT"},
}


def check_frozen(root, app):
    from sl02.runtime import checksum
    manifest = json.loads((root / "RELEASE_MANIFEST.json").read_bytes())
    for name, expected in manifest["runtime_and_replay_tools_sha256"].items():
        if checksum(app/name) != expected:
            raise ValueError(f"Frozen code path changed: {name}")
    return manifest


def view_rows(rows):
    return [{"graph": row.graph, "certain": row.certain, "evidence": row.evidence}
            for row in rows]


def portable_observation(value):
    # One real query witness contains a frozen Layout dataclass. Copy only its
    # fields into the private observation, never into live parser state.
    if is_dataclass(value) and not isinstance(value,type):
        return portable_observation(asdict(value))
    if isinstance(value,dict):
        return {key:portable_observation(child) for key,child in value.items()}
    if isinstance(value,(list,tuple)):
        return [portable_observation(child) for child in value]
    return value


def observe_case(engine, ident, turns, mode):
    from adapters.live import observe
    from fda.core import RunContext, digest
    from scvc02.engine import SPAN_TRANSLATION
    from tools.run_live import memory_state, portable_detail, projection
    from run_research import _lean

    context = RunContext(digest(turns), "FDA02-capability-frozen", {}, {"budget":2048})
    with observe(engine, context, mode, 2600, run_id="FDA02-DIAGNOSTIC", case_id=ident) as recorder:
        original = recorder.event

        def event(stage, kind, code, *args, **kwargs):
            codes = KEEP.get(stage, ())
            if codes is None or code in codes:
                return original(stage, kind, code, *args, **kwargs)

        recorder.event = event
        session = engine.session("b", 2048) if len(turns)>1 else None
        results = []
        for text in turns:
            actual = session.turn(text,trace=True) if session else engine.parse(
                text,"b",2048,trace=True,diagnostic=True)
            reduced = _lean(projection(actual))
            reduced["search_limited"] = bool(actual.get("search_limited") or
                                              actual.get("trace",{}).get("budget_exhausted"))
            results.append(reduced)
        observation = recorder.receipt()
        details = observation["private_detail"]
        selected = []
        for row in observation["recorder"]["events"]:
            detail = details[row["event_id"]]
            if row["code"] == "NOMINAL_CANDIDATES" and not detail["data"]:
                continue
            selected.append({"stage": row["stage"], "code": row["code"], **detail})
        memory = memory_state(session)

    # A whole-input rerun at the real nominal operation is a separate evidence arm.
    # It sees only the raw input, and is never substituted for the natural answer.
    local = []
    if len(turns) == 1:
        normalized = "".join(turns[0].split()).translate(SPAN_TRANSLATION).rstrip("。！？!")
        work = engine.analysis_type(engine, normalized, "b", 2048, {}, False, 16, False, forest=None)
        local = view_rows(work.nominal(0,len(normalized)))
    return portable_detail(portable_observation({
        "id":ident,"turns":results,"memory":memory,"observation":selected,
        "dropped":observation["recorder"]["dropped"],"isolated_nominal":local,
    }))


def run(opts):
    sl = opts.build / "semantic-learning-02"
    root=sl/"private/release-E3"
    app=root/"app"
    sys.path[:0]=[str(app),str(app/"tools")]
    from run_research import inputs, write_line
    from sl02.runtime import checksum, deny_network, load_json, open_engine, verify_environment
    manifest=check_frozen(root,app)
    source=opts.build/"semantic-content-02/private/release.sqlite"
    overlay=opts.build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite"
    context_overlay=opts.build/"semantic-conversion-02/private/micls-context-r02.json"
    source_overlay=root/"data/source_overlay.json"
    checkpoint=root/"data/release_weights.json"
    network=deny_network()
    env,assets,_=verify_environment(sl/"ref-fda",source,overlay,context_overlay)
    if checksum(source_overlay)!=manifest["private_source_overlay_sha256"] or checksum(checkpoint)!=manifest["weights_sha256"]:
        raise ValueError("SL02 source overlay or E3 weights changed")
    weights=load_json(checkpoint) if opts.arm=="E3" else {}
    out=opts.out
    tmp=out.with_suffix(".pending")
    if out.exists() or tmp.exists():
        raise FileExistsError(out)
    count=0
    start=perf_counter()
    with (
        open_engine(env, arm="" if opts.arm=="stock" else "ABCD",
                    source=source,overlay=overlay,context_overlay=context_overlay,
                    source_overlay=source_overlay, event_weights=weights.get("event_weights"),
                    root_weights=weights.get("root_weights"),role_weights=weights.get("role_weights")) as engine,
        gzip_open(tmp,"xt",compresslevel=3,encoding="utf-8",newline="\n") as output,
    ):
        for ident,turns in inputs(opts.inputs,opts.shard,opts.shards):
            write_line(output,observe_case(engine,ident,turns,"full"))
            count+=1
    tmp.rename(out)
    report={"arm":opts.arm,"cases":count,"input_sha256":checksum(opts.inputs),
            "output_sha256":checksum(out),"source_assets":assets,
            "candidate_commit":manifest["candidate_commit"],"socket_attempts":network,
            "seconds":perf_counter()-start,"shard":opts.shard,"shards":opts.shards}
    out.with_suffix(".receipt.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for name in ("build","inputs","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--arm",choices=("stock","E0","E3"),required=True)
    parser.add_argument("--shard",type=int,default=0)
    parser.add_argument("--shards",type=int,default=1)
    run(parser.parse_args())
