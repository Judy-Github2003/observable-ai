"""Codex, 2026-12-02. Replay a sealed cohort from exact Git objects."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
import json
import os
import shutil
import subprocess
import sys

SCVC02 = "0dd06b1bce68ab4f7430154018fb59034387aea4"
SS01 = "1a855047e7f4d06665fb0da03facd849741555e1"
SS02 = "0d9d49a5ccd496ed7506dea767534c54096de4ae"
SS02_PARENT = "cdfe43a2c043197383927130290f757560634817"
RUNTIME_SOURCES = {
    SCVC02:"research/semantic-conversion-02/scvc02",
    SS01:"research/semantic-solver-01/solver01",
    SS02:"research/semantic-solver-02/solver02",
}
CANDIDATE = "research/semantic-learning-01/sl01"
SOURCE_HASHES = {
    "source":"42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991",
    "overlay":"716e2b4acacf06ca7a769b2b2bc3f5690c04dbdd6956149c034258926540f69f",
    "context_overlay":"b5468b77c991b138a8654ed170713ae8109df8380577a406aa9456ccb684d675",
}


def digest(path):
    with path.open("rb") as fd:
        return file_digest(fd, "sha256").hexdigest()


def git(repo, *values):
    return subprocess.check_output(["git","-C",str(repo),*values],timeout=45)


def verify_commit(repo, commit):
    if git(repo,"rev-parse",commit+"^{commit}").decode().strip()!=commit:
        raise ValueError("use the full immutable commit id")
    git(repo,"merge-base","--is-ancestor",SS02_PARENT,commit)


def export(repo, commit, root, candidate):
    manifest = {}
    locked = dict(RUNTIME_SOURCES)
    if candidate:
        locked[commit]=CANDIDATE
    for pin, path in locked.items():
        names=git(repo,"ls-tree","-r","--name-only",pin,"--",path).decode().splitlines()
        if not names:
            raise ValueError(f"unknown runtime scope: {path}")
        for name in names:
            key=PurePosixPath(name)
            if key.is_absolute() or ".." in key.parts or not name.startswith(path+"/"):
                raise ValueError("unsafe Git path")
            if key.suffix!=".py" and name!="research/semantic-solver-02/solver02/weights.json":
                continue
            blob=git(repo,"show",f"{pin}:{name}")
            manifest[name]=sha256(blob).hexdigest()
            target=root/name
            target.parent.mkdir(exist_ok=True,parents=True)
            with target.open("xb") as file:
                file.write(blob)
    return manifest


def replay(args):
    root = args.run.resolve()
    root.mkdir(parents=True,exist_ok=False)
    stage = root/"stage"; stage.mkdir(exist_ok=False)
    snapshot = root/"snapshot"
    custody=args.custody.resolve(strict=True)
    meta=json.loads((custody/"PUBLIC_CUSTODY.json").read_bytes())
    expected=meta["hashes"]["inputs.jsonl"]
    source=custody/"inputs.jsonl"
    if digest(source)!=expected:
        raise ValueError("input SHA changed")
    input_file=stage/"inputs.jsonl"; shutil.copyfile(source,input_file)
    is_candidate = args.arm!="baseline"
    if is_candidate:
        verify_commit(args.repo,args.commit)
    files=export(args.repo,args.commit,snapshot,is_candidate)
    if files["research/semantic-solver-02/solver02/weights.json"]!="464db5dd32966f94e021def31c14880894e73d1571c9267804b9bfa60c83b78e":
        raise ValueError("SS02 frozen endpoint does not match its published weights receipt")
    if args.release_manifest:
        declared=json.loads(args.release_manifest.read_bytes())
        expected_commit=declared.get("runtime_commit", declared.get("candidate_git_sha"))
        if expected_commit!=args.commit:
            raise ValueError("runtime commit changed after independent registration")
        declared_exam=declared.get("sealed",{})
        if (declared_exam.get("inputs_sha256")!=expected
                or declared_exam.get("references_sha256")!=meta["hashes"]["references.jsonl"]
                or declared.get("frozen_at_utc","")<=meta["frozen_at_utc"]):
            raise ValueError("runtime freeze must reference the earlier exact independent custody")
        if args.arm!="contracts-only" and declared.get("weights_sha256")!=args.checkpoint_sha256:
            raise ValueError("checkpoint differs from release manifest")
        allowed=declared.get("runtime_blob_sha256") or declared.get("files")
        if not allowed:
            raise ValueError("frozen manifest lacks runtime hashes")
        expected_files={name for name in files if name.startswith(CANDIDATE+"/")}
        found_names=set()
        for name, expected_hash in allowed.items():
            if name.startswith("sl01/"):
                name="research/semantic-learning-01/"+name
            if name.startswith(CANDIDATE+"/") and name.endswith(".py"):
                if files.get(name)!=expected_hash:
                    raise ValueError("runtime blob integrity mismatch: "+name)
                found_names.add(name)
        if is_candidate and expected_files!=found_names:
            raise ValueError("runtime hashes incomplete")
    ckpt=None
    if is_candidate and args.arm!="contracts-only":
        prefix = "research/semantic-learning-01/"
        checkpoint=args.checkpoint_repo_path
        if not checkpoint or not checkpoint.startswith(prefix) or ".." in PurePosixPath(checkpoint).parts:
            raise ValueError("checkpoint must be a pinned research file")
        raw = git(args.repo,"show",f"{args.commit}:{checkpoint}")
        if sha256(raw).hexdigest()!=args.checkpoint_sha256:
            raise ValueError("checkpoint SHA changed")
        ckpt=stage/"checkpoint.json"
        with ckpt.open("xb") as file:
            file.write(raw)
    args_list=["--research",str(snapshot/"research"),"--input",str(input_file),"--output",str(root/"answers.jsonl"),
               "--arm",args.arm,"--route",args.route,"--budget",str(args.budget)]
    if args.trace:
        args_list.append("--trace")
    if ckpt:
        args_list.extend(("--checkpoint",str(ckpt)))
    assets={}
    for name, expected_sha in SOURCE_HASHES.items():
        path=getattr(args,name)
        if path:
            actual=digest(path)
            if actual!=expected_sha:
                raise ValueError("source blob changed: "+name)
            args_list.extend(("--"+name.replace("_","-"),str(path.resolve(strict=True))))
            assets[name]=actual
    env=os.environ.copy()
    env.update(PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH",None)
    python = shutil.which("python") or sys.executable
    script=Path(__file__).with_name("replay_sl01.py")
    with (root/"stdout.log").open("xb") as out, (root/"stderr.log").open("xb") as errors:
        subprocess.run([python,"-B","-X","utf8",str(script),*args_list],cwd=stage,env=env,
                       stdin=subprocess.DEVNULL,stdout=out,stderr=errors,timeout=args.timeout,check=True)
    answer=root/"answers.jsonl"
    receipt=json.loads(answer.with_suffix(".run.json").read_bytes())
    if receipt["input_sha256"]!=expected or receipt["answer_sha256"]!=digest(answer):
        raise ValueError("replay receipt points to different bytes")
    proof={"runtime_commit":args.commit if is_candidate else SS02,"runtime_blob_sha256":files,
        "input_sha256":expected,"checkpoint_sha256":digest(ckpt) if ckpt else None,"assets":assets,
        "release_manifest_sha256":digest(args.release_manifest) if args.release_manifest else None,
        "run":receipt,"execution_scope":"Prediction receives inputs only and no reference file. Host Python audit, not kernel isolation."}
    (root/"FROZEN_REPLAY.json").write_text(json.dumps(proof,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({"runtime_commit":proof["runtime_commit"],"arm":args.arm,"input_sha256":expected,
                      "answer_sha256":receipt["answer_sha256"],"cases":receipt["cases"]},ensure_ascii=False))


def main():
    p=ArgumentParser(description=__doc__)
    for item in ("repo","run","custody","source","overlay","context-overlay","release-manifest"):
        p.add_argument("--"+item,type=Path,required=item in {"repo","run","custody"})
    for item in ("commit","checkpoint-repo-path","checkpoint-sha256"):
        p.add_argument("--"+item)
    p.add_argument("--arm",choices=("baseline","candidate","training-only","contracts-only"),required=True)
    p.add_argument("--budget",type=int,default=2048)
    p.add_argument("--route",choices=("a","b","joint"),default="b")
    p.add_argument("--trace",action="store_true")
    p.add_argument("--timeout",type=int,default=1200)
    args=p.parse_args()
    if args.arm!="baseline" and not args.commit:
        p.error("nonbaseline requires --commit")
    replay(args)


if __name__=="__main__":
    main()
