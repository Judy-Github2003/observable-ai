"""Codex, 2026-12-03. Reuse the frozen Linux jail with read-only links to large local files."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest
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

ROOT=Path(__file__).resolve().parents[1]
PARENT=ROOT.parent/"standard-chinese-01r"
BLOCKED_MODELS=frozenset({"openai","anthropic","deepseek","transformers","sentence_transformers",
                           "torch","tensorflow","onnxruntime","ollama","llama_cpp","paddle"})


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")


def guest():
    config=json.loads(Path("/state/jail.json").read_bytes())
    assert (os.getuid(),os.getgid(),os.getgroups())==(65534,65534,[65534])
    assert not any(Path(x).exists() for x in ("/mnt","/host-c","/home","/proc","/sys"))
    assert not any(os.access(x,os.W_OK) for x in ("/state","/app","/state/build"))
    interfaces=socket.if_nameindex()
    with socket.socket() as client:
        client.settimeout(1)
        sentinel=client.connect_ex(("192.0.2.1",443))
    if [i[1] for i in interfaces]!=["lo"] or sentinel!=errno.ENETUNREACH:
        raise RuntimeError("network isolation control failed")
    for path in config["pin_verification"]:
        if os.access(path,os.W_OK):
            raise RuntimeError("mounted material not read-only")
    failures=Counter()
    blocked=set()
    def guard(event,args):
        if (event.startswith(("socket.","subprocess.")) or
                event in {"os.system","os.exec","os.fork","os.posix_spawn"}):
            failures[event]+=1
            raise RuntimeError("execution guard: "+event)
        if event=="import" and args[0].partition(".")[0] in BLOCKED_MODELS:
            failures["model_import"]+=1
            raise RuntimeError("model import")
        if event=="open" and isinstance(args[0],(str,bytes)) and isinstance(args[2],int):
            file=Path(os.fsdecode(args[0])).resolve()
            if file in blocked:
                failures["opposite_input"]+=1
                raise RuntimeError("opposite input read")
            if args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC) and not file.is_relative_to("/output"):
                failures["external_write"]+=1
                raise RuntimeError("write outside output")
    sys.addaudithook(guard)
    projects="/app/repo/research/"
    if all(code.startswith("L0") for code in config["arms"]):
        for code in config["arms"]:
            arm=code[-1]
            blocked.clear()
            blocked.add(Path("/state/"+("A" if arm=="B" else "B")+".jsonl"))
            tool=projects+"standard-chinese-01r/tools/predict.py"
            sys.argv=[tool,"--build","/state/build","--input",f"/state/{arm}.jsonl",
                      "--out",f"/output/{code}.jsonl.gz","--arm",arm,"--observe",
                      "--seg-weights","/state/segmentation.json"]
            runpy.run_path(tool,run_name="__main__")
        native=json.loads(Path("/output/"+config["arms"][0]+".jsonl.receipt.json").read_bytes())
        verified={"source":native["source_hashes"]["source"]}
    else:
        tool=Path(projects+"sse-02-lexical/tools/predict.py")
        spec=spec_from_file_location("_isolated_sse02_entry",tool)
        runner=module_from_spec(spec); spec.loader.exec_module(runner)
        from sse02.runtime import open_environment
        with open_environment(Path("/state/build"),lex_index=Path("/state/lexical.sqlite"),
                pos_model=Path("/state/pos.json"),valency=Path("/state/valency.json"),
                seg_weights=Path("/state/segmentation.json")) as env:
            verified={"source":env.meta["source_hashes"]["source"],"lexical":env.meta["lexical_index_sha256"]}
            for code in config["arms"]:
                arm,profile=code[-1],code[:-1]
                blocked.clear()
                blocked.add(Path("/state/"+("A" if arm=="B" else "B")+".jsonl"))
                runner.run(env,Path(f"/state/{arm}.jsonl"),Path(f"/output/{code}.jsonl.gz"),
                           arm=arm,profile=profile,observe=True)
    for path,checksum in config["pin_verification"].items():
        material="lexical" if path.endswith("lexical.sqlite") else "source"
        if verified.get(material)!=checksum:
            raise RuntimeError("mounted source hash was not confirmed by running student")
    loaded=BLOCKED_MODELS & {name.partition(".")[0] for name in sys.modules}
    if failures or loaded:
        raise RuntimeError("prohibited runtime effect")
    write_json("/output/ISOLATION.json",{"status":"PASS","uid":os.getuid(),"gid":os.getgid(),
        "interfaces":interfaces,"sentinel":errno.errorcode[sentinel],"code_assets_readonly":True,
        "full_frozen_parent_present":True,"host_drive_visible_in_jail":False,
        "answers_staged":False,"audit_no_effects":not failures,
        "loaded_model_modules":sorted(loaded),"arms":config["arms"],"mounted_verified":config["pin_verification"]})


def host(args):
    sys.path.insert(0,str(PARENT))
    from sse.assets import local_assets
    locations=local_assets(args.build)
    transport_file=locations["app"]/"tools/offline_sl02.py"
    spec=spec_from_file_location("_actual_parent_jail",transport_file)
    inherited=module_from_spec(spec); spec.loader.exec_module(inherited)
    expected=json.loads(locations["manifest"].read_bytes())
    args.out.mkdir(parents=True)
    index=args.build/"stcn01/private/lex/ud-train.lexicon.json"
    packages=args.build/"semantic-learning-02/private/offline/final-E3/packages"
    payload=args.out/"input.tar"
    marks={}
    read_mounts=[]
    def guest_path(src):
        return "state/build/"+src.relative_to(args.build).as_posix()
    def link(source,destination,checksum=None):
        source=source.resolve(strict=True)
        if source.drive.upper()!="C:" or not source.is_file():
            raise ValueError("read-only link must be an existing C-drive file")
        if any(c in str(source) for c in "\r\n\t"):
            raise ValueError("invalid asset path")
        actual=sha(source)
        if checksum and checksum!=actual:
            raise RuntimeError("source bytes changed")
        marks[destination]=actual
        read_mounts.append((source.relative_to(source.anchor).as_posix(),destination))
    link(locations["source"],guest_path(locations["source"]),expected["assets_sha256"]["source"])
    if any(not x.startswith("L0") for x in args.arms):
        link(args.lex_index,"state/lexical.sqlite")
    with tarfile.open(payload,"x") as pack:
        def add(path,destination,digest=None):
            path=Path(path)
            if not path.is_file() or path.is_symlink():
                raise ValueError("stage requires regular files")
            actual=sha(path)
            if digest and digest!=actual:
                raise RuntimeError(f"staged file {destination} has changed")
            marks[destination]=actual
            pack.add(path,arcname=destination,recursive=False)
        bare=args.out/"B.inputs.jsonl"
        with args.input.open(encoding="utf-8-sig") as stream,bare.open("x",encoding="utf8",newline="\n") as b:
            for line in stream:
                if not line.strip():continue
                row=json.loads(line)
                if set(row)!={"id","text","tokens"}:
                    raise ValueError("A input includes extra fields")
                b.write(json.dumps({"id":row["id"],"text":row["text"]},ensure_ascii=False,separators=(",",":"))+"\n")
        add(args.input,"state/A.jsonl");add(bare,"state/B.jsonl")
        for name,digest in expected["runtime_and_replay_tools_sha256"].items():
            p=locations["app"]/name
            add(p,guest_path(p),digest)
        for key in ("manifest","overlay","context_overlay","source_overlay","weights"):
            pin=expected["assets_sha256"].get(key)
            if key in {"weights","source_overlay"}:
                pin=expected["weights_sha256" if key=="weights" else "private_source_overlay_sha256"]
            add(locations[key],guest_path(locations[key]),pin)
        for p in inherited.verify_fda(locations["fda"]):
            add(p,guest_path(p))
        for p in sorted((locations["fda3"]/"fda3").glob("*.py")):
            add(p,guest_path(p))
        add(index,guest_path(index),"d3f52b62cb42d83c63edb9ab640868640f7ae3717b2f0c5f750076f0c7b215f1")
        old_weights=ROOT.parent/"standard-chinese-01r/evidence/SEGMENTATION_WEIGHTS.json"
        add(old_weights,"state/segmentation.json","5c723d330cb2d8b7e83966630625dec6fe342ba1017a2c36bef13c5cb579d5bd")
        for directory,files in ((PARENT,[*PARENT.glob("sse/*.py"),PARENT/"tools/predict.py"]),
                                (ROOT,[*ROOT.glob("sse02/*.py"),ROOT/"tools/predict.py"])):
            if directory==ROOT and all(x.startswith("L0") for x in args.arms):
                continue
            for p in files:
                add(p,"app/repo/research/"+directory.name+"/"+p.relative_to(directory).as_posix())
        parent_of_parent=ROOT.parent/"standard-chinese-01"
        for p in [*parent_of_parent.glob("stcn/*.py"),parent_of_parent/"parameters/segmentation.fit1.json"]:
            add(p,"app/repo/research/"+parent_of_parent.name+"/"+p.relative_to(parent_of_parent).as_posix())
        for key,target in ((args.pos_model,"pos.json"),(args.valency,"valency.json")):
            if key is not None:
                add(key,"state/"+target)
        for name,digest in inherited.DEBS.items():
            add(packages/name,"packages/"+name,digest)
        sums=args.out/"DEBS.SHA256SUMS"
        sums.write_text("".join(f"{v}  {k}\n" for k,v in inherited.DEBS.items()),encoding="ascii",newline="\n")
        add(sums,"packages/SHA256SUMS")
        config=args.out/"jail.json"
        write_json(config,{"arms":args.arms,"pin_verification":{
            "/"+dst:marks[dst] for _,dst in read_mounts}})
        add(config,"state/jail.json")
        mounts=args.out/"mounted_paths.tsv"
        mounts.write_text("".join(f"{src}\t{target}\n" for src,target in read_mounts),encoding="utf8",newline="\n")
        add(mounts,"state/mounted_paths.tsv")
        add(Path(__file__).resolve(),"app/offline_sse02.py")
    write_json(args.out/"INPUT_PINS.json",marks)
    script=inherited.TRANSPORT.replace('chmod 0755 "$jail"',
        'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"').replace(
        '75s unshare','500s unshare').replace('/tmp/sl02-offline.','/tmp/sse02-offline.')
    script=script.replace('exec env -i',"""          host_drive=$(mktemp -d /tmp/sse02-drive.XXXXXXXX)
          trap "umount -- \"$host_drive\"; rmdir -- \"$host_drive\"" EXIT
          mount -t drvfs C: "$host_drive" -o ro
          while IFS="$(printf "\t")" read -r src dest; do
              case "$dest" in state/*) ;; *) exit 4;; esac
              mkdir -p "$(dirname "$1/$dest")"
              touch "$1/$dest"
              mount --bind "$host_drive/$src" "$1/$dest"
              mount -o remount,bind,ro "$1/$dest"
          done < "$1/state/mounted_paths.tsv"
          rm -f "$1/state/mounted_paths.tsv"
          env -i""").replace("/app/offline_sl02.py guest","/app/offline_sse02.py guest")
    if "mount --bind" not in script:
        raise RuntimeError("expected mounting block not installed")
    script+='\ntar -cf - -C "$jail/output" .\n'
    result=args.out/"output.tar"
    with payload.open("rb") as src,result.open("xb") as dst,(args.out/"guest.stderr").open("xb") as err:
        subprocess.run(["wsl.exe","-d",inherited.DISTRIBUTION,"-u","root","--exec","/bin/bash","-c",script],
            stdin=src,stdout=dst,stderr=err,check=True,timeout=550)
    ns=re.search(rb"host=(net:\[\d+\]) guest=(net:\[\d+\])",(args.out/"guest.stderr").read_bytes())
    if not ns or ns[1]==ns[2]:
        raise RuntimeError("isolation proof missing")
    allow={"ISOLATION.json"} | {code+suffix for code in args.arms for suffix in (".jsonl.gz",".jsonl.receipt.json")}
    with tarfile.open(result) as pack:
        members={m.name.removeprefix("./"):m for m in pack.getmembers() if not m.isdir()}
        if set(members)!=allow or not all(m.isfile() for m in members.values()):
            raise RuntimeError("unexpected payload output")
        for name,m in members.items():
            (args.out/name).write_bytes(pack.extractfile(m).read())
    receipt=json.loads((args.out/"ISOLATION.json").read_bytes())
    receipt.update({"distinct_network_namespace":True,"tar_bytes":payload.stat().st_size,
             "without_copying_mounted_files":True,"input_pins_sha256":sha(args.out/"INPUT_PINS.json"),
             "prediction_sha256":{code:sha(args.out/(code+".jsonl.gz")) for code in args.arms}})
    write_json(args.out/"ISOLATION.json",receipt)
    payload.unlink()


if __name__=="__main__":
    if sys.argv[1:]==["guest"]:
        guest()
    else:
        p=ArgumentParser(description=__doc__)
        for name in ("build","input","out"):
            p.add_argument("--"+name,type=Path,required=True)
        for name in ("lex-index","pos-model","valency"):
            p.add_argument("--"+name,type=Path)
        p.add_argument("--arms",nargs="+",choices=("L0A","L0B","L5A","L5B"),default=["L0A","L5A","L5B"])
        a=p.parse_args()
        if any(x.startswith("L5") for x in a.arms) and not all((a.lex_index,a.pos_model,a.valency)):
            p.error("L5 requires frozen lexical index, statistical POS and valency assets")
        host(a)
