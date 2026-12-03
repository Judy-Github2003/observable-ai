"""Codex, 2026-12-03. Predict accepted input profiles without reading references."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import perf_counter
import gzip
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.runtime import open_environment,predict
from sse.assets import sha


def run(env,input_path,out, *, profile,arm,observe):
    counts=Counter()
    started=perf_counter()
    out.parent.mkdir(parents=True,exist_ok=True)
    with input_path.open(encoding="utf-8-sig") as source,gzip.open(out,"xt",encoding="utf8",compresslevel=3) as target:
        for line in source:
            if not line.strip():continue
            row=json.loads(line)
            if set(row)!={"id","text","tokens"} and not (arm=="B" and set(row)=={"id","text"}):
                raise ValueError("prediction payload is not the separated input schema")
            if arm=="B":
                row={"id":row["id"],"text":row["text"]}
            result=predict(row,env,arm=arm,profile=profile,observe=observe)
            counts[result["admission"]["status"]]+=1
            target.write(json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n")
    if env.meta["network_attempts"]:
        raise RuntimeError("a student made a network call")
    root=Path(__file__).resolve().parents[1]
    output={**env.meta,"profile":profile,"arm":arm,"decisions":counts,"cases":sum(counts.values()),
            "source_sha256":{p.name:sha(p) for p in (root/"sse02").glob("*.py")} if profile!="L0" else None,
            "elapsed_seconds":perf_counter()-started,"input_sha256":sha(input_path),"prediction_sha256":sha(out),
            "teacher_answers_staged":False,"observed":observe,
            "lex_index_access":dict(env.index.counters) if env.index is not None else {}}
    if sys.platform.startswith("linux"):
        import resource
        output["process_resources"]={"max_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                     "scope":"Process lifetime including shared verified dependencies"}
    out.with_suffix(".receipt.json").write_text(json.dumps(output,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def main():
    cli=ArgumentParser(description=__doc__)
    for k in ("input","out"):
        cli.add_argument("--"+k,type=Path,required=True)
    for k in ("build","lex-index","pos-model","valency","seg-weights"):
        cli.add_argument("--"+k,type=Path)
    cli.add_argument("--profile",choices=["L0","L1","L2","L3","L4","L5"],default="L5")
    cli.add_argument("--arm",choices=["A","B"],required=True)
    cli.add_argument("--observe",action="store_true")
    cli.add_argument("--portable",action="store_true")
    args=cli.parse_args()
    with open_environment(args.build,portable=args.portable,lex_index=args.lex_index,
          pos_model=args.pos_model,valency=args.valency,seg_weights=args.seg_weights) as env:
        run(env,args.input,args.out,profile=args.profile,arm=args.arm,observe=args.observe)
if __name__=="__main__":
    main()
