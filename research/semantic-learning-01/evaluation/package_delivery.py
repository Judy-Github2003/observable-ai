"""Codex, 2026-12-02. Package committed SL01 scope and replay from a fresh extraction."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
from tempfile import mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


TASK = "research/semantic-learning-01"
SS02 = "research/semantic-solver-02"
SS01 = "research/semantic-solver-01"
BASELINE = "research/semantic-conversion-02"
V2 = "research/semantic-conversion-01"
BRANCH = TASK
FILENAME = "SEMANTIC_LEARNING_01_RESULT_2026-12-02.zip"
SS02_HEAD = "cdfe43a2c043197383927130290f757560634817"
SS01_HEAD = "1a855047e7f4d06665fb0da03facd849741555e1"
SCVC02_HEAD = "0dd06b1bce68ab4f7430154018fb59034387aea4"
V2_HEAD = "63500be061efce227b4b7f6aa5f997c15fba73fe"
MANIFEST = "ARCHIVE_MANIFEST.json"
RECEIPT = "PUBLISH_RECEIPT.json"
PUBLIC_SUFFIXES = frozenset({".py", ".md", ".json", ".txt", ".sha256", ".csv", ".ps1", ".sh"})
DOTFILES = frozenset({".gitignore", ".gitattributes"})
PRIVATE_COMPONENTS = frozenset({"private", "holdout", "raw", ".git", "__pycache__", "secrets", ".env"})


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(repo, *command):
    return subprocess.check_output(["git", "-C", str(repo), *command], timeout=30)


def safe_name(name):
    parts = PurePosixPath(name).parts
    return (parts and not name.startswith("/") and "\\" not in name and ":" not in name
            and all(part not in {"", ".", ".."} and not part.endswith((".", " ")) for part in name.split("/"))
            and not PRIVATE_COMPONENTS.intersection(part.lower() for part in parts))


def committed_files(repo, commit, *paths):
    for entry in git(repo, "ls-tree", "-rz", commit, "--", *paths).decode("utf-8").split("\0"):
        if not entry:
            continue
        descriptor, name = entry.split("\t", 1)
        mode, kind, blob = descriptor.split(" ")
        if mode not in {"100644", "100755"} or kind != "blob" or not safe_name(name):
            raise ValueError("archive path is not a safe, regular committed file: " + name)
        yield name, git(repo, "cat-file", "blob", blob)


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def validate_runtime(files, manifest, project, package, weight=None):
    declared = manifest.get("runtime_blob_sha256", manifest.get("files_sha256", manifest.get("files")))
    if not isinstance(declared, dict):
        raise ValueError(project + " manifest has no runtime SHA mapping")
    prefix = project + "/" + package + "/"
    observed = set()
    for filename, checksum in declared.items():
        key = filename.replace("\\", "/")
        if key.startswith(package + "/"):
            key = project + "/" + key
        elif key.startswith(project.removeprefix("research/") + "/"):
            key = "research/" + key
        if not key.startswith(prefix):
            continue
        if isinstance(checksum, dict):
            checksum = checksum.get("sha256")
        if key not in files or sha(files[key]) != checksum:
            raise ValueError(project + " runtime SHA mismatch: " + filename)
        observed.add(key)
    expected_py = {key for key in files if key.startswith(prefix) and key.endswith(".py")}
    if not expected_py or not expected_py <= observed:
        raise ValueError(project + " manifest omits committed runtime Python")
    if weight and prefix + weight not in observed:
        raise ValueError(project + " manifest omits its frozen weight file")
    return observed


def collect(repo, sync=None):
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    git(repo, "merge-base", "--is-ancestor", SS02_HEAD, head)
    if git(repo, "status", "--porcelain", "--", TASK).strip():
        raise ValueError("commit the entire task scope before packaging")
    if sync is not None:
        pr = sync.get("pr", {})
        if (sync.get("branch") != BRANCH or sync.get("local_sha") != head or sync.get("remote_sha") != head
                or pr.get("head_sha") != head or not pr.get("url")):
            raise ValueError("publication receipt does not describe the archived HEAD")
    files = dict(committed_files(repo, head, TASK))
    if not files or TASK + "/sl01/__main__.py" not in files:
        raise ValueError("task implementation is missing from the commit")
    for name in files:
        path = PurePosixPath(name)
        if (not name.startswith(TASK + "/")
                or path.suffix not in PUBLIC_SUFFIXES and path.name not in DOTFILES):
            raise ValueError("unknown publication format in committed task scope: " + name)
    ss01_freeze_path = SS01 + "/evidence/RUNTIME_FREEZE.json"
    ss01_freeze = dict(committed_files(repo, SS01_HEAD, ss01_freeze_path))[ss01_freeze_path]
    ss01_runtime = dict(committed_files(repo, SS01_HEAD, SS01 + "/solver01"))
    ss01_checks = {key.removeprefix("research/"): sha(value) for key, value in ss01_runtime.items()}
    ss01_expected = {k: v for k, v in json.loads(ss01_freeze)["runtime_blob_sha256"].items()
                     if k.startswith("semantic-solver-01/solver01/")}
    if ss01_checks != ss01_expected or len(ss01_checks) != 12:
        raise ValueError("archived SS01 source bytes differ from its frozen manifest")
    sl01_manifest = TASK + "/RELEASE_MANIFEST.json"
    if sl01_manifest not in files:
        raise ValueError("SL01 RELEASE_MANIFEST.json absent")
    sl01_hashes = validate_runtime(files, json.loads(files[sl01_manifest]), TASK, "sl01", "release_weights.json")
    ss02_manifest_path = SS02 + "/RELEASE_MANIFEST.json"
    ss02_manifest = dict(committed_files(repo, SS02_HEAD, ss02_manifest_path))[ss02_manifest_path]
    ss02_runtime = dict(committed_files(repo, SS02_HEAD, SS02 + "/solver02"))
    ss02_hashes = validate_runtime(ss02_runtime, json.loads(ss02_manifest), SS02, "solver02", "weights.json")
    if len(ss02_hashes) != 8 or set(ss02_runtime) != ss02_hashes:
        raise ValueError("archived SS02 runtime must match all eight frozen records")
    files.update(ss02_runtime)
    files[ss02_manifest_path] = ss02_manifest
    files.update(ss01_runtime)
    files[ss01_freeze_path] = ss01_freeze
    jail_paths = tuple(SS01 + "/evaluation/" + name for name in ("run_offline.py", "offline_transport.sh"))
    jail = dict(committed_files(repo, SS01_HEAD, *jail_paths))
    if jail.keys() != set(jail_paths):
        raise ValueError("the pinned WSL replay harness is absent")
    files.update(jail)
    freeze_key = BASELINE + "/evidence/RELEASE_FREEZE.json"
    freeze = dict(committed_files(repo, SCVC02_HEAD, freeze_key))[freeze_key]
    expected = json.loads(freeze)["files"]
    runtime = dict(committed_files(repo, SCVC02_HEAD, BASELINE + "/scvc02"))
    checks = {name.removeprefix(BASELINE + "/"): sha(data) for name, data in runtime.items()}
    if checks != expected:
        raise ValueError("archived SCVC02 source bytes differ from its frozen manifest")
    files.update(runtime)
    files[freeze_key] = freeze
    scorer_paths = tuple(V2 + "/benchmark/" + name for name in ("score.py", "freeze.py", "controlled.py"))
    scorer = dict(committed_files(repo, V2_HEAD, *scorer_paths))
    if scorer.keys() != set(scorer_paths):
        raise ValueError("frozen evaluator dependency is absent")
    files.update(scorer)
    history_paths = tuple(SS02 + "/evaluation/" + name for name in
                          ("metrics.py", "replay.py", "score_frozen.py", "memory_probes.py"))
    history_paths += tuple(SS02 + "/evidence/" + name for name in
                           ("LEGACY17_FROZEN_A7.json", "FINAL_old745_A7.json",
                            "R06_MEMORY_FROZEN_WEIGHTS.json", "SEALED_RESULT_AGGREGATE_FINAL.json"))
    history = dict(committed_files(repo, SS02_HEAD, *history_paths))
    if history.keys() != set(history_paths):
        raise ValueError("frozen historical evaluator or aggregate is absent")
    files.update(history)
    if sync is not None:
        files[RECEIPT] = json_bytes(sync)
        files["SYNC_RECEIPT.md"] = (
            "# GitHub publish receipt\n\n"
            f"- Branch `{BRANCH}`\n- Local and verified remote SHA `{head}`\n"
            f"- [Pull request]({sync['pr']['url']})\n"
            f"- Base SHA `{sync['pr'].get('base_sha', sync.get('base_sha', SS02_HEAD))}`\n"
            f"- Changed files {sync['pr'].get('changed_files', 'UNKNOWN')}\n"
            f"- Unpushed commits {sync.get('unpushed_commits', 'UNKNOWN')}\n"
        ).encode("utf-8")
    manifest = {
        "task_scope": TASK,
        "task_commit": head,
        "scvc02_commit": SCVC02_HEAD,
        "ss02_commit": SS02_HEAD,
        "ss02_runtime_files": len(ss02_hashes),
        "sl01_runtime_files": len(sl01_hashes),
        "ss01_commit": SS01_HEAD,
        "ss01_runtime_files": len(ss01_runtime),
        "ss01_offline_harness_files": len(jail),
        "scvc02_runtime_files": len(runtime),
        "scv2_evaluator_commit": V2_HEAD,
        "scv2_evaluator_files": len(scorer),
        "ss02_historical_evaluator_and_aggregate_files": len(history),
        "publication_receipt": "VERIFIED" if sync is not None else "NOT_SUPPLIED",
        "files_sha256": {name: sha(data) for name, data in sorted(files.items())},
    }
    files[MANIFEST] = json_bytes(manifest)
    return files, manifest


def write_archive(path, files):
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2026, 12, 2, 0, 0, 0))
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def extract_checked(archive_path, build):
    root = Path(mkdtemp(prefix="sl01-clean-replay-", dir=build)).resolve()
    if root.parent != build:
        raise ValueError("clean replay directory is outside the requested build")
    with ZipFile(archive_path) as archive:
        names = archive.namelist()
        if (len(set(names)) != len(names) or len({name.lower() for name in names}) != len(names)
                or not all(safe_name(name) for name in names)):
            raise ValueError("archive contains unsafe or duplicate names")
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC failure")
        manifest = json.loads(archive.read(MANIFEST))
        expected = manifest["files_sha256"]
        if expected.keys() != set(names) - {MANIFEST}:
            raise ValueError("archive manifest does not cover the archive entries")
        for info in archive.infolist():
            if not stat.S_ISREG(info.external_attr >> 16):
                raise ValueError("unexpected nonregular archive entry")
            archive.extract(info, root)
            target = root / info.filename
            if info.filename != MANIFEST and file_sha(target) != expected[info.filename]:
                raise ValueError("extracted file does not match SHA-256 manifest: " + info.filename)
    return root, manifest, len(names)


SMOKE = """
import runpy
import sys

