"""Codex, 2026-12-03. Run standard Chinese through the candidate and actual SL02 solver."""
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
import sys

from .io import E3, E3_WEIGHTS, digest, plain, read, sha
from .realize import render


@contextmanager
def open_runtime(locations, *, network_audit=True):
    app = Path(locations["app"]).resolve(strict=True)
    sys.path.insert(0,str(app))
    from sl02.runtime import open_engine, verify_environment, deny_network
    fda3 = locations.get("fda3")
    if fda3:
        sys.path.insert(0,str(Path(fda3).resolve(strict=True)))
    manifest_path = locations.get("manifest")
    weight_path = locations["weights"]
    if sha(weight_path) != E3_WEIGHTS:
        raise ValueError("Expected the frozen E3 parameters")
    if manifest_path:
        manifest = read(manifest_path)
        pins = {name: sha(app / name) for name in manifest["runtime_and_replay_tools_sha256"]}
        if pins != manifest["runtime_and_replay_tools_sha256"] or manifest["candidate_commit"] != E3:
            raise ValueError("The original application changed")
        if locations.get("source_overlay") and sha(locations["source_overlay"]) != manifest["private_source_overlay_sha256"]:
            raise ValueError("Expected the frozen native overlay")
    args = {key: locations.get(key) for key in ("source","overlay","context_overlay","source_overlay")}
    frozen, assets, upstream = verify_environment(locations["fda"],args["source"],args["overlay"],args["context_overlay"])
    weights = read(weight_path)
    sockets = deny_network() if network_audit else {}
    with open_engine(frozen, arm="ABCD", event_weights=weights.get("event_weights"),
                     role_weights=weights.get("role_weights"),root_weights=weights.get("root_weights"),**args) as engine:
        yield engine, assets, upstream, sockets


def stats(forest):
    return {"roots":forest.get("roots", ()), "node_count": len(forest.get("nodes",())),
            "status":forest.get("status"), "limit": "CHART_BUDGET" if isinstance(forest.get("limits"),dict)
            and any(forest["limits"].values()) else None}


def verb_forms(engine):
    return frozenset(key for key, frames in engine.frames.items() if frames)


def predict(row, engine, lexicon, *, weights=None, budget=2048, beam=16, cap=1300, mode="off",
            assets=None, upstream=None, enabled=True, legacy=True, grammar_feedback=True,
            computation_backend=None):
    from .input_contract import validate
    from .segment import segment
    from .grammar import parse
    from .bridge import integrate
    from .dialogue import conversation
    from adapters.live import observe
    from fda.core import RunContext
    from tools.run_live import projection
    started = perf_counter()
    try:
        validate(row)
    except (ValueError, KeyError, TypeError):
        outcome = {"id":row.get("id"),"arm":row.get("arm"),
                   "prediction":{"status":"REJECTED_INPUT","reason":"INPUT_CONTRACT_MISMATCH"}}
        return outcome | {"functional_sha256":digest(outcome),"latency_ms":1000*(perf_counter()-started)}
    ident, text, arm = row["id"], row["text"], row["arm"]
    if arm == "B" and len(text) > 384:
        outcome = {"id":ident,"arm":arm,"prediction":{"status":"PARTIAL","reason":"SEGMENTATION_BUDGET"}}
        return outcome | {"functional_sha256":digest(outcome),"latency_ms":1000*(perf_counter()-started)}
    known_verbs = verb_forms(engine)
    if arm == "B":
        paths = segment(text,lexicon,weights=weights,k=4)
        choices = [(path,parse(path["tokens"], verb_forms=known_verbs)) for path in paths]
        if not choices:
            raise ValueError("Segmenter emitted no covering path")
        selected = max(range(len(choices)), key=lambda i: choices[i][0]["score"] + (
            0.35 if grammar_feedback and choices[i][1].get("clauses") else 0.))
        path, forest = choices[selected]
        tokens = path["tokens"]
    else:
        tokens = lexicon.annotate(row["tokens"],forced_pos=arm in {"C","D"})
        paths, selected = [], None
        forest = parse(tokens,verb_forms=known_verbs,syntax_hint=row.get("syntax_hint"))
    context = RunContext(digest(text),upstream or E3,assets or {},{"route":"b","budget":budget,"beam":beam,
                         "arm":arm,"grammar_enabled":enabled},release="STCN01",route="b")
    audit_mode = "full" if mode in {"targeted","full"} else mode
    with observe(engine,context,audit_mode,cap,run_id="stcn01",case_id=ident) as observer:
        integrated = conversation(engine,text,tokens,known_verbs,observer,budget=budget,mode=mode,
                                  enabled=enabled,legacy=legacy) if enabled and arm!="D" else None
        if integrated is None:
            with integrate(engine,text,tokens,forest,enabled=enabled,legacy=legacy,mode=mode) as bridge:
                result = plain(projection(engine.parse(text,"b",budget,beam=beam,diagnostic=True,trace=True)))
                bridge_view = plain(bridge.summary())
            nomination, session = plain(bridge.phrase_graph), None
        else:
            result, context_trace = integrated
            bridge_view = {"mode":mode,"session_bridge":context_trace.pop("bridges"),
                           "graph_sha256":[],"events_dropped":0}
            nomination, session = None, context_trace
    terminal = result.get("graph")
    surface = render(terminal or nomination,tokens,forest)
    computed = None
    if computation_backend is not None:
        from .computation import compute
        computed = compute(tokens,backend=computation_backend)
    summary = stats(forest)
    output = {"id":ident, "arm":arm,"tokens":tokens,"forest":forest,"bridge":bridge_view,
              "prediction":result,"phrase":nomination,"realization":surface,"computation":computed,"session":session,
              "segmentations":[{"tokens":[{"start":token["start"],"end":token["end"]} for token in it["tokens"]],
                                "score":it["score"],"features":it["features"]} for it in paths],
              "segmentation_selected":selected}
    functional = digest({k:v for k,v in output.items() if k != "bridge"})
    receipt = None
    if mode in {"targeted","full"}:
        from .fda import install, opportunities
        install()
        native = observer.receipt()
        if mode == "targeted":
            native["private_detail"] = {k:v for k,v in native["private_detail"].items()
                                        if v.get("data") and isinstance(v["data"],dict)
                                        and (v["data"].get("frame") or v["data"].get("predicate"))}
        stages = {"stcn_boundaries":{"n":len(tokens),"ids":[it["id"] for it in tokens],
                   "span_hash":digest([(it["start"],it["end"]) for it in tokens])},
                  "stcn_lexicon":{"items":sum(len(it.get("senses",())) for it in tokens),
                   "raw_token_sha256":digest(tokens)},"stcn_syntax":summary,"stcn_bridge":bridge_view,
                  "stcn_realization":surface}
        receipt = opportunities(ident+"/"+mode,{"input_id":digest([ident,text]),"stages":stages},
                                native,mode=mode,budget=budget,beam=beam,chart_cap=1800)
    return output | {"functional_sha256":functional,"latency_ms":1000*(perf_counter()-started),
                     "observation":receipt}
