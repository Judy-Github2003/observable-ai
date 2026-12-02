"""Codex, 2026-12-02. Adopt the immutable SS01 paired answers without reranking."""
from argparse import ArgumentParser
from json import dumps
from pathlib import Path

from replay import digest, records


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("input","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    with args.output.open("x",encoding="utf-8",newline="\n") as file:
        for row in records(args.input):
            turns = []
            for t in row["turns"]:
                ranked = t.get("retained",t.get("candidates",()))
                turns.append({"status":t["status"],"top1":ranked[0] if ranked else None,
                              "graph":t["graph"],"accepted":t["status"]=="RESOLVED",
                              "result_score":None,"margin":None,"search_limited":t["budget_exhausted"],
                              "strict_proof":t["status"],"candidates":t.get("candidates",()),
                              "generated":t.get("generated",()),"retained":ranked,
                              "state":t["state"],"answer":t["answer"],"elapsed_ms":t["elapsed_ms"],
                              "trace":{"root_instrumented":len(row["turns"])==1}})
            file.write(dumps({"id":row["id"],"turns":turns},ensure_ascii=False,separators=(",",":"))+"\n")
    return {"original_answer_hash":digest(args.input),"comparable_shape_hash":digest(args.output)}


if __name__=="__main__":
    print(dumps(main(),indent=2))