def audit(event, args):
    if event.startswith("socket."):
        raise RuntimeError("network forbidden by clean package replay")
sys.addaudithook(audit)
sys.argv = ["sl01", *sys.argv[1:]]
runpy.run_module("sl01", run_name="__main__")
"""


def validate_answer(output):
    rows = [json.loads(line) for line in output.splitlines() if line.strip()]
    if len(rows) != 1:
        raise ValueError("expected one CLI record")
    result, = rows
    selected = result.get("graph") or result.get("top1") or result.get("best")
    if isinstance(selected, dict) and "graph" in selected:
        selected = selected["graph"]
    from_graph = selected or {}
    members = from_graph.get("roles", {})
    if (result.get("status") not in {"PREFERRED", "PROVEN", "RESOLVED", "AMBIGUOUS", "PARTIAL"}
            or from_graph.get("predicate") != "eat"
            or {key: descriptor.get("name") for key, descriptor in members.items()} != {"agent": "小王", "theme": "梨"}):
        raise ValueError("unpacked CLI did not understand the smoke case")
    if any((result.get("state") or {}).get(key) is not False
           for key in ("verified_world_write", "external_action")):
        raise ValueError("CLI did not record absence of verified-world side effects")
    return {"status": result["status"], "predicate": "eat",
            "roles": {"agent": "小王", "theme": "梨"}}


def clean_replay(root):
    python = shutil.which("python") if sys.platform == "win32" else sys.executable
    if not python:
        raise ValueError("independent Python executable is absent")
    task = root / TASK
    env = os.environ.copy()
    env.update(PYTHONNOUSERSITE="1", PYTHONPATH=os.pathsep.join(
        (str(root / SS02), str(root / SS01), str(root / BASELINE), str(root / V2 / "benchmark"))))
    command = [python, "-B", "-X", "utf8"]

    def run(*args):
        return subprocess.run([*command, *args], cwd=task, env=env, check=True,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", timeout=180)

    tests = run("-m", "unittest", "discover", "-s", "tests")
    count = re.search(r"^Ran (\d+) tests?", tests.stderr, re.MULTILINE)
    if not count or not int(count[1]):
        raise ValueError("clean replay discovered no tests")
    arguments = ("--checkpoint", str(task / "sl01/release_weights.json"), "--knowledge", "--route", "b")
    audited = run("-c", SMOKE, *arguments, "小王吃梨")
    smoke = validate_answer(audited.stdout)
    cli = validate_answer(run("-m", "sl01", *arguments, "小王吃梨").stdout)
    if smoke != cli:
        raise ValueError("audit mode changed the CLI interpretation")
    smoke["network_control"] = "Python socket audit hook, no private source paths supplied"
    smoke["python_socket_events"] = {}
    smoke["exact_reference_projection"] = True
    dialogue = run("-c", SMOKE, *arguments,
                   "小红把苹果放进盒子。", "盒子在教室。", "苹果在哪里？")
    turns = [json.loads(line) for line in dialogue.stdout.splitlines() if line.strip()]
    if len(turns) != 3:
        raise ValueError("fresh package dialogue did not produce three result records")
    answer = turns[-1].get("answer")
    if any((turn.get("state") or {}).get(flag) is not False for turn in turns
           for flag in ("verified_world_write", "external_action")):
        raise ValueError("unexpected verified-world side effect in dialogue smoke")
    if not isinstance(answer, str) or "教室" not in answer:
        raise ValueError("fresh package did not recover the three-turn classroom answer")
    dialogue_report = {"turns": len(turns), "query_status": turns[-1].get("status"),
                       "answer": answer, "expected_room_found": isinstance(answer, str) and "教室" in answer}
    return {"unit_tests_passed": int(count[1]), "smoke": smoke, "cli_status": cli["status"],
            "dialogue_smoke": dialogue_report, "location": str(root)}


def pack(repo, build, sync_path=None):
    repo, build = repo.resolve(strict=True), build.resolve(strict=True)
    if not build.is_dir():
        raise ValueError("build destination is not a directory")
    sync = json.loads(sync_path.read_text(encoding="utf-8-sig")) if sync_path else None
    files, manifest = collect(repo, sync)
    path = build / FILENAME
    checksum = path.with_suffix(".zip.sha256")
    verification = path.with_suffix(".verification.json")
    if any(item.exists() for item in (path, checksum, verification)):
        raise FileExistsError("preserve existing result and use a fresh destination for a replay")
    pending = Path(mkdtemp(prefix="sl01-archive-pending-",dir=build)) / FILENAME
    write_archive(pending, files)
    extracted, archived, entries = extract_checked(pending, build)
    if manifest != archived:
        raise ValueError("the extracted manifest differs from the staged manifest")
    result = {"archive": path.name, "sha256": file_sha(pending), "bytes": pending.stat().st_size,
              "entries": entries, "crc": "PASS", "all_file_hashes_verified": len(archived["files_sha256"]),
              "task_commit": archived["task_commit"], "scvc02_runtime_hashes_verified":
                  archived["scvc02_runtime_files"], "ss01_runtime_hashes_verified": archived["ss01_runtime_files"],
              "ss02_runtime_hashes_verified": archived["ss02_runtime_files"],
              "sl01_runtime_hashes_verified": archived["sl01_runtime_files"],
              "clean_replay": clean_replay(extracted),
              "publication_receipt": archived["publication_receipt"]}
    pending.rename(path)
    with checksum.open("x", encoding="ascii") as stream:
        stream.write(f"{result['sha256']}  {path.name}\n")
    with verification.open("xb") as stream:
        stream.write(json_bytes(result))
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--sync", type=Path)
    args = parser.parse_args()
    try:
        print(json_bytes(pack(args.repo, args.build, args.sync)).decode("utf-8"), end="")
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
