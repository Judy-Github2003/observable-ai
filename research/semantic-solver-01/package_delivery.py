"""Codex, 2026-12-02. Package committed SS01 scope and replay from a fresh extraction."""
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


TASK = "research/semantic-solver-01"
BASELINE = "research/semantic-conversion-02"
V2 = "research/semantic-conversion-01"
BRANCH = TASK
FILENAME = "SEMANTIC_SOLVER_01_RESULT_2026-12-02.zip"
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


def collect(repo, sync=None):
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    git(repo, "merge-base", "--is-ancestor", SCVC02_HEAD, head)
    if git(repo, "status", "--porcelain", "--", TASK).strip():
        raise ValueError("commit the entire task scope before packaging")
    if sync is not None:
        pr = sync.get("pr", {})
        if (sync.get("branch") != BRANCH or sync.get("local_sha") != head or sync.get("remote_sha") != head
                or pr.get("head_sha") != head or not pr.get("url")):
            raise ValueError("publication receipt does not describe the archived HEAD")
    files = dict(committed_files(repo, head, TASK))
    if not files or TASK + "/solver01/engine.py" not in files:
        raise ValueError("task implementation is missing from the commit")
    for name in files:
        path = PurePosixPath(name)
        if (not name.startswith(TASK + "/")
                or path.suffix not in PUBLIC_SUFFIXES and path.name not in DOTFILES):
            raise ValueError("unknown publication format in committed task scope: " + name)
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
    if sync is not None:
        files[RECEIPT] = json_bytes(sync)
        files["SYNC_RECEIPT.md"] = (
            "# GitHub publish receipt\n\n"
            f"- Branch `{BRANCH}`\n- Local and verified remote SHA `{head}`\n"
            f"- [Pull request]({sync['pr']['url']})\n"
            f"- Base SHA `{sync['pr'].get('base_sha', sync.get('base_sha', SCVC02_HEAD))}`\n"
            f"- Changed files {sync['pr'].get('changed_files', 'UNKNOWN')}\n"
            f"- Unpushed commits {sync.get('unpushed_commits', 'UNKNOWN')}\n"
        ).encode("utf-8")
    manifest = {
        "task_scope": TASK,
        "task_commit": head,
        "scvc02_commit": SCVC02_HEAD,
        "scvc02_runtime_files": len(runtime),
        "scv2_evaluator_commit": V2_HEAD,
        "scv2_evaluator_files": len(scorer),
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
    root = Path(mkdtemp(prefix="ss01-clean-replay-", dir=build)).resolve()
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
import json
import sys
from collections import Counter

events = Counter()
def audit(event, args):
    if event.startswith("socket."):
        events[event] += 1
        raise RuntimeError("network forbidden by clean replay")
sys.addaudithook(audit)

from solver01.engine import SolverEngine
from score import full

engine = SolverEngine()
case = "小王吃梨"
reference = {"predicate":"eat","roles":{"agent":"小王","theme":"梨"}}
ordinary = engine.parse(case, route="joint")
bounded = engine.parse(case, route="joint", budget=1)
assert ordinary["status"] == "RESOLVED", ordinary["status"]
assert full(reference, ordinary["graph"])
assert bounded["status"] != "RESOLVED", bounded["status"]
assert not events, events
print(json.dumps({
    "input":case,
    "resolved":ordinary["status"],
    "bounded":bounded["status"],
    "exact_reference_projection":True,
    "python_socket_events":dict(events),
    "private_asset_paths_supplied":False,
    "network_control":"Python socket audit hook",
}))
"""


def clean_replay(root):
    python = shutil.which("python") if sys.platform == "win32" else sys.executable
    if not python:
        raise ValueError("independent Python executable is absent")
    task = root / TASK
    env = os.environ.copy()
    env.update(PYTHONNOUSERSITE="1", PYTHONPATH=os.pathsep.join(
        (str(root / BASELINE), str(root / V2 / "benchmark"))))
    command = [python, "-B", "-X", "utf8"]

    def run(*args):
        return subprocess.run([*command, *args], cwd=task, env=env, check=True,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", timeout=180)

    tests = run("-m", "unittest", "discover", "-s", "tests")
    count = re.search(r"^Ran (\d+) tests?", tests.stderr, re.MULTILINE)
    if not count or not int(count[1]):
        raise ValueError("clean replay discovered no tests")
    smoke = json.loads(run("-c", SMOKE).stdout)
    cli = json.loads(run("-m", "solver01", "--route", "b", "小王吃梨").stdout)
    if cli.get("status") != "RESOLVED" or cli.get("graph", {}).get("predicate") != "eat":
        raise ValueError("unpacked CLI did not resolve the smoke case")
    return {"unit_tests_passed": int(count[1]), "smoke": smoke, "cli_status": cli["status"],
            "location": str(root)}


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
    write_archive(path, files)
    extracted, archived, entries = extract_checked(path, build)
    if manifest != archived:
        raise ValueError("the extracted manifest differs from the staged manifest")
    result = {"archive": path.name, "sha256": file_sha(path), "bytes": path.stat().st_size,
              "entries": entries, "crc": "PASS", "all_file_hashes_verified": len(archived["files_sha256"]),
              "task_commit": archived["task_commit"], "scvc02_runtime_hashes_verified":
                  archived["scvc02_runtime_files"], "clean_replay": clean_replay(extracted),
              "publication_receipt": archived["publication_receipt"]}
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
