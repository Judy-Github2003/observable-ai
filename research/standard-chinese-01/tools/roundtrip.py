"""Codex, 2026-12-03. Reparse only actually realized public content with the frozen candidate."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import digest, local_assets, rows, save, sha
from stcn.runtime import open_runtime, predict
from stcn.lexical import Lexicon


def core(node):
    if isinstance(node,list):
        return [core(item) for item in node]
    if isinstance(node,dict):
        allowed={"kind","name","type","quantity","modifiers","owner","predicate","roles","operator","args","polarity","value","aspect"}
        if node.get("kind"):
            return {k:core(v) for k,v in node.items() if k in allowed and v not in (None,[],{})}
        return {k:core(v) for k,v in node.items()}
    return node


def run(args):
    counts=Counter()
    public=[]
    data=list(rows(args.predictions))
    with open_runtime(local_assets(args.build)) as (engine,assets,version,network):
        lex=Lexicon(engine=engine,ud_index=args.ud_index)
        for predicted in data:
            counts["inputs"]+=1
            actual=predicted.get("prediction",{})
            rendered=predicted.get("realization",{})
            graph=actual.get("graph") or predicted.get("phrase")
            if not graph or rendered.get("status")!="REALIZED":
                continue
            counts["rendered_with_graph"]+=1
            value=rendered["text"]
            result=predict({"id":"PUBLIC-ROUNDTRIP","text":value,"arm":"B"},engine,lex,assets=assets,upstream=version)
            new=result.get("prediction",{}).get("graph") or result.get("phrase")
            agrees=bool(new and core(graph)==core(new))
            counts["core_graph_preserved"]+=agrees
            counts["preserved_original_classifier"]+=bool(rendered.get("licensed_wording_choices"))
            public.append({"case":predicted["id"],"normalized_wording":value,"core_equal":agrees,
                           "before":digest(graph),"after":digest(new) if new else None})
        if network:
            raise RuntimeError("Unexpected socket in realization study")
    save(args.out,{"counts":counts,"evidence":public,"prediction_sha256":sha(args.predictions),
         "scope":"public development round-trip; only conserved projected graph features are compared; no independent wording certificate"})
    print(dict(counts))


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    for key in ("build","predictions","out","ud-index"):
        p.add_argument("--"+key,type=Path,required=True)
    run(p.parse_args())
