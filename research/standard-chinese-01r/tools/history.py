"""Codex, 2026-12-03. Compare fresh untouched native replay to frozen per-case outputs."""
from argparse import ArgumentParser
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
from shutil import which
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse.assets import digest, read, rows, save, sha


def materialize(directory):
    result = {}
    for path in directory.glob("pred-*.jsonl.gz"):
        for row in rows(path):
            if row["id"] in result:
                raise ValueError("repeated prediction case ID")
            result[row["id"]]=row["turns"]
    return result


def compare(base,replay,expected):
    left,right=materialize(base),materialize(replay)
    if left.keys()!=right.keys() or len(left)!=expected:
        raise ValueError("historical replay membership differs")
    lr,rr=(read(d/"REPLAY_RECEIPT.json") for d in (base,replay))
    for k in ("input_sha256","weights_sha256"):
        if lr[k]!=rr[k]:
            raise ValueError("historical input or weight identity differs")
    differences=[]
    for ident,turns in left.items():
        if turns!=right[ident]:
            differences.append(digest([ident,turns,right[ident]]))
    return {"cases":len(left),"exactly_equal":len(left)-len(differences),
            "diff_commitments":differences,"input_sha256":lr["input_sha256"],
            "weights_sha256":lr["weights_sha256"],
            "predictions_sha256":[sha(f) for f in sorted(replay.glob("pred-*.jsonl.gz"))],
            "turns":sum(map(len,left.values()))},left,right


def main():
    cli=ArgumentParser(description=__doc__)
    for arg in ("build","operations","out"):
        cli.add_argument("--"+arg,type=Path,required=True)
    a=cli.parse_args()
    prior=a.build/"fda-repair-01/private"
    tools=a.build/"fda-repair-01/worktree/research/fda-repair-01/tools"
    out=a.operations
    older770,new770=prior/"legacy770-e3",out/"legacy770-replay"
    older39,new39=prior/"legacy39/E3",out/"legacy39-replay"
    h770,*_=compare(older770,new770,770)
    h39,left,right=compare(older39,new39,39)
    score=out/"legacy770-grade.json"
    if not score.exists():
        subprocess.run([which("python") or sys.executable,"-B","-X","utf8",str(tools/"grade_history.py"),"--build",str(a.build),
                        "--profile","history770","--labels",str(prior/"extra-panels/history770.references.jsonl"),
                        "--out",str(score),"--arm","E3_FROZEN",str(older770),"--arm","E3_REPLAY",str(new770)],
                       check=True,timeout=180)
    g=read(score)
    h770["original_grader"]={key:g[key] for key in ("mode","reference_sha256","score_frozen_sha256","pairs_against_first")}
    h770["original_grader"]["arms"]={key: val["totals"] for key,val in g["arms"].items()}
    sys.path.insert(0,str(tools))
    spec=spec_from_file_location("native_history39",tools/"history39.py")
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    path=module.verified_original(a.build)/"judge.jsonl"
    ref={r["id"]:r["answer"] for r in module.records(path) if r["cohort"]=="historical_39"}
    if ref.keys()!=right.keys():
        raise ValueError("dialogue reference identity differs")
    h39["original_grader"]={name:Counter(module.exact(turns[-1]["answer"],ref[ident])
                           for ident,turns in panel.items()) for name,panel in (("frozen",left),("replay",right))}
    save(a.out,{"status":"PASS" if h770["exactly_equal"]==770 and h39["exactly_equal"]==39 else "DIFF",
                "history770":h770,"history39":h39,
                "route":"E3 native natural; SSE and STCN nominal proposals not attached"})
if __name__=="__main__":
    main()
