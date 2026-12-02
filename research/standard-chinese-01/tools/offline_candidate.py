"""Codex, 2026-12-03. Replay the actual STCN runtime in the inherited SL02 kernel jail."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
from gzip import open as compressed
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from shutil import copyfile
import errno
import json
import os
import re
import runpy
import socket
import subprocess
import sys
import tarfile


MODEL_MODULES = frozenset({"openai","anthropic","deepseek","transformers","sentence_transformers","torch",
                           "tensorflow","onnxruntime","ollama","llama_cpp","paddle","mindspore","huggingface_hub"})
SCENARIOS = (
    ("grammar-location", ("老师","在","教室","。")),
    ("grammar-transitive", ("学生","购买","了","苹果","。")),
    ("grammar-disposal", ("小李","把","书","放","在","桌子","上","。")),
    ("autonomous-phrase", "两本新的书"),
    ("autonomous-negative", "盒子可能在办公室。"),
    ("grammar-type-control", ("石头","购买","了","苹果","。")),
    ("number-def", ("二","加","三","乘以","四","等于","多少","？")),
    ("unit-def", ("2","分钟","换算","成","多少","秒","？")),
    ("dimension-control", ("三米","换算成","千克","是","多少","？")),
    ("division-control", ("4","除以","零","等于","多少","？")),
)


def sha(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, data):
    Path(path).write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode("utf8"))


def prompt(ident, words):
    if isinstance(words,str):
        return {"id":ident,"arm":"B","text":words}
    tokens = []
    lo = 0
    for i, word in enumerate(words):
        tokens.append({"id":"t"+str(i),"text":word,"start":lo,"end":lo+len(word)})
        lo += len(word)
    return {"id":ident,"arm":"A","text":"".join(words),"tokens":tokens}


def guest():
    lock = read("/state/config.json")
    if (os.getuid(),os.getgid(),os.getgroups()) != (65534,65534,[65534]):
        raise RuntimeError("unexpected runtime identity")
    if (any(os.access(path,os.W_OK) for path in ("/app","/state","/app/candidate/stcn/runtime.py","/state/overlay.sqlite"))
            or any(Path(path).exists() for path in ("/mnt/c","/mnt/wsl","/proc","/sys","/home"))
            or set(os.environ)-{"PATH","LANG"}):
        raise RuntimeError("filesystem or environment isolation failed")
    interfaces = socket.if_nameindex()
    if any(name != "lo" for _,name in interfaces):
        raise RuntimeError("unexpected network interface")
    with socket.socket() as sentinel:
        sentinel.settimeout(1)
        network = sentinel.connect_ex(("192.0.2.1",443))
    if network != errno.ENETUNREACH:
        raise RuntimeError("network restriction is not demonstrated")
    effects = Counter()

    def audit(event,args):
        if event.startswith(("socket.","subprocess.")) or event in {"os.system","os.exec","os.fork","os.posix_spawn"}:
            effects[event] += 1
            raise RuntimeError("unexpected student network or child process")
        if event == "import" and args[0].partition(".")[0] in MODEL_MODULES:
            effects["model_import"] += 1
            raise RuntimeError("unexpected student model import")
        if event == "open" and isinstance(args[0],(str,bytes)) and isinstance(args[2],int):
            write_mask = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC
            if args[2] & write_mask and not Path(os.fsdecode(args[0])).resolve().is_relative_to("/output"):
                effects["write_outside_output"] += 1
                raise RuntimeError("write outside the capture directory")

    sys.addaudithook(audit)
    for root,pins in (("/app",lock["app"]),("/state",lock["state"])):
        for name,digest in pins.items():
            if sha(Path(root)/name) != digest:
                raise RuntimeError("isolated candidate/asset digest mismatch")
    sys.argv = ["run.py","--app","/app/sl02-app","--fda","/app/ref-fda",
                "--manifest","/state/manifest.json","--overlay","/state/overlay.sqlite",
                "--weights","/state/weights.json","--source-overlay","/state/native.json",
                "--context-overlay","/state/context.json","--fda3","/app/fda3-study",
                "--computation","/app/r2-read","--inputs","/state/prompts.jsonl",
                "--out","/output/predictions.jsonl.gz","--paired","--cap","1300"]
    for opt,name in (("--ud-index","ud-index.json"),("--seg-weights","seg-weights.json")):
        if name in lock["state"]:
            sys.argv.extend((opt,"/state/"+name))
    with Path("/output/run.stdout").open("x",encoding="utf8") as stdout,redirect_stdout(stdout):
        try:
            runpy.run_path("/app/candidate/tools/run.py",run_name="__main__")
        except SystemExit as exit_:
            if exit_.code:
                raise RuntimeError("actual STCN candidate paired replay failed") from exit_
    path = Path("/output/predictions.jsonl.gz")
    receipt = read(path.with_name(path.name+".receipt.json"))
    results = {}
    with compressed(path,"rt",encoding="utf8") as stream:
        for row in map(json.loads,stream):
            calculation = row.get("computation") or {}
            response = row["prediction"]
            if (response.get("state") or {}).get("verified_world_write") or (response.get("state") or {}).get("external_action"):
                raise RuntimeError("student wrote a world fact or called an action")
            results[row["id"]] = {"status":response["status"],"selected_kind":(response.get("graph") or {}).get("kind"),
                                 "computation_status":calculation.get("status"),"value":calculation.get("result"),
                                 "function_id":(calculation.get("call") or {}).get("function_id"),
                                 "realization":row.get("realization")}
    loaded = MODEL_MODULES & {name.partition(".")[0] for name in sys.modules}
    if (receipt["cases"] != len(SCENARIOS) or receipt["mode_mismatches"] or effects or loaded
            or receipt["socket_attempts"] or sha(path) != receipt["prediction_sha256"]
            or results["number-def"]["value"]!="14" or results["unit-def"]["value"]!="120秒"
            or any(results[case]["computation_status"]!="UNKNOWN" for case in ("dimension-control","division-control"))):
        raise RuntimeError("runtime parity, isolation or declared read results failed")
    print(json.dumps({"status":"PASS_WITH_SCOPE","uid":os.getuid(),"gid":os.getgid(),
                      "code_and_assets_readonly":True,"unexpected_host_mounts":False,
                      "network_sentinel":errno.errorcode[network],"interfaces":interfaces,
                      "audit_attempts":effects,"loaded_model_modules":sorted(loaded),
                      "verified_world_writes":0,"external_actions":0,
                      "candidate_runtime_receipt":receipt,"public_outcomes":results},ensure_ascii=False))


def transport(path):
    spec = spec_from_file_location("_sl02_frozen_isolation",path)
    loaded = module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def host(args):
    task = Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(task))
    from stcn.io import E3, local_assets
    from stcn.computation import R2_PINS
    loc = local_assets(args.build)
    manifest = read(loc["manifest"])
    if manifest["candidate_commit"] != E3:
        raise RuntimeError("unexpected original runtime")
    inherited = transport(loc["app"]/"tools/offline_sl02.py")
    args.out.mkdir(parents=True,exist_ok=False)
    app,state,packages = (args.out / directory for directory in ("app","state","packages"))
    app_hashes, state_hashes = {},{}

    def copy(origin,dest):
        if origin.is_symlink() or not origin.is_file():
            raise RuntimeError("expected a regular pinned file")
        dest.parent.mkdir(parents=True,exist_ok=True)
        copyfile(origin,dest)
        return sha(dest)

    def stage(origin, name, expected=None):
        actual = copy(origin,app/name)
        if expected and actual != expected:
            raise RuntimeError("original dependency bytes changed: "+name)
        app_hashes[name] = actual

    for name,digest in manifest["runtime_and_replay_tools_sha256"].items():
        stage(loc["app"]/name,"sl02-app/"+name,digest)
    for path in sorted(task.glob("stcn/*.py")):
        stage(path,"candidate/"+path.relative_to(task).as_posix())
    stage(task/"tools/run.py","candidate/tools/run.py")
    stage(Path(__file__).resolve(),"offline_candidate.py")
    for file in sorted((loc["fda3"]/"fda3").glob("*.py")):
        stage(file,"fda3-study/fda3/"+file.name)
    for name,digest in R2_PINS.items():
        stage(loc["computation"]/name,"r2-read/"+name,digest)
    for file in inherited.verify_fda(loc["fda"]):
        stage(file,"ref-fda/"+file.relative_to(loc["fda"]).as_posix())
    expected_assets = {"weights":manifest["weights_sha256"],"source_overlay":manifest["private_source_overlay_sha256"],
                       **manifest["assets_sha256"]}
    if sha(loc["source"]) != expected_assets["source"]:
        raise RuntimeError("host frozen full source asset differs")
    files = {"manifest.json":"manifest","weights.json":"weights","overlay.sqlite":"overlay",
             "context.json":"context_overlay","native.json":"source_overlay"}
    for name,key in files.items():
        digest = copy(loc[key],state/name)
        if key in expected_assets and digest != expected_assets[key]:
            raise RuntimeError("original asset changed: "+key)
        state_hashes[name] = digest
    for supplied,name in ((args.ud_index,"ud-index.json"),(args.seg_weights,"seg-weights.json")):
        if supplied is not None:
            state_hashes[name] = copy(supplied,state/name)
    source_packages = args.build/"semantic-learning-02/private/offline/final-E3/packages"
    for name,digest in inherited.DEBS.items():
        if copy(source_packages/name,packages/name)!=digest:
            raise RuntimeError("pinned transport package changed")
    (packages/"SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in inherited.DEBS.items()),
                                       encoding="ascii",newline="\n")
    with (state/"prompts.jsonl").open("x",encoding="utf8",newline="\n") as fp:
        for ident, words in SCENARIOS:
            print(json.dumps(prompt(ident,words),ensure_ascii=False),file=fp)
    state_hashes["prompts.jsonl"] = sha(state/"prompts.jsonl")
    write(state/"config.json",{"app":app_hashes,"state":state_hashes})
    archive = args.out/"jail-input.tar"
    with tarfile.open(archive,"x") as fp:
        for src in (app,state,packages):
            fp.add(src,arcname=src.name)
    script = inherited.TRANSPORT.replace('chmod 0755 "$jail"',
        'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"').replace(
        "/app/offline_sl02.py guest","/app/offline_candidate.py guest").replace(
        "/tmp/sl02-offline.","/tmp/stcn01-offline.")
    result_path,error_path = args.out/"guest.json",args.out/"guest.stderr"
    with archive.open("rb") as source,result_path.open("xb") as stdout,error_path.open("xb") as stderr:
        subprocess.run(["wsl.exe","-d",inherited.DISTRIBUTION,"-u","root","--exec","/bin/bash","-c",script],
                       stdin=source,stdout=stdout,stderr=stderr,check=True,timeout=180)
    ns = re.search(rb"host=(net:\[\d+\]) guest=(net:\[\d+\])",error_path.read_bytes())
    if not ns or ns[1] == ns[2]:
        raise RuntimeError("missing independent kernel network namespace proof")
    report = read(result_path)
    report.update({"distinct_kernel_network_namespace":True,"full_parent_source_host_sha256":expected_assets["source"],
                   "archived_dependency_count":len(app_hashes),
                   "stcn_runtime_pins":{n.removeprefix("candidate/"):h for n,h in app_hashes.items()
                                        if n.startswith("candidate/")},
                   "read_def_pins":R2_PINS,"host_runner_sha256":sha(Path(__file__).resolve()),
                   "source_scope":"candidate, exact E3 app, FDA, compiled overlay, MiCLS and native sidecar. "
                   "Full parent DB remains outside the jail. Optional POS and weight sidecars are hash-bound.",
                   "pos_overlay_staged":state_hashes.get("ud-index.json"),
                   "segmentation_weights_staged":state_hashes.get("seg-weights.json")})
    write(args.report,report)
    print(json.dumps({k:report[k] for k in ("status","uid","distinct_kernel_network_namespace",
                                            "public_outcomes")},ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["guest"]:
        guest()
    else:
        p = ArgumentParser(description=__doc__)
        for name in ("build","out","report"):
            p.add_argument("--"+name,type=Path,required=True)
        p.add_argument("--ud-index",type=Path)
        p.add_argument("--seg-weights",type=Path)
        host(p.parse_args())
