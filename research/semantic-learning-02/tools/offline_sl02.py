"""Codex, 2026-12-02. Exercise the genuine SL02 CLI in an ephemeral WSL jail."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
import errno
from hashlib import file_digest
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor


DISTRIBUTION = "ARLS-R03-Course-debian"
FDA_SUMS = "73266a08b62c60b09b7964b7d0fd07981c1087d4127f94b9e11fe10a5aa38b22"
DEBS = {
    "libsqlite3-0_3.40.1-2+deb12u2_amd64.deb": "a8d78b40e9b4e422224aeebfe0e4dfc243f6acf3532490b0c05480d4283d41e2",
    "python3.11-minimal_3.11.2-6+deb12u9_amd64.deb": "b5f855ab922dfcd5d1a3223b2118c3dae13ffc7751b0cd5dc24740386323a33a",
    "libpython3.11-minimal_3.11.2-6+deb12u9_amd64.deb": "69f41cfa3f4ba17284e538f843069d7529c53c207d2ae17a5b02785944870e33",
    "libpython3.11-stdlib_3.11.2-6+deb12u9_amd64.deb": "10f13e000ee757f5f2d2d3569f9e30546214a0c850acd78695feae373bfa3e53",
    "libexpat1_2.5.0-1+deb12u5_amd64.deb": "cae5ded666d8573dd33060bc66fbac21eea8b101a6b56e2af8bd590fcfa65d79",
    "libssl3_3.0.22-1~deb12u2_amd64.deb": "cb4784740daa9b3b0eaea2b444bbefa686794afbbf3d678d238c1fd9875f2efd",
}
SCOPE = (
    ("compound-and-source", False, (
        "教师选购了三台便携式显微镜。", "企业设立海外技术部门。", "公司建立了评审委员会。",
        "学生买了朋友的两本笔记本。", "报告的封面是红色的。", "老师在教室。",
        "老师有两本书。", "库房里有传感器。", "我没带文档。", "经理说工人买了设备。",
        "小李把新设备递给了工人。", "小张把桌上的笔记本还给了老师。", "学校成立了研究小组。",
    )),
    ("affirmation-and-repair", True, (
        "小红把苹果放进盒子。", "盒子在教室。", "苹果在哪里？",
        "我刚才说错了，盒子其实在办公室。", "苹果在哪里？",
        "盒子其实不在办公室。", "盒子在哪里？",
        "盒子在图书馆。", "盒子在哪里？",
    )),
    ("epistemic-and-negative", True, (
        "尚未证实盒子在教室。", "盒子在哪里？", "听说钥匙在仓库。", "钥匙到底放在哪儿？",
        "如果书包在教室，就告诉老师。", "书包在哪里？", "地图没有在抽屉。", "地图在哪里？",
    )),
)
MODEL_MODULES = frozenset({"openai", "anthropic", "transformers", "sentence_transformers", "torch", "tensorflow",
                           "onnxruntime", "ollama", "llama_cpp", "deepseek", "paddle", "mindspore"})


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def dump_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def guest():
    if (os.getuid(), os.getgid()) != (65534, 65534) or os.getgroups() != [65534]:
        raise RuntimeError("CLI must execute under isolated unprivileged identity")
    if any(Path(mount).exists() for mount in ("/mnt/c", "/mnt/wsl", "/proc", "/sys", "/home")):
        raise RuntimeError("CLI jail exposed a host mount")
    if os.access("/app", os.W_OK) or os.access("/state", os.W_OK):
        raise RuntimeError("CLI code and assets must be read-only to the guest")
    interfaces = socket.if_nameindex()
    if any(name != "lo" for _, name in interfaces):
        raise RuntimeError("Unexpected interface in independent network namespace")
    with socket.socket() as sentinel:
        denied = sentinel.connect_ex(("192.0.2.1", 443))
    if denied != errno.ENETUNREACH:
        raise RuntimeError(f"Kernel network sentinel returned {errno.errorcode.get(denied, denied)}")

    attempts = Counter()
    forbidden = ("subprocess.Popen", "os.system", "os.exec", "os.fork", "os.posix_spawn")

    def audit(event, args):
        if event.startswith("socket.") or event in forbidden:
            attempts[event] += 1
            raise RuntimeError(f"Forbidden runtime event: {event}")
        if event == "import" and args[0].split(".")[0] in MODEL_MODULES:
            attempts["model_import"] += 1
            raise RuntimeError(f"Forbidden model runtime import: {args[0]}")

    sys.addaudithook(audit)
    sys.path.insert(0, "/app")
    config = json.loads(Path("/state/config.json").read_bytes())
    exact = {str(path.relative_to("/app")): sha(path) for path in Path("/app/sl02").rglob("*") if path.is_file()}
    if exact != config["runtime_sha256"]:
        raise RuntimeError("Staged candidate file hashes do not match freeze")
    for name, expected in config["supplied_assets"].items():
        if sha(Path("/state") / name) != expected:
            raise RuntimeError("Staged asset hash mismatch: " + name)
    model_settings = [name for name in os.environ if name not in ("PATH", "LANG")]
    if model_settings:
        raise RuntimeError("Unexpected inherited environment")

    profiles = {"no_historical_source": []}
    source_opts = []
    for flag, name in (("--source", "source.sqlite"), ("--overlay", "overlay.sqlite"),
                       ("--context-overlay", "context.json"), ("--source-overlay", "native.json")):
        if name in config["supplied_assets"]:
            source_opts.extend((flag, "/state/" + name))
    if source_opts:
        profiles["supplied_historical_and_native_overlays"] = source_opts
    weights_opts = ["--weights", "/state/weights.json"] if "weights.json" in config["supplied_assets"] else []
    checks = []
    world_writes = actions = turns = equal_mode_turns = 0
    modes = ("off", "counters", "full") if config["compare_modes"] else ("off",)
    for profile, source in profiles.items():
        for route in ("a", "b", "joint"):
            for group, session, texts in SCOPE:
                stable = None
                for mode in modes:
                    sys.argv = ["sl02", "--fda", "/app/ref-fda", "--route", route, "--arm", config["arm"],
                                "--observation", mode, *weights_opts, *source,
                                *(["--session"] if session else []), *texts]
                    stream = io.StringIO()
                    with redirect_stdout(stream):
                        runpy.run_module("sl02", run_name="__main__", alter_sys=True)
                    result = json.loads(stream.getvalue())
                    projection = result["results"]
                    if len(projection) != len(texts) or result["socket_attempts"]:
                        raise RuntimeError("CLI failed replay accounting or attempted networking")
                    if stable is None:
                        stable = projection
                    elif projection != stable:
                        raise RuntimeError(f"CLI function diverged in {profile}/{route}/{group}/{mode}")
                    else:
                        equal_mode_turns += len(projection)
                    world_writes += result["verified_world_writes"]
                    actions += result["external_actions"]
                    turns += len(projection)
                checks.append({"profile": profile, "route": route, "group": group, "cases": stable})
    loaded_models = sorted({name.split(".")[0] for name in sys.modules} & MODEL_MODULES)
    if turns < 90 or world_writes or actions or attempts or loaded_models:
        raise RuntimeError("Isolation verification failed")
    print(json.dumps({"uid": os.getuid(), "gid": os.getgid(), "supplemental_gids": os.getgroups(),
                      "network_sentinel": errno.errorcode[denied], "interfaces": interfaces,
                      "host_mounts_hidden": True, "code_and_assets_readonly": True, "process_audit": attempts,
                      "model_runtime_modules": loaded_models, "verified_world_writes": world_writes,
                      "external_actions": actions, "turns": turns, "paired_equal_mode_turns": equal_mode_turns,
                      "capture_modes": modes, "cli_invocations": len(modes) * len(checks), "replays": checks,
                      "linux": os.uname().release, "python": sys.version.split()[0], "freeze": config},
                     ensure_ascii=False, sort_keys=True))


TRANSPORT = r'''
set -euo pipefail
base=$(mktemp -d /tmp/sl02-offline.XXXXXXXX)
cleanup(){ case "$base" in /tmp/sl02-offline.*) find "$base" -depth -delete;; esac; }
trap cleanup EXIT
mkdir "$base/bundle" "$base/jail"
tar -xf - -C "$base/bundle"
(cd "$base/bundle/packages" && sha256sum --check --status SHA256SUMS)
jail="$base/jail"
for deb in "$base/bundle"/packages/*.deb; do dpkg-deb --extract "$deb" "$jail"; done
while IFS= read -r lib; do
    [ ! -f "$lib" ] || (cd "$jail" && cp --dereference --parents -- "$lib" .)
done < <(
    for binary in "$jail/usr/bin/python3.11" "$jail/usr/lib/python3.11/lib-dynload/"*.so; do
        ldd "$binary" 2>/dev/null || true
    done | awk '/=> \// {print $3} /^[[:space:]]*\// {print $1}' | sort -u
)
[ -z "$(find "$base/bundle/app" "$base/bundle/state" -type l -print -quit)" ]
mv "$base/bundle/app" "$base/bundle/state" "$jail/"
chmod 0755 "$jail"
chmod -R a+rX,go-w "$jail/app" "$jail/state"
host_net=$(readlink /proc/self/ns/net)
timeout -k 5s 75s unshare --net --ipc --pid --mount --mount-proc --fork --kill-child --propagation private \
    /bin/bash -c '
        set -eu
        guest_net=$(readlink /proc/self/ns/net)
        [ "$guest_net" != "$2" ]
        printf "namespaces host=%s guest=%s\n" "$2" "$guest_net" >&2
        exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/sbin/chroot \
            --userspec=65534:65534 --groups=65534 "$1" /usr/bin/python3.11 -I -B -S /app/offline_sl02.py guest
    ' sl02-namespace "$jail" "$host_net"
'''


def verify_fda(fda):
    required = {"fda-task/adapters/live.py", "fda-task/tools/run_live.py", "fda-task/fda/core.py",
                "frozen/FROZEN_REPLAY.json", "frozen/checkpoint.json"}
    signed = {}
    manifest = fda / "SHA256SUMS.txt"
    if sha(manifest) != FDA_SUMS:
        raise ValueError("FDA release manifest hash differs from the frozen input")
    for line in manifest.read_text("utf-8-sig").splitlines():
        digest, name = line.split(None, 1)
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or name in signed:
            raise ValueError("Unsafe or duplicate FDA manifest member")
        signed[name] = digest
    if not required.issubset(signed):
        raise ValueError("FDA manifest missing runtime members")
    runtime = set(json.loads((fda / "frozen/FROZEN_REPLAY.json").read_bytes())["runtime_blob_sha256"])
    if not {"frozen/" + name for name in runtime}.issubset(signed):
        raise ValueError("Frozen research runtime not covered by the FDA manifest")
    files = []
    for name in sorted(signed):
        if name in required or name.startswith(("fda-task/fda/", "frozen/research/")):
            file = fda / name
            if file.is_symlink() or sha(file) != signed[name]:
                raise ValueError(f"FDA release member mismatch: {name}")
            files.append(file)
    return files


def stage_candidate(args, app):
    (app / "sl02").mkdir(parents=True)
    if args.commit:
        repo = args.repo
        commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--verify", args.commit + "^{commit}"], timeout=20).decode().strip()
        prefix = "research/semantic-learning-02/sl02/"
        listing = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", "-z", commit, prefix], timeout=20)
        members = listing.decode().strip("\0").split("\0") if listing else []
        if prefix + "__main__.py" not in members:
            raise ValueError("Candidate commit does not contain the SL02 CLI")
        for member in members:
            if not member.startswith(prefix) or Path(member).suffix not in (".py", ".json"):
                raise ValueError("Candidate contains a runtime file with unexpected kind")
            content = subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:{member}"], timeout=20)
            target = app / "sl02" / member[len(prefix):]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    else:
        commit = None
        for file in sorted((args.task / "sl02").rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts:
                if file.is_symlink() or file.suffix not in (".py", ".json"):
                    raise ValueError("Candidate contains a runtime file with unexpected kind")
                target = app / "sl02" / file.relative_to(args.task / "sl02")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
    return commit, {str(p.relative_to(app)).replace("\\", "/"): sha(p) for p in sorted((app / "sl02").rglob("*")) if p.is_file()}


def run_isolation(args):
    args.out.mkdir(parents=True, exist_ok=False)
    app, state, packs = (args.out / name for name in ("app", "state", "packages"))
    config = {"arm": args.arm, "candidate_commit": None, "supplied_assets": {},
              "compare_modes": args.compare_modes}
    config["candidate_commit"], config["runtime_sha256"] = stage_candidate(args, app)
    shutil.copyfile(Path(__file__), app / "offline_sl02.py")
    for member in verify_fda(args.fda):
        destination = app / "ref-fda" / member.relative_to(args.fda)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(member, destination)
    for option, filename in (("source", "source.sqlite"), ("overlay", "overlay.sqlite"),
            ("context_overlay", "context.json"), ("source_overlay", "native.json"), ("weights", "weights.json")):
        source = getattr(args, option)
        if source:
            actual = sha(source)
            expected = getattr(args, option + "_sha256", None)
            if expected and actual != expected:
                raise ValueError(f"Frozen SL02 asset SHA mismatch: {option}")
            config["supplied_assets"][filename] = actual
            state.mkdir(exist_ok=True)
            shutil.copyfile(source, state / filename)
    state.mkdir(exist_ok=True)
    dump_json(state / "config.json", config)
    packs.mkdir()
    for name, expected in DEBS.items():
        source = args.packages / name
        if sha(source) != expected:
            raise ValueError(f"Previously reviewed Debian runtime hash mismatch: {name}")
        shutil.copyfile(source, packs / name)
    (packs / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n, h in DEBS.items()), encoding="ascii", newline="\n")
    archive_path = args.out / "offline-input.tar"
    with tarfile.open(archive_path, "x", format=tarfile.PAX_FORMAT) as archive:
        for directory in (app, state, packs):
            archive.add(directory, arcname=directory.name)
    raw_path, stderr = args.out / "guest.private.json", args.out / "guest.stderr"
    with archive_path.open("rb") as archive, raw_path.open("xb") as result, stderr.open("xb") as errors:
        invocation = ["wsl.exe", "-d", args.distribution, "-u", "root", "--exec", "/bin/bash", "-c", TRANSPORT]
        subprocess.run(invocation, stdin=archive, stdout=result, stderr=errors, check=True, timeout=100)
    data = json.loads(raw_path.read_bytes())
    match = re.search(rb"namespaces host=(net:\[\d+\]) guest=(net:\[\d+\])", stderr.read_bytes())
    if not match or match.group(1) == match.group(2) or data["freeze"] != config:
        raise ValueError("Missing distinct namespace, or freeze changed during execution")
    contexts = Counter()
    by_group = {}
    examples = Counter()
    for replay in data.pop("replays"):
        group = "/".join(replay[k] for k in ("profile", "route", "group"))
        contexts[replay["group"]] += len(replay["cases"])
        by_group[group] = {"turns": len(replay["cases"]), "status": Counter(case["status"] for case in replay["cases"])}
        cases = replay["cases"]
        if replay["group"] == "affirmation-and-repair":
            examples["correct_supported_answer_before_repair"] += cases[2].get("answer") not in (None, "") and "教室" in cases[2]["answer"]
            examples["correct_supported_answer_after_repair"] += cases[4].get("answer") not in (None, "") and "办公室" in cases[4]["answer"]
            examples["stale_location_after_repair"] += bool(cases[4].get("answer") and "教室" in cases[4]["answer"])
        if replay["group"] == "epistemic-and-negative":
            examples["unlicensed_query_answers"] += sum(bool(cases[index].get("answer")) for index in (1, 3, 5, 7))
        if replay["group"] == "compound-and-source":
            retained = (row["graph"] for row in cases[1]["retained"] if not row.get("hard_rejected"))
            targets = (graph.get("roles", {}).get("theme", {}) for graph in retained
                       if graph.get("predicate") == "sl02-establish")
            examples["compound_target_retained"] += any(
                theme.get("type") == "organization" and theme.get("name") == "部门"
                and theme.get("modifiers") == ["海外", "技术"] for theme in targets
            )
    report = {**data, "status": "PASS", "measurement": "actual SL02 CLI, real WSL2 Linux namespaces and chroot",
              "wsl_distribution": args.distribution, "host_network_namespace": match.group(1).decode(),
              "guest_network_namespace": match.group(2).decode(), "worksets": len(by_group),
              "by_group": by_group, "turns_by_feature_group": contexts, "public_probe_semantic_witnesses": examples,
              "guest_private_receipt_sha256": sha(raw_path), "input_bundle_sha256": sha(archive_path),
              "debian_package_sha256": DEBS, "source_scope": "Only the staged assets listed in the receipt were used.",
              "audit_scope": "Runtime Python audit and kernel network denial. The sentinel runs before the CLI and is not a student call."}
    result_path = args.receipt or args.out / "OFFLINE_RUNTIME.json"
    dump_json(result_path, report)
    print(json.dumps({key: report[key] for key in ("status", "measurement", "turns", "cli_invocations", "paired_equal_mode_turns", "public_probe_semantic_witnesses")}, ensure_ascii=False))


def run_tests(args):
    launcher = sys.executable if Path(sys.executable).is_file() else shutil.which("python")
    research = args.research.resolve(strict=True)
    fda = args.fda.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    suites = ("semantic-conversion-02", "semantic-solver-01", "semantic-solver-02", "semantic-learning-01",
              "failure-diagnosis-01", "semantic-learning-02")
    roots = list(research / name for name in suites)
    shared = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "SL02_FDA_EXTRACT": str(fda),
              "FDA_RUNTIME_RESEARCH": str(fda / "frozen/research"), "FDA_RUNTIME_CHECKPOINT": str(fda / "frozen/checkpoint.json")}

    def run(name):
        root = research / name
        env = {**shared, "PYTHONPATH": os.pathsep.join(map(str, [root, *[p for p in roots if p != root]]))}
        if name == "failure-diagnosis-01":
            env["PYTHONPATH"] = os.pathsep.join((str(fda / "fda-task"), str(root)))
        path = args.out / f"{name}.log"
        with path.open("xb") as output:
            process = subprocess.run([launcher, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-v"],
                                     cwd=root, env=env, stdout=output, stderr=subprocess.STDOUT, timeout=120)
        log = path.read_text(encoding="utf-8")
        total = re.search(r"Ran (\d+) tests?", log)
        skipped = re.search(r"skipped=(\d+)", log)
        return {"suite": name, "exit": process.returncode, "tests": int(total.group(1)) if total else None,
                "skipped": int(skipped.group(1)) if skipped else 0, "log_sha256": sha(path)}

    with ThreadPoolExecutor(max_workers=3) as workers:
        results = list(workers.map(run, suites))
    total = len(results)
    healthy = [r for r in results if r["exit"] == 0 and r["tests"] and not r["skipped"]]
    report = {"status": "PASS" if total == len(healthy) else "REVIEW_FAILED", "suites": results,
              "tests_passed": sum(r["tests"] for r in healthy), "suites_executed": total}
    dump_json(args.receipt or args.out / "INHERITED_TESTS.json", report)
    print(json.dumps(report, ensure_ascii=False))
    if total != len(healthy):
        raise SystemExit(1)


def main():
    if sys.argv[1:] == ["guest"]:
        guest()
        return
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    for name in ("task", "repo", "fda", "packages", "out", "receipt", "source", "overlay", "context-overlay", "source-overlay", "weights"):
        run.add_argument("--" + name, type=Path, required=name in ("task", "fda", "packages", "out"))
    run.add_argument("--distribution", default=DISTRIBUTION)
    run.add_argument("--arm", default="ABCD")
    run.add_argument("--commit")
    run.add_argument("--compare-modes", action="store_true")
    for name in ("source-overlay", "weights"):
        run.add_argument("--" + name + "-sha256")
    tests = sub.add_parser("test")
    for name in ("research", "fda", "out", "receipt"):
        tests.add_argument("--" + name, type=Path, required=name != "receipt")
    args = parser.parse_args()
    if args.action == "run":
        if args.commit and not args.repo:
            parser.error("--commit requires --repo")
        for asset in ("source_overlay", "weights"):
            path, digest = getattr(args, asset), getattr(args, asset + "_sha256")
            if digest and (path is None or not re.fullmatch("[0-9a-f]{64}", digest)):
                parser.error(f"{asset}: a lowercase SHA-256 requires the corresponding asset path")
            if args.commit and path and not digest:
                parser.error(f"{asset}: a committed replay requires an independent SHA-256 pin")
        run_isolation(args)
    else:
        run_tests(args)


if __name__ == "__main__":
    main()
