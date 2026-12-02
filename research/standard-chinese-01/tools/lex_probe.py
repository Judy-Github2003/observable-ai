"""Codex, 2026-12-03. Matched public source and boundary observations."""
from argparse import ArgumentParser
from pathlib import Path
import json

from lex_assets import Lexicon, filehash, live_base, save
from stcn.segment import segment


def tokens(words):
    offset = 0
    for i,word in enumerate(words):
        yield {"id":f"t{i}","text":word,"start":offset,"end":offset+len(word)}
        offset += len(word)


def view(words,lex):
    rows = lex.annotate(list(tokens(words)))
    return [{"surface":t["text"],"span":[t["start"],t["end"]],"categories":sorted({s["pos"] for s in t["senses"]}),
             "sources":sorted({s["source"] for s in t["senses"]}),"source_candidate":any(
                 s["source"] in {"COW-1.1","HOWNET-OPEN"} and s["confidence"]=="source" for s in t["senses"])}
            for t in rows]


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args = p.parse_args()
    engine = live_base(args.build)
    fixed = ("温度计","在","桌子","上","。")
    split = ("温","度","计","在","桌子","上","。")
    wrong = ("温度计","在","桌","子","上","。")
    assert "".join(fixed)=="".join(split)=="".join(wrong)
    try:
        with Lexicon(engine=engine) as lex:
            yes = view(fixed,lex)
            no = view(split,lex)
            control = view(wrong,lex)
            restored = view(fixed,lex)
            source_lookups = lex.statistics
        with Lexicon(engine=engine,disable=("COW-1.1","HOWNET-OPEN")) as lex:
            masked = view(fixed,lex)
        with Lexicon(engine=engine) as lex:
            restored_origins = view(fixed,lex)
        with Lexicon() as lex:
            before = segment("正在阅读",lex, k=4)
            intervention = segment("正在阅读",lex,weights={"pair:ADV>ADP":3.},k=4)
            recovery = segment("正在阅读",lex,k=4)
            counter = segment("正在阅读",lex,weights={"pair:ADV>ADV":3.},k=4)
    finally:
        engine.sources.close()
    display = lambda paths:[x["text"] for x in paths[0]["tokens"]]
    report = {
        "scope":"authored public controls, no supplied POS or solution",
        "identical_raw_text":True,
        "boundary":{"specified":yes,"wrong_head":no,"unrelated_split":control,
                    "restored_equals_initial":yes==restored,"lexical_state_changed":yes!=no},
        "sources":{"enabled":yes,"masked":masked,"restored_equals_initial":yes==restored_origins,
                   "lexical_state_changed":yes!=masked,"sql_adapter_statistics":source_lookups},
        "weight_intervention":{"before":display(before),"changed":display(intervention),
                               "recovered":display(recovery),"inactive_feature_control":display(counter),
                               "restored_equals_initial":before==recovery,"gold_or_neural_call":False},
        "source_sha256":{"lexical_api":filehash(Path(__file__).parent.parent/"stcn/lexical.py"),
                         "segment":filehash(Path(__file__).parent.parent/"stcn/segment.py")},
    }
    save(args.out,report)
    print(json.dumps({"source_edge_changed":yes!=masked,"boundary_effect":yes!=no,
                      "weights_changed":display(before)!=display(intervention)},ensure_ascii=False))


if __name__=="__main__":
    main()
