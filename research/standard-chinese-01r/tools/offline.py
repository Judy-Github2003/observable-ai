"""Codex, 2026-12-03. Run both student arms in the inherited kernel jail."""
from argparse import ArgumentParser
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import errno
import json
import os
import re
import runpy
import socket
import subprocess
import sys
import tarfile


MODEL_MODULES = frozenset({"openai","anthropic","deepseek","transformers","sentence_transformers",
                           "torch","tensorflow","onnxruntime","ollama","llama_cpp","paddle"})
RESULTS = {"A.prediction.jsonl.gz","B.prediction.jsonl.gz","A.prediction.jsonl.receipt.json",
           "B.prediction.jsonl.receipt.json","ISOLATION.json"}


def guest():
    if (os.getuid(),os.getgid(),os.getgroups()) != (65534,65534,[65534]):
        raise RuntimeError("unexpected execution identity")
    if (any(os.access(p,os.W_OK) for p in ("/app","/state","/state/build"))
            or any(Path(p).exists() for p in ("/mnt","/proc","/sys","/home"))
            or set(os.environ)-{"PATH","LANG"}):
        raise RuntimeError("filesystem or environment guard failed")
    interfaces=socket.if_nameindex()
    with socket.socket() as sock:
        sock.settimeout(1)
        sentinel=sock.connect_ex(("192.0.2.1",443))
    if [name for _,name in interfaces]!=["lo"] or sentinel!=errno.ENETUNREACH:
        raise RuntimeError("negative network control failed")
    effects=Counter()
    restricted=set()
    def audit(event,args):
        if event.startswith(("socket.","subprocess.")) or event in {"os.system","os.exec","os.fork","os.posix_spawn"}:
            effects[event]+=1
            raise RuntimeError(event)
        if event=="import" and args[0].partition(".")[0] in MODEL_MODULES:
            effects["model_import"]+=1
            raise RuntimeError("model import prohibited")
        if event=="open" and isinstance(args[0],(str,bytes)) and isinstance(args[2],int):
            if Path(os.fsdecode(args[0])).resolve() in restricted:
                effects["opposite_arm_prompt_access"]+=1
                raise RuntimeError("opposite arm input access")
            options=os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC
            if args[2]&options and not Path(os.fsdecode(args[0])).resolve().is_relative_to("/output"):
                effects["write_outside_output"]+=1
                raise RuntimeError("write outside output")
    sys.addaudithook(audit)
    task="/app/repo/research/standard-chinese-01r/tools/predict.py"
    for arm in ("A","B"):
        restricted.clear()
        restricted.add(Path("/state/prompt."+("B" if arm=="A" else "A")+".jsonl"))
        sys.argv=[task,"--build","/state/build","--input",f"/state/prompt.{arm}.jsonl","--arm",arm,
                  "--out",f"/output/{arm}.prediction.jsonl.gz","--observe"]
        if Path("/state/grammar_weights.json").exists():
            sys.argv.extend(("--weights","/state/grammar_weights.json"))
        if Path("/state/seg_weights.json").exists():
            sys.argv.extend(("--seg-weights","/state/seg_weights.json"))
        runpy.run_path(task,run_name="__main__")
    loaded=MODEL_MODULES & {name.partition(".")[0] for name in sys.modules}
    if effects or loaded:
        raise RuntimeError("prohibited effect detected")
    Path("/output/ISOLATION.json").write_text(json.dumps({"status":"PASS","uid":os.getuid(),
        "gid":os.getgid(),"code_assets_readonly":True,"no_host_mounts":True,"network_interfaces":interfaces,
        "sentinel":errno.errorcode[sentinel],"audit_attempts":effects,"model_modules":sorted(loaded),
        "full_frozen_source_present":True,"grade_assets_staged":False},indent=2)+"\n",encoding="utf8")


