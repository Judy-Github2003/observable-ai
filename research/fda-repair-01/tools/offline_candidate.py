"""Codex, 2026-12-02. Run the frozen FR01 candidate in the pinned SL02 WSL jail."""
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
import socket
import subprocess
import sys
import tarfile


MODEL_MODULES = frozenset({
    "anthropic", "deepseek", "huggingface_hub", "llama_cpp", "mindspore", "ollama",
    "onnxruntime", "openai", "paddle", "sentence_transformers", "tensorflow", "torch", "transformers",
})
SCENARIOS = (
    ("measure-count", ("销量达到五万份。",)),
    ("measure-change", ("产量增加三百件。",)),
    ("overt-source", ("技术员从办公室拿了纸张。",)),
    ("no-source", ("同学拿了铅笔。",)),
    ("bad-measure", ("营收增长二点百分之十二。",)),
    ("count-is-not-actor", ("三百人提交了技术文档。",)),
    ("hearsay", ("尚未证实地图在盒子里。", "地图在哪里？")),
    ("conditional", ("如果钥匙在书包里，就告诉老师。", "钥匙在哪里？")),
    ("negation", ("水杯没有在抽屉里。", "水杯在哪里？")),
    ("revised-premise", ("盒子在教室。", "更正，盒子在办公室。", "盒子在哪里？")),
)


def sha(path):
    with path.open("rb") as fp:
        return file_digest(fp, "sha256").hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def dump(path, value):
    Path(path).write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8"))


def guest():
    if (os.getuid(), os.getgid(), os.getgroups()) != (65534, 65534, [65534]):
        raise RuntimeError("unprivileged guest identity was not installed")
    tree = ("/app", "/state", "/app/sl02-app/sl02/nominal.py", "/state/overlay.sqlite")
    if any(os.access(name, os.W_OK) for name in tree):
        raise RuntimeError("staged code and source must be read-only")
    if any(Path(name).exists() for name in ("/mnt/c", "/mnt/wsl", "/proc", "/sys", "/home")):
        raise RuntimeError("unexpected host mount")
    if any(name not in ("PATH", "LANG") for name in os.environ):
        raise RuntimeError("unexpected inherited environment")
    interfaces = socket.if_nameindex()
    if any(name != "lo" for _, name in interfaces):
        raise RuntimeError("unexpected network interface")
    with socket.socket() as sentinel:
        sentinel.settimeout(1)
        unreachable = sentinel.connect_ex(("192.0.2.1", 443))
    if unreachable != errno.ENETUNREACH:
        raise RuntimeError("kernel network did not return ENETUNREACH")

    events = Counter()
    external_process_events = {"os.system", "os.exec", "os.fork", "os.posix_spawn"}

    def audit(event, args):
        if event.startswith(("socket.", "subprocess.")) or event in external_process_events:
            events[event] += 1
            raise RuntimeError("student attempted network or an external process")
        if event == "import" and args[0].partition(".")[0] in MODEL_MODULES:
            events["model_import"] += 1
            raise RuntimeError("student attempted model import")
        if event == "open" and isinstance(args[0], (str, bytes)):
            path, flags = Path(os.fsdecode(args[0])).resolve(), args[2]
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC) and not path.is_relative_to("/output"):
                events["write_outside_output"] += 1
                raise RuntimeError("student attempted to write outside its capture directory")

    sys.addaudithook(audit)
    lock = load("/state/config.json")
    for prefix, items in (("/app/sl02-app", lock["candidate_files"]), ("/state", lock["state_assets"])):
        for name, expected in items.items():
            if sha(Path(prefix) / name) != expected:
                raise RuntimeError("staged kernel panel diverged from pins")
    sys.path.insert(0, "/app/sl02-app/tools")
    from run_research import main

    sys.argv = ["run_research.py", "--fda", "/app/ref-fda", "--arm", "ABCD", "--route", "b",
                "--budget", "2048", "--overlay", "/state/overlay.sqlite", "--context-overlay", "/state/context.json",
                "--source-overlay", "/state/native.json", "--weights", "/state/weights.json",
                "--inputs", "/state/prompts.jsonl", "--out", "/output/replay.jsonl.gz", "--run",
                "fr01-kernel", "--cap", "180", "--historical-trace", "--paired"]
    with Path("/output/replay.stdout").open("x", encoding="utf8") as output, redirect_stdout(output):
        failed = main()
    prediction = Path("/output/replay.jsonl.gz")
    receipt = load(prediction.with_name(prediction.name + ".receipt.json"))
    outcomes = {}
    writes, actions, turns = 0, 0, 0
    with compressed(prediction, "rt", encoding="utf8") as stream:
        for row in map(json.loads, stream):
            statuses, frames = [], []
            for result in row["turns"]:
                state = result.get("state") or {}
                writes += bool(state.get("verified_world_write"))
                actions += bool(state.get("external_action"))
                statuses.append(result["status"])
                frames.append((result.get("graph") or {}).get("predicate"))
                turns += 1
            outcomes[row["id"]] = {"statuses": statuses, "selected_frames": frames}
    loaded = sorted(MODEL_MODULES & {key.partition(".")[0] for key in sys.modules})
    if (failed or receipt["socket_attempts"] or loaded or events or writes or actions
            or len(outcomes) != len(SCENARIOS) or turns != sum(len(v) for _, v in SCENARIOS)):
        raise RuntimeError("student isolation or functional accounting failed")
    print(json.dumps({
        "status": "PASS_WITH_SCOPE", "uid": os.getuid(), "gid": os.getgid(),
        "network_sentinel": errno.errorcode[unreachable], "interfaces": interfaces,
        "host_mounts_hidden": True, "code_and_assets_readonly": True, "audit_attempts": events,
        "model_runtime_modules": loaded, "verified_world_writes": writes, "external_actions": actions,
        "cases": len(outcomes), "turns_each_mode": turns, "modes": list(receipt["timing"]),
        "functional_mode_differences": receipt["inconsistent"], "prediction_sha256": sha(prediction),
        "public_synthetic_outcomes": outcomes, "receipt": receipt,
    }, ensure_ascii=False))


