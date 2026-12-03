"""Codex, 2026-12-03. Incremental experimental arm routing with frozen SSE entry points."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
import sys

ROOT=Path(__file__).resolve().parents[1]
PARENT=ROOT.parent/"standard-chinese-01r"
sys.path.insert(0,str(PARENT))
from sse.assets import digest,open_student,read,sha
from sse.runtime import (_request, aligned, token_view, empty, admission, _semantics,
                         predict as predict_l0)
from sse.cores import render
from sse.grammar import analyze as legacy_analyze
from stcn.segment import segment
from .lexical import LexicalIndex,LayeredLexicon


@contextmanager
def open_environment(build=None, *, portable=False, lex_index=None, pos_model=None,valency=None,
                     seg_weights=None):
    from .pos import PosModel
    from .valency import ValencyProvider
    with ExitStack() as stack:
        base,seg,meta=stack.enter_context(open_student(build,portable=portable))
        if seg_weights is None:
            seg_weights=PARENT/"evidence/SEGMENTATION_WEIGHTS.json"
        seg=read(seg_weights)
        meta["segmentation_weights_sha256"]=sha(seg_weights)
        index=LexicalIndex(lex_index) if lex_index else None
        if index:
            stack.callback(index.close)
            meta["lexical_index_sha256"]=sha(lex_index)
        model=PosModel.load(pos_model) if pos_model else PosModel()
        meta["pos_model_sha256"]=sha(pos_model) if pos_model else None
        providers={mode:ValencyProvider(valency if mode!="legacy" else None,mode=mode)
                   for mode in ("legacy","explore","ud","open","compose")}
        meta["valency_sha256"]=sha(valency) if valency else None
        yield SimpleNamespace(base=base,lex=LayeredLexicon(base,index),index=index,model=model,
                              providers=providers,seg=seg,meta=meta)


def _grammar(profile, variant):
    if profile in {"L0","L1","L2"} and variant is None:
        return False
    return True


def _version(profile):
    """Three cumulative releases and an independently switched valency factor."""
    return dict(lex=profile in {"L2","L3","L5"},trained=profile in {"L3","L5"},
                valency=profile in {"L4","L5"})


def _annotation(request,env,arm, settings, *, morphology=True):
    if arm=="B":
        paths=segment(request["text"],env.base,weights=env.seg,k=4)
        if not paths:
            raise RuntimeError("frozen lattice has no spanning path")
        source=paths[0]["tokens"]
        observed=paths[0]["trace"]|{"selected_rank":paths[0]["trace"]["rank"],
                                  "fixed_baseline_lattice":True}
        supplied=False
    else:
        supplied=arm=="C"
        source=env.lex.annotate(request["tokens"],forced_pos=supplied,enrich=False)
        observed={"fixed_teacher_boundaries":True}
    if settings["lex"] and not supplied:
        source=env.lex.enrich(source,morphology=morphology)
    return [token_view(token,supplied) | {"new_evidence_hits":token.get("new_evidence_hits",0)}
            for token in source],observed


def analyze_reference(row,env, *, profile="L5"):
    """Create honest aligned token candidates for FDA reference encoding."""
    words=aligned(row["text"],row["tokens"])
    tokens=[token_view(t) for t in env.lex.annotate(words,enrich=_version(profile)["lex"])]
    return tokens,env.providers["open"]


def _compact_pos(tokens):
    return [{"id":t["id"],"span":t["span"],"lexical":t.get("pos_lexical_top1"),
             "context":t.get("pos_contextual"),"final":t["pos_selected"],
             "sources":sorted({s["source"] for s in t["sense_candidates"]}),
             "candidate_count":len(t["sense_candidates"]),"new_evidence_hits":t.get("new_evidence_hits",0),
             "routing":t.get("pos_route"),"routing_guard":t.get("pos_guard")}
            for t in tokens]


def predict(row,env, *, arm="A",profile="L5",observe=False,budget=4096,
            valency_mode=None,review=None,disabled=(),switches=None,context_strength=None):
    if profile not in {"L0","L1","L2","L3","L4","L5"}:
        raise ValueError("unknown SSE experiment arm")
    if profile=="L0":
        return predict_l0(row,env.base,env.seg,arm=arm,observe=observe,budget=budget,disabled=disabled)
    from .pos import finalize,guarded_context
    started=perf_counter()
    settings=_version(profile) if switches is None else {k:k in switches for k in ("lex","trained","valency")}
    if profile=="L1":
        result=predict_l0(row,env.base,env.seg,arm=arm,observe=False,budget=budget,disabled=disabled)
        if result["tokens"]:
            original=[t["pos_selected"] for t in result["tokens"]]
            tokens=env.model.analyze(result["tokens"],mode="dictionary",observe=observe)
            result["tokens"]=finalize(tokens,original,validated=result["admission"]["status"]=="ACCEPT")
        observations={"stage_input":{"id":row["id"]},"stage_pos":_compact_pos(result["tokens"]),
                      "stage_gate":result["admission"],"stage_lexical":{"prior":True}}
        return finish(result,observations,profile,started,env,observe,budget)

    events={"stage_input":{"id":row.get("id"),"input_hash":digest([row.get("id"),row.get("text")])}}
    try:
        request=_request(row,arm)
    except (TypeError,KeyError,ValueError) as error:
        result=empty(row.get("text"),admission("INPUT_CONTRACT",status="REJECT",syntax="INCOMPLETE"))
        events["stage_input"]["contract_error"]=str(error)
    else:
        if arm=="B" and len(request["text"])>384:
            result=empty(row["text"],admission("INPUT_LENGTH_BUDGET",support="UNSUPPORTED"))
        else:
            tokens,seg_trace=_annotation(request,env,arm,settings,morphology="sse02-nominal-formation" not in disabled)
            mode="trained" if settings["trained"] else "untuned"
            pos_input=env.model.analyze(tokens,mode=mode,observe=observe)
            if profile=="L5" and settings["trained"]:
                pos_input=guarded_context(pos_input)
            if arm=="C":
                # Only diagnostic C supplies actual labeled POS to the parser.
                pos_input=[t|{"pos_selected":an["pos_selected"]} for t,an in zip(pos_input,tokens,strict=True)]
            events["stage_seg"]=seg_trace
            events["stage_lexical"]={"new_rows":sum(t.get("new_evidence_hits",0) for t in tokens),
                   "new_forms":sum(t.get("new_evidence_hits",0)>0 for t in tokens),"sidecar":settings["lex"] and env.index is not None,
                   "candidate_ids":{t["id"]:[s["sense_id"] for s in t["sense_candidates"]] for t in tokens}}
            if arm=="E":
                result=_semantics(empty(row["text"],admission("E_REDUCTION_ONLY"),pos_input),
                                  core_object=row["core_object"],disabled=disabled)
            elif len(request["text"])>384:
                result=empty(row["text"],admission("INPUT_LENGTH_BUDGET",support="UNSUPPORTED"),
                             finalize(pos_input,[None]*len(pos_input),validated=False))
            else:
                arguments={"disabled":disabled,"budget":budget,"syntax_object":row.get("syntax_object"),
                           "retention":"ranked"}
                if (settings["trained"] or settings["valency"] or valency_mode is not None or review):
                    from .grammar import analyze
                    chosen=valency_mode or ("open" if settings["valency"] else "legacy")
                    provider=env.providers[chosen]
                    if review:
                        provider=provider.with_review(review)
                    arguments["provider"]=provider
                    arguments["context_strength"]=(0.18 if context_strength is None else context_strength) if settings["trained"] else 0.0
                    if not settings["trained"]:
                        pos_input=[t|{"pos_context_scores":{}} for t in pos_input]
                    syntax_result=analyze(pos_input,**arguments)
                else:
                    syntax_result=legacy_analyze(pos_input,**arguments)
                gate=syntax_result["admission"]
                picks=syntax_result.get("pos_selected") or [None]*len(pos_input)
                final=finalize(pos_input,picks,validated=gate["status"]=="ACCEPT")
                result=empty(row["text"],gate,final)
                result["syntax"]=syntax_result["syntax"]
                events["stage_chart"]=syntax_result.get("diagnostic",{})
                if gate["status"]=="ACCEPT":
                    result=_semantics(result,core_object=None,disabled=disabled)
                    validated_nodes={node["id"]:node for node in result["syntax"]["nodes"]}
                    for core in result["cores"]:
                        syntax_node=validated_nodes.get(core.get("syntax_node"),{})
                        polarity=syntax_node.get("features",{}).get("lexical_polarity")
                        if polarity:
                            core["lexical_polarity"]={**polarity,"source_span":core["predicate"]["head_span"]}
            events["stage_pos"]=_compact_pos(result["tokens"])
    result.update(id=row.get("id"),arm=arm)
    events["stage_gate"]=result["admission"]
    if result["cores"]:
        events["stage_result"]={"core_ids":[x["id"] for x in result["cores"]],
                                 "modifiers":result["modifiers"],"abstractions":result["abstractions"],
                                 "references":result["references"]}
    return finish(result,events,profile,started,env,observe,budget)


def finish(result,events,profile,started,env,observe,budget):
    result={k:v for k,v in result.items() if k not in {"observation","trace_id","latency_ms"}}
    feature_evidence={t["id"]:t["pos_trace"] for t in result["tokens"] if "pos_trace" in t}
    if feature_evidence:
        events["stage_pos_features"]=feature_evidence
        result["tokens"]=[{k:v for k,v in token.items() if k!="pos_trace"} for token in result["tokens"]]
    result["research_profile"]=profile
    result["readable_report"]=render(result)
    result["trace_id"]=digest(result)
    output=dict(result,latency_ms=(perf_counter()-started)*1000)
    if observe:
        output["observation"]={"objects":events}
        if env.meta.get("fda3_available"):
            from .trace import ledger
            output["observation"]["opportunities"]=ledger(result,events,budget)
    return output
