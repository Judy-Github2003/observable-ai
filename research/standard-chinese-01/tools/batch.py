"""Codex, 2026-12-03. Bounded parallel STCN runs over versioned code snapshots."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copytree, which
from time import perf_counter
import os
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stcn.io import TASK, read, save, sha


def run(args):
    args.out = args.out.absolute()
    args.out.mkdir(parents=True,exist_ok=False)
    staged = args.out/"code"
    staged.mkdir()
    for sub in ("stcn","tools"):
        copytree(TASK/sub,staged/sub,ignore=lambda _,names:[n for n in names if n in {"__pycache__"}])
    pins = {p.relative_to(staged).as_posix():sha(p) for p in sorted(staged.rglob("*.py"))}
    launch = sys.executable if Path(sys.executable).is_file() else which("python")
    if not launch:
        raise RuntimeError("No Python launcher")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE":"1", "PYTHONUTF8":"1"}
    env.pop("PYTHONPATH",None)
    command = [launch,"-B","-X","utf8","tools/run.py","--build",str(args.build.resolve(strict=True)),
               "--inputs",str(args.inputs.resolve(strict=True)),"--mode",args.mode,
               "--shards",str(args.shards),"--budget",str(args.budget)]
    for k in ("ud_index","seg_weights"):
        value = getattr(args,k)
        if value:
            command.extend(("--"+k.replace("_","-"),str(value.resolve(strict=True))))
    for k in ("paired","rollback","only_grammar","disable_seg_feedback"):
        if getattr(args,k):
            command.append("--"+k.replace("_","-"))
    start = perf_counter()
    def worker(i):
        target = args.out/f"part-{i}.jsonl.gz"
        with (args.out/f"part-{i}.log").open("xb") as f:
            child = subprocess.run([*command,"--shard",str(i),"--out",str(target)],
                                   cwd=staged,env=env,stdout=f,stderr=subprocess.STDOUT,
                                   timeout=args.timeout,check=False)
        if child.returncode:
            raise RuntimeError(f"Runner shard {i} exited {child.returncode}; private log retained")
        receipt = read(target.with_name(target.name+".receipt.json"))
        if sha(target) != receipt["prediction_sha256"] or receipt["socket_attempts"]:
            raise ValueError("Prediction custody mismatch")
        return receipt
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        shards = list(pool.map(worker,range(args.shards)))
    receipt={"n":sum(r["cases"] for r in shards),"code":pins,"shards":shards,
             "seconds":perf_counter()-start,"prompt_only":True,"prediction_process_os_reference_isolation":False}
    save(args.out/"RECEIPT.json",receipt)
    print(receipt["n"],round(receipt["seconds"],2))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("build","inputs","out"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("ud-index","seg-weights"):
        p.add_argument("--"+name,type=Path)
    for name,default in (("shards",4),("workers",4),("budget",2048),("timeout",720)):
        p.add_argument("--"+name,type=int,default=default)
    p.add_argument("--mode",choices=("off","counters","targeted","full"),default="counters")
    for name in ("paired","rollback","only-grammar","disable-seg-feedback"):
        p.add_argument("--"+name,action="store_true")
    run(p.parse_args())
