"""Codex, 2026-12-03. Run public grammar probes through FR01 on real source assets."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
from pathlib import Path
import json
import sys
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.grammar import parse, registry
from stcn.bridge import integrate, digest


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def lexical(engine, row):
    out = []
    for tok in row["tokens"]:
        item = dict(tok)
        choices = list(engine.lexicon.get(tok["text"],())) + list(engine.source_lexemes(tok["text"]))
        item["senses"] = [{"pos":entry.category,"type":entry.semantic_type,"evidence":entry.evidence}
                          for entry in choices]
        out.append(item)
    return out


def projection(raw):
    return [raw["status"],raw["graph"], [(row["graph"],row["score"],row["complete"])
                                        for row in raw["candidates"]],raw["decision"]]


def run(engine, prompts):
    probe = Counter()
    samples = []
    begin = perf_counter()
    for row in prompts:
        original = engine.parse(row["text"],"b",2048,diagnostic=True)
        tokens = lexical(engine,row)
        forest = parse(tokens,engine.frames)
        with integrate(engine,row["text"],tokens,forest,legacy=True) as active:
            output = engine.parse(row["text"],"b",2048,diagnostic=True)
        with integrate(engine,row["text"],tokens,forest,enabled=False):
            restored = engine.parse(row["text"],"b",2048,diagnostic=True)
        info = active.summary()
        probe["restore_equal"] += projection(original)==projection(restored)
        probe["cases"] += 1
        probe["candidate_cases"] += bool(info["graph_sha256"])
        probe["frozen_proposal_graphs"] += len(info["graph_sha256"])
        probe["syntax_complete"] += forest["status"]=="COMPLETE_SYNTAX"
        probe["bounded_syntax"] += bool(forest["limits"])
        probe["typed_nominal_compositions"] += info["counts"].get("CHART_TO_TYPED_NOMINAL",0)
        probe["typed_phrase_cases"] += bool(active.nominal_values)
        probe["phrase_chart_origins"] += sum(v["origin"]=="chart" for v in active.nominal_values)
        probe["phrase_unique_choice"] += active.phrase_graph is not None
        probe["verified_world_write"] += bool((output.get("state") or {}).get("verified_world_write"))
        probe["external_action"] += bool((output.get("state") or {}).get("external_action"))
        samples.append({"case":row["id"],"syntax":forest["status"],"nodes":len(forest["nodes"]),
                        "off":original["status"],"on":output["status"],
                        "ranked_output_changed":projection(original)!=projection(output),
                        "frozen_graphs":len(info["graph_sha256"]),
                        "rule_proposals":info["counts"].get("SYNTAX_TO_FRAME_LAYOUT",0),
                        "nominal_compositions":info["counts"].get("CHART_TO_TYPED_NOMINAL",0),
                        "typed_phrase_candidates":len(active.nominal_values),
                        "chart_origins":sum(v["origin"]=="chart" for v in active.nominal_values),
                        "phrase_graph_sha256":digest(active.phrase_graph) if active.phrase_graph else None,
                        "legacy_split_rejections":sum(v for k,v in info["counts"].items() if "SPLITS_TOKEN" in k),
                        "introduced_role_target":sorted({event["detail"]["frame"] for event in info["events"]
                                                         if event["code"]=="FROZEN_SOLVER_GRAPH"})})
    return {"summary":probe,"samples":samples,"seconds":perf_counter()-begin}


def main(args):
    build = args.build
    root = build/"semantic-learning-02"
    app = args.app or root/"private/release-E3/app"
    private = root/"private/release-E3"
    sys.path.insert(0,str(app))
    from sl02.runtime import verify_environment,open_engine,load_json,deny_network
    loc = {"source":build/"semantic-content-02/private/release.sqlite",
           "overlay":build/"semantic-conversion-02/private/evaluation/final-offline-paired/stage/state/source_contracts.sqlite",
           "context_overlay":build/"semantic-conversion-02/private/micls-context-r02.json"}
    options = loc if args.full_assets else {"overlay":loc["overlay"], "context_overlay":loc["context_overlay"]}
    pins, assets, version = verify_environment(root/"ref-fda",**options)
    socket_attempts = deny_network()
    data = [json.loads(line) for line in args.inputs.read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(set(item)!={"id","text","tokens","arm"} or not item["id"].startswith("STCN-PUB-") for item in data):
        raise ValueError("grammar probe accepts only public development inputs")
    weight_path = private/"data/release_weights.json"
    source_overlay = private/"data/source_overlay.json"
    with open_engine(pins,arm="ABCD",source_overlay=source_overlay,**options,**load_json(weight_path)) as engine:
        report = run(engine,data)
    report.update(runtime=version,assets=assets,source_overlay_sha256=sha(source_overlay),weights_sha256=sha(weight_path),
                  public_inputs_sha256=sha(args.inputs),derivation_source="SL02 ABCD observed engine",
                  registry_sha256=digest(registry()),network_attempts=dict(socket_attempts))
    args.out.write_bytes((json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8"))
    print(json.dumps(report["summary"],ensure_ascii=False))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for name in ("build","inputs","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--app",type=Path)
    parser.add_argument("--full-assets",action="store_true")
    main(parser.parse_args())
