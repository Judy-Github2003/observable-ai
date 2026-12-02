"""Codex, 2026-12-02. Report normalized overlap with SL01's actual development inputs."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from replay_sl01 import digest,json_lines


def main():
    p=ArgumentParser(description=__doc__)
    for key in ("frozen","native-tools","development","output"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--probes",type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.native_tools))
    from seal_native import simplified_converter,build_near_index,near_match

    normalize, profile=simplified_converter()
    cases=[tuple(map(normalize,row["turns"])) for row in json_lines(args.frozen/"inputs.jsonl")]
    results={}
    for label,path in (("actual_training_prompt_union",args.development),("contract_development",args.probes)):
        data=[tuple(map(normalize,r.get("turns") or [r["text"]])) for r in json_lines(path)]
        train=set(data)
        vocabulary={turn for row in data for turn in row}
        near=build_near_index(vocabulary)
        counts=Counter()
        for case in cases:
            for turn in case:
                counts["exact_turn"]+=turn in vocabulary
                counts["near_turn_excluding_exact"]+=turn not in vocabulary and bool(near_match(turn,near))
            counts["exact_sequence"]+=case in train
        results[label]={"sha256":digest(path),"items":len(data),"turns":sum(map(len,data)),**counts}
    with args.output.open("x",encoding="utf-8") as f:
        json.dump({"frozen_input_sha256":digest(args.frozen/"inputs.jsonl"),"normalized":profile,
                   "retrospective_check":results,
                   "purpose":"Confirm no candidate-side addition of training or public development items after the seal."},
                  f,indent=2,ensure_ascii=False)
        f.write("\n")
    print(json.dumps(results,ensure_ascii=False))


if __name__=="__main__":
    main()
