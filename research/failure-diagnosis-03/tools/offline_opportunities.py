"""Codex, 2026-12-02. Exercise FDA-03's actual capture under the established WSL jail."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile
import errno
import json
import os
import re
import socket
import subprocess
import sys
import tarfile


TASK = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def guest():
    sys.path.insert(0, "/app/tools")
    from run_opportunities import parser, run

    if os.getuid() != 65534 or os.access("/app", os.W_OK) or os.access("/state", os.W_OK):
        raise RuntimeError("expected nonprivileged and readonly capture")
    if any(Path(name).exists() for name in ("/mnt/c", "/host", "/proc/1/root")):
        raise RuntimeError("host mount exposed in research replay")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sentinel:
        sentinel.settimeout(1)
        unreachable = sentinel.connect_ex(("1.1.1.1", 443))
    if unreachable != errno.ENETUNREACH:
        raise RuntimeError("kernel network sentinel did not return ENETUNREACH")
    seen = Counter()
    tools = {"openai", "ollama", "torch", "transformers", "sentence_transformers", "paddle", "llama_cpp"}

    def audit(event, values):
        if event.startswith(("socket.", "subprocess.")) or event in {"os.system", "os.posix_spawn"}:
            seen[event] += 1
            raise RuntimeError("outside process or networking forbidden in student capture")
    sys.addaudithook(audit)
    opts = parser().parse_args([
        "--fda02", "/app/fda02", "--fda", "/app/ref-fda", "--sl02-app", "/app/sl02-app",
        "--release-manifest", "/state/freeze.json", "--weights", "/state/weights.json",
        "--source-overlay", "/state/native.json", "--overlay", "/state/overlay.sqlite",
        "--context-overlay", "/state/context.json", "--inputs", "/state/prompts.jsonl", "--out", "/output/opportunities",
        "--cap", "180", "--paired", "--run-id", "fda03-kernel",
    ])
    with Path("/output/study.stdout").open("x", encoding="utf8") as capture, redirect_stdout(capture):
        result = run(opts)
    receipt = json.loads(Path("/output/opportunities/RECEIPT.json").read_bytes())
    from gzip import open as gz
    actions, writes = 0, 0
    with gz("/output/opportunities/NATURAL.private.jsonl.gz", "rt", encoding="utf8") as handle:
        for row in map(json.loads, handle):
            for turn in row["turns"]:
                state = turn.get("state") or {}
                writes += bool(state.get("verified_world_write"))
                actions += bool(state.get("external_action"))
    loaded = tools & {name.split(".")[0] for name in sys.modules}
    if result or seen or loaded or writes or actions:
        raise RuntimeError("student audit found an unexpected effect")
    print(json.dumps({"status": "PASS", "uid": os.getuid(), "network_sentinel": errno.errorcode[unreachable],
                      "sockets_and_subprocesses": dict(seen), "model_modules": sorted(loaded),
                      "no_host_mounts": True, "code_and_assets_readonly": True, "verified_world_writes": writes,
                      "external_actions": actions, "turns_across_four_modes": receipt["counts"]["turns"] * 4,
                      "receipt": receipt}, ensure_ascii=False))


def module(path):
    spec = spec_from_file_location("sl02_jail_transport", path)
    result = module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def host(a):
    prior = a.build / "failure-diagnosis-03/baseline"
    sl02 = a.build / "semantic-learning-02"
    release = sl02 / "private/release-E3"
    inherited = module(release / "app/tools/offline_sl02.py")
    arch = a.out
    arch.mkdir(exist_ok=False, parents=True)
    app, state, packages = [arch / name for name in ("app", "state", "packages")]

    def stage(source, destination):
        if source.is_symlink() or not source.is_file():
            raise ValueError("non-regular baseline path")
        destination.parent.mkdir(parents=True, exist_ok=True)
        copyfile(source, destination)

    manifest = json.loads((release / "RELEASE_MANIFEST.json").read_bytes())
    tested_code = {}
    for name, expected in manifest["runtime_and_replay_tools_sha256"].items():
        origin = release / "app" / name
        if sha(origin) != expected:
            raise ValueError("frozen E3 code drift")
        stage(origin, app / "sl02-app" / name)
    for name in ("fda3/__init__.py", "fda3/opportunities.py", "fda3/execution.py", "tools/run_opportunities.py",
                 "tools/offline_opportunities.py"):
        origin = TASK / name
        stage(origin, app / name)
        tested_code[name] = sha(origin)
    for path in (prior / "fda2").glob("*.py"):
        stage(path, app / "fda02/fda2" / path.name)
    stage(prior / "tools/semantic_replay.py", app / "fda02/tools/semantic_replay.py")
    parent = sl02 / "ref-fda"
    for path in inherited.verify_fda(parent):
        stage(path, app / "ref-fda" / path.relative_to(parent))
    prior_offline = sl02 / "private/offline/final-E3"
    for name, expected in inherited.DEBS.items():
        asset = prior_offline / "packages" / name
        if sha(asset) != expected:
            raise ValueError("pinned distribution package changed")
        stage(asset, packages / name)
    (packages / "SHA256SUMS").write_text("".join(f"{value}  {name}\n" for name, value in inherited.DEBS.items()),
                                         encoding="ascii", newline="\n")
    for item, name in ((release / "RELEASE_MANIFEST.json", "freeze.json"),
                       (release / "data/release_weights.json", "weights.json"),
                       (release / "data/source_overlay.json", "native.json"),
                       (prior_offline / "state/overlay.sqlite", "overlay.sqlite"),
                       (prior_offline / "state/context.json", "context.json"), (a.inputs, "prompts.jsonl")):
        stage(item, state / name)
    archive = arch / "jail-input.tar"
    with tarfile.open(archive, "x") as out:
        for path in (app, state, packages):
            out.add(path, arcname=path.name)
    transport = inherited.TRANSPORT.replace(
        'chmod 0755 "$jail"', 'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"'
    ).replace("/app/offline_sl02.py guest", "/app/tools/offline_opportunities.py guest").replace(
        "/tmp/sl02-offline.", "/tmp/fda03-offline.")
    raw, stderr = arch / "guest.json", arch / "guest.stderr"
    with archive.open("rb") as data, raw.open("xb") as output, stderr.open("xb") as diagnostics:
        subprocess.run(["wsl.exe", "-d", inherited.DISTRIBUTION, "-u", "root", "--exec", "/bin/bash",
                        "-c", transport], stdin=data, stdout=output, stderr=diagnostics, check=True, timeout=180)
    host_guest = re.search(rb"host=(net:\[\d+\]) guest=(net:\[\d+\])", stderr.read_bytes())
    if host_guest is None or host_guest.group(1) == host_guest.group(2):
        raise RuntimeError("no separate network namespace demonstrated")
    result = json.loads(raw.read_bytes())
    result.update(tested_code_sha256=tested_code, distinct_network_namespace=True, tar_sha256=sha(archive),
                  source_scope="compiled overlay, MiCLS and native sidecar; full private parent only on host")
    a.report.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    print(json.dumps({key: value for key, value in result.items() if key != "receipt"}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["guest"]:
        guest()
    else:
        cli = ArgumentParser(description=__doc__)
        for option in ("build", "inputs", "out", "report"):
            cli.add_argument("--" + option, type=Path, required=True)
        host(cli.parse_args())