def import_transport(path):
    spec = spec_from_file_location("_frozen_sl02_transport", path)
    transport = module_from_spec(spec)
    spec.loader.exec_module(transport)
    return transport


def host(args):
    from common import assets, verify
    from replay import stage

    release, locations = assets(args.build)
    frozen = verify(args.build)
    inherited = import_transport(release / "app/tools/offline_sl02.py")
    args.out.mkdir(exist_ok=False, parents=True)
    stage_root = args.out / "staged"
    stage_root.mkdir()
    patched, patches = stage(release / "app", stage_root, "B")
    app, state, packages = (args.out / name for name in ("app", "state", "packages"))

    def copy(origin, target):
        if origin.is_symlink() or not origin.is_file():
            raise ValueError("expected a regular candidate or pinned asset")
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(origin, target)

    def from_release(name):
        return patched / name

    manifest = load(release / "RELEASE_MANIFEST.json")
    runtime_keys = sorted(set(manifest["runtime_and_replay_tools_sha256"]) | set(patches))
    candidate_files = {name: sha(from_release(name)) for name in runtime_keys}
    for name in runtime_keys:
        copy(from_release(name), app / "sl02-app" / name)
        expected = patches[name]["after"] if name in patches else manifest["runtime_and_replay_tools_sha256"][name]
        if candidate_files[name] != expected:
            raise RuntimeError("staged B candidate differs at " + name)
    this_file = Path(__file__).resolve()
    copy(this_file, app / "offline_candidate.py")
    parent = locations["fda"]
    for path in inherited.verify_fda(parent):
        copy(path, app / "ref-fda" / path.relative_to(parent))
    prior_packages = args.build / "semantic-learning-02/private/offline/final-E3/packages"
    for name, expected in inherited.DEBS.items():
        origin = prior_packages / name
        if sha(origin) != expected:
            raise RuntimeError("a pinned SL02 distribution package differs")
        copy(origin, packages / name)
    (packages / "SHA256SUMS").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in inherited.DEBS.items()), encoding="ascii", newline="\n",
    )
    asset_map = {"native.json": "source_overlay", "context.json": "context_overlay",
                 "overlay.sqlite": "overlay", "weights.json": "weights"}
    state_assets = {}
    for name, key in asset_map.items():
        origin = locations[key]
        copy(origin, state / name)
        state_assets[name] = sha(state / name)
        if frozen["assets"][key] != state_assets[name]:
            raise RuntimeError("kernel asset differs from frozen release")
    with (state / "prompts.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for case, turns in SCENARIOS:
            print(json.dumps({"id": case, "turns": turns}, ensure_ascii=False), file=stream)
    state_assets["prompts.jsonl"] = sha(state / "prompts.jsonl")
    dump(state / "config.json", {"candidate_files": candidate_files, "state_assets": state_assets})
    archive = args.out / "jail-input.tar"
    with tarfile.open(archive, "x") as out:
        for tree in (app, state, packages):
            out.add(tree, arcname=tree.name)
    transport = inherited.TRANSPORT.replace(
        'chmod 0755 "$jail"', 'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"',
    ).replace("/app/offline_sl02.py guest", "/app/offline_candidate.py guest").replace(
        "/tmp/sl02-offline.", "/tmp/fr01-offline.",
    )
    raw, stderr = args.out / "guest.json", args.out / "guest.stderr"
    with archive.open("rb") as source, raw.open("xb") as output, stderr.open("xb") as diagnostics:
        subprocess.run(["wsl.exe", "-d", inherited.DISTRIBUTION, "-u", "root", "--exec", "/bin/bash",
                        "-c", transport], stdin=source, stdout=output, stderr=diagnostics, check=True, timeout=180)
    ns = re.search(rb"host=(net:\[\d+\]) guest=(net:\[\d+\])", stderr.read_bytes())
    if ns is None or ns.group(1) == ns.group(2):
        raise RuntimeError("separate kernel network namespace not demonstrated")
    result = load(raw)
    result.update(sl02_commit=frozen["runtime"], distinct_network_namespace=True, candidate_patch_pins=patches,
                  candidate_runner_sha256=sha(this_file), archive_sha256=sha(archive), stage_asset_pins=state_assets,
                  source_scope=("Only the compiled overlay, MiCLS context, native sidecar and E3 weights were staged. "
                                "The full private SC02 parent was hash-verified on the host and not copied."))
    dump(args.report, result)
    print(json.dumps({name: value for name, value in result.items() if name != "receipt"}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["guest"]:
        guest()
    else:
        parser = ArgumentParser(description=__doc__)
        for option in ("build", "out", "report"):
            parser.add_argument("--" + option, type=Path, required=True)
        host(parser.parse_args())