def host(args):
    task=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(task))
    from sse.assets import PARENT, local_assets, read, rows, sha, save
    loc=local_assets(args.build)
    runner=loc["app"]/"tools/offline_sl02.py"
    spec=spec_from_file_location("frozen_transport",runner)
    transport=module_from_spec(spec)
    spec.loader.exec_module(transport)
    release=read(loc["manifest"])
    args.out.mkdir(parents=True)
    packages=args.build/"semantic-learning-02/private/offline/final-E3/packages"
    package_sum=args.out/"DEBS.SHA256SUMS"
    package_sum.write_text("".join(f"{v}  {k}\n" for k,v in transport.DEBS.items()),encoding="ascii")
    bare=args.out/"B.prompt.jsonl"
    with bare.open("x",encoding="utf8") as stream:
        for row in rows(args.input):
            stream.write(json.dumps({"id":row["id"],"text":row["text"]},ensure_ascii=False)+"\n")
    staging=args.out/"input.tar"
    manifest={}
    with tarfile.open(staging,"x") as tar:
        def add(path,destination,expected=None):
            if path.is_symlink() or not path.is_file():
                raise ValueError("expected a regular pinned file")
            digest=sha(path)
            if expected and digest!=expected:
                raise ValueError("pinned source bytes mismatch: "+destination)
            manifest[destination]=digest
            tar.add(path,arcname=destination,recursive=False)

        def state(path):
            return "state/build/"+path.relative_to(args.build).as_posix()

        for name,digest in release["runtime_and_replay_tools_sha256"].items():
            path=loc["app"]/name
            add(path,state(path),digest)
        for key in ("manifest","source","overlay","context_overlay","source_overlay","weights"):
            expected=release["assets_sha256"].get(key,release.get("weights_sha256") if key=="weights" else
                                                  release.get("private_source_overlay_sha256") if key=="source_overlay" else None)
            add(loc[key],state(loc[key]),expected)
        for path in transport.verify_fda(loc["fda"]):
            add(path,state(path))
        for path in sorted((loc["fda3"]/"fda3").glob("*.py")):
            add(path,state(path))
        index=args.build/"stcn01/private/lex/ud-train.lexicon.json"
        add(index,state(index),"d3f52b62cb42d83c63edb9ab640868640f7ae3717b2f0c5f750076f0c7b215f1")
        for project, files in ((task,[*task.glob("sse/*.py"),task/"tools/predict.py"]),
                               (PARENT,[*PARENT.glob("stcn/*.py"),PARENT/"parameters/segmentation.fit1.json"])):
            for path in files:
                add(path,"app/repo/research/"+project.name+"/"+path.relative_to(project).as_posix())
        for name,digest in transport.DEBS.items():
            add(packages/name,"packages/"+name,digest)
        add(package_sum,"packages/SHA256SUMS")
        add(Path(__file__).resolve(),"app/offline_sse.py")
        add(args.input,"state/prompt.A.jsonl")
        add(bare,"state/prompt.B.jsonl")
        if args.weights:
            add(args.weights,"state/grammar_weights.json")
        if args.seg_weights:
            add(args.seg_weights,"state/seg_weights.json")
    save(args.out/"INPUT_PINS.json",manifest)
    script=transport.TRANSPORT.replace('chmod 0755 "$jail"',
        'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"').replace(
        "/app/offline_sl02.py guest","/app/offline_sse.py guest").replace(
        "/tmp/sl02-offline.","/tmp/sse-offline.").replace("75s unshare","250s unshare")
    script+='\ntar -cf - -C "$jail/output" .\n'
    result=args.out/"output.tar"
    log=args.out/"guest.stderr"
    with staging.open("rb") as src,result.open("xb") as dst,log.open("xb") as err:
        subprocess.run(["wsl.exe","-d",transport.DISTRIBUTION,"-u","root","--exec","/bin/bash","-c",script],
                       stdin=src,stdout=dst,stderr=err,check=True,timeout=420)
    ns=re.search(rb"host=(net:\[\d+\]) guest=(net:\[\d+\])",log.read_bytes())
    if not ns or ns[1]==ns[2]:
        raise RuntimeError("missing distinct kernel namespace")
    with tarfile.open(result,"r") as tar:
        members={m.name.removeprefix("./"):m for m in tar.getmembers() if not m.isdir()}
        if set(members)!=RESULTS or not all(m.isfile() for m in members.values()):
            raise ValueError("unexpected isolated outputs")
        for name,member in members.items():
            (args.out/name).write_bytes(tar.extractfile(member).read())
    evidence=read(args.out/"ISOLATION.json")
    evidence["distinct_kernel_network_namespace"]=True
    evidence["input_sha256"]=sha(args.input)
    evidence["stage_pins_sha256"]=sha(args.out/"INPUT_PINS.json")
    evidence["full_frozen_source_sha256"]=manifest[state(loc["source"])]
    evidence["prediction_sha256"]={arm:sha(args.out/f"{arm}.prediction.jsonl.gz") for arm in ("A","B")}
    expected_seg=sha(args.seg_weights) if args.seg_weights else sha(PARENT/"parameters/segmentation.fit1.json")
    evidence["segmentation_weights_sha256"]=expected_seg
    for arm in ("A","B"):
        receipt=read(args.out/f"{arm}.prediction.jsonl.receipt.json")
        if receipt["segmentation_weights_sha256"]!=expected_seg:
            raise ValueError("declared segmentation version was not consumed")
    save(args.out/"ISOLATION.json",evidence)
    staging.unlink()


if __name__=="__main__":
    if sys.argv[1:]==["guest"]:
        guest()
    else:
        cli=ArgumentParser(description=__doc__)
        for key in ("build","input","out"):
            cli.add_argument("--"+key, type=Path, required=True)
        cli.add_argument("--weights", type=Path)
        cli.add_argument("--seg-weights", type=Path)
        host(cli.parse_args())
