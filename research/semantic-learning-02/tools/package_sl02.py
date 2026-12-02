"""Codex, 2026-12-02. Package committed SL02 code and verify a fresh extraction."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import re
from shutil import copyfileobj, which
import subprocess
from tempfile import mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


BASE = "bcbac8388698be671bc51d8afce1939fbc3afba6"
FDA_ZIP_SHA256 = "4c4776b7189540aad8e96d287524b527fd0b6ebcd81a1dbce54ace8183df3282"
CONTROLLED = "research/semantic-conversion-01/benchmark/controlled.py"
CONTROLLED_SHA256 = "6716338a1d4ea51f0d74bcc93945ceb138439f53cf49d102217e368a60dcc5f8"
PREFIX = "research/semantic-learning-02/"
TASK_DIR = "sl02-task"
FDA_DIR = "fda-base"
WEIGHTS = f"{TASK_DIR}/sl02/release_weights.json"
ALLOWED_EXTENSIONS = {".py", ".json", ".md", ".txt", ".csv", ".ps1"}
PUBLIC_LINE_SETS = {"fda-base/fda-task/examples/public_requests.jsonl"}
PRIVATE_DATA_NAMES = {
    "inputs", "references", "gold", "labels", "predictions", "case_outputs",
    "sealed_results_private", "reviewed_mappings",
}
WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
PUBLIC_RECEIPTS = {
    "BASELINE_RECEIPT.json", "FINAL_ASSET_CHECK.json", "FINAL_GOVERNANCE.json",
    "FDA_CENSUS.json", "INHERITED_TESTS.json", "INTEGRATION_TESTS.txt",
    "INTERVENTIONS.json", "KVA_REPORT.json", "NATIVE_FUNNEL.json",
    "OFFLINE_RUNTIME.json", "PREFLIGHT.txt", "PUBLISH_RECEIPT.json",
    "REFERENCE_TESTS.txt", "RELEASE_MANIFEST.json", "ROUND_LEDGER.json",
    "SEALED_REVIEW.json", "SL02_FULL_SUITE.txt", "SYNC_RECEIPT.md",
}
HEX_256 = re.compile(r"[0-9a-f]{64}")
HEX_GIT = re.compile(r"[0-9a-f]{40}")
TOKEN = re.compile(
    rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"AKIA[0-9A-Z]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{30,})\b|"
    rb"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"
)


def digest(data):
    return sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=45)


def safe_name(name):
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or path.as_posix() != name
        or re.search(r"[\\:\x00-\x1f\x7f]", name)
        or path.name.endswith((".", " "))
        or any(
            part.casefold() in {"private", "raw", "__pycache__", ".git", ".", ".."}
            or part.endswith((".", " "))
            or WINDOWS_DEVICE.match(part)
            for part in path.parts
        )
    ):
        raise ValueError(f"Unsafe public archive path: {name}")
    return path


def check_public(name, data):
    path = safe_name(name)
    if path.suffix.lower() not in ALLOWED_EXTENSIONS and name not in PUBLIC_LINE_SETS:
        raise ValueError(f"Unexpected public archive file type: {name}")
    if path.suffix in {".csv", ".json", ".txt"} and path.stem.casefold() in PRIVATE_DATA_NAMES:
        raise ValueError(f"Unexpected item-level data member: {name}")
    if TOKEN.search(data):
        raise ValueError(f"Credential pattern in archive member: {name}")
    data.decode("utf-8")


def sum_records(data):
    records = {}
    for line in data.decode("utf-8").splitlines():
        expected, sep, name = line.partition("  ")
        if not sep or HEX_256.fullmatch(expected) is None or name in records:
            raise ValueError("Malformed or duplicate SHA-256 record")
        safe_name(name)
        records[name] = expected
    return records


def verified_archive_files(archive, source):
    if archive.testzip() is not None:
        raise ValueError(f"Archive CRC failed: {source}")
    names = archive.namelist()
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError(f"Duplicate archive member: {source}")
    for name in names:
        safe_name(name)
        mode = archive.getinfo(name).external_attr >> 16
        if mode & 0o170000 not in {0, 0o100000}:
            raise ValueError(f"Nonregular archive member: {name}")
    members = sum_records(archive.read("SHA256SUMS.txt"))
    if set(members) != set(names) - {"SHA256SUMS.txt"}:
        raise ValueError(f"Archive member inventory differs: {source}")
    files = {name: archive.read(name) for name in names}
    for name, expected in members.items():
        if digest(files[name]) != expected:
            raise ValueError(f"Archive member SHA differs: {name}")
    return files, len(members)


def fda_files(archive_path, repo):
    if digest(archive_path.read_bytes()) != FDA_ZIP_SHA256:
        raise ValueError("FDA input archive differs from the frozen result")
    with ZipFile(archive_path) as archive:
        original, count = verified_archive_files(archive, "frozen FDA archive")
    supplement = git(repo, "show", f"{BASE}:{CONTROLLED}")
    if digest(supplement) != CONTROLLED_SHA256:
        raise ValueError("Original benchmark dependency differs from the Git pin")
    original[f"frozen/{CONTROLLED}"] = supplement
    return {f"{FDA_DIR}/{name}": data for name, data in original.items()}, count


def committed_files(repo, commit):
    if HEX_GIT.fullmatch(commit) is None:
        raise ValueError("--commit must be a full Git commit SHA")
    if git(repo, "rev-parse", f"{commit}^{{commit}}").decode().strip() != commit:
        raise ValueError("--commit must identify a commit object")
    git(repo, "merge-base", "--is-ancestor", BASE, commit)
    changed = git(repo, "diff", "--name-only", "-z", BASE, commit).decode().split("\0")
    if any(name and not name.startswith(PREFIX) for name in changed):
        raise ValueError("The selected commit changes files outside the SL02 task")
    listing = git(repo, "ls-tree", "-r", "-z", commit, "--", PREFIX)
    files = {}
    for entry in listing.rstrip(b"\0").split(b"\0"):
        descriptor, path = entry.decode().split("\t", 1)
        mode, kind, blob = descriptor.split()
        if kind != "blob" or mode not in {"100644", "100755"} or not path.startswith(PREFIX):
            raise ValueError(f"Unexpected Git task entry: {path}")
        name = f"{TASK_DIR}/{path[len(PREFIX):]}"
        data = git(repo, "cat-file", "blob", blob)
        check_public(name, data)
        files[name] = data
    required = {
        WEIGHTS, f"{TASK_DIR}/sl02/__main__.py", f"{TASK_DIR}/README.md", f"{TASK_DIR}/RESUME.md",
    }
    if not required <= files.keys():
        raise ValueError(f"Selected commit lacks release files: {sorted(required - files.keys())}")
    params = json.loads(files[WEIGHTS])
    for name in ("event_weights", "root_weights", "role_weights"):
        table = params.get(name, {})
        if not isinstance(table, dict) or not all(
            isinstance(value, (int, float)) and isfinite(value) for value in table.values()
        ):
            raise ValueError(f"Invalid release weight table: {name}")
    return files


def public_receipts(paths):
    files = {}
    for path in paths:
        if path.name not in PUBLIC_RECEIPTS or path.is_symlink():
            raise ValueError(f"Receipt is not a recognized public output: {path.name}")
        if any(part.casefold() in {"private", "raw"} for part in path.resolve().parts):
            raise ValueError(f"Receipt must be copied to a public staging path: {path.name}")
        name = f"receipts/{path.name}"
        if name in files:
            raise ValueError(f"Duplicate receipt: {path.name}")
        files[name] = path.read_bytes()
    return files


def archive_inputs(repo, commit, archive_path, receipt_paths):
    files, count = fda_files(archive_path, repo)
    files.update(committed_files(repo, commit))
    files.update(public_receipts(receipt_paths))
    files["README.md"] = (
        "# SEMANTIC-LEARNING-02 交付归档\n\n"
        "[研究报告与使用入口](sl02-task/README.md) · [复跑与恢复](RESUME.md)\n\n"
        "FDA 冻结基线在 `fda-base/`，SL02 提交源码及权重在 `sl02-task/`。"
        "清单记载成员散列、提交和 FDA 依赖。\n"
    ).encode()
    files["RESUME.md"] = (
        "# 新目录复跑\n\n"
        "在解压目录运行以下 PowerShell 命令。完整的私有资产复跑入口见 "
        "[SL02 复跑说明](sl02-task/RESUME.md)。\n\n"
        "```powershell\n"
        "Set-Location ./sl02-task\n"
        "$env:SL02_FDA_EXTRACT = (Resolve-Path ../fda-base).Path\n"
        "python -B -X utf8 -m unittest discover -s tests -v\n"
        "python -B -X utf8 -m sl02 --fda ../fda-base --weights sl02/release_weights.json --arm ABCD --session "
        "'小红把苹果放进盒子。' '盒子在教室。' '我刚才说错了，盒子其实在办公室。' '苹果在哪里？'\n"
        "```\n"
    ).encode()
    for name, data in files.items():
        check_public(name, data)
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError("Case-insensitive archive paths collide")
    manifest = {
        "task": "SEMANTIC-LEARNING-02",
        "research_commit": commit,
        "git_tree": git(repo, "rev-parse", f"{commit}^{{tree}}").decode().strip(),
        "pr14_base_commit": BASE,
        "fda_result_archive_sha256": FDA_ZIP_SHA256,
        "fda_verified_input_members": count,
        "original_benchmark_dependency_sha256": CONTROLLED_SHA256,
        "release_weights_sha256": digest(files[WEIGHTS]),
        "bundle_scope": "committed public research sources and summaries, frozen FDA, public receipts",
        "members": [
            {"path": name, "sha256": digest(data), "bytes": len(data)}
            for name, data in sorted(files.items())
        ],
    }
    files["MANIFEST.json"] = json_bytes(manifest)
    files["SHA256SUMS.txt"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    return files, manifest


def smoke(unpacked, logs):
    launcher = which("python") or which("python3")
    if launcher is None:
        raise RuntimeError("Python launcher not found")
    fda = unpacked / FDA_DIR
    task = unpacked / TASK_DIR
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "SL02_FDA_EXTRACT": str(fda),
        "FDA_RUNTIME_RESEARCH": str(fda / "frozen/research"),
        "FDA_RUNTIME_CHECKPOINT": str(fda / "frozen/checkpoint.json"),
    }
    env.pop("PYTHONPATH", None)

    def execute(label, cwd, args):
        result = subprocess.run(
            [launcher, "-B", "-X", "utf8", *args], cwd=cwd, env=env,
            capture_output=True, encoding="utf-8", timeout=90,
        )
        raw = (result.stdout + "\n" + result.stderr).encode()
        (logs / f"{label}.log").write_bytes(raw)
        if result.returncode:
            raise RuntimeError(f"Fresh extraction check failed: {label} ({result.returncode})")
        return result, {"exit": result.returncode, "log_sha256": digest(raw)}

    receipts = {}
    for label, cwd in (("sl02_tests", task), ("fda_tests", fda / "fda-task")):
        result, info = execute(label, cwd, ["-m", "unittest", "discover", "-s", "tests", "-v"])
        log = result.stdout + result.stderr
        count = re.search(r"Ran (\d+) tests?", log)
        if count is None or int(count.group(1)) == 0 or "skipped=" in log:
            raise RuntimeError(f"Fresh extraction omitted tests: {label}")
        receipts[label] = {**info, "passed": int(count.group(1))}

    turns = (
        "小红把苹果放进盒子。", "盒子在教室。", "我刚才说错了，盒子其实在办公室。",
        "苹果在哪里？", "尚未证实钢笔在办公室。", "钢笔在哪里？",
    )
    for mode in ("off", "counters", "full"):
        label = f"cli_{mode}"
        result, info = execute(
            label, task,
            ["-m", "sl02", "--fda", str(fda), "--weights", str(unpacked / WEIGHTS),
             "--arm", "ABCD", "--route", "b", "--observation", mode, "--session", *turns],
        )
        output = json.loads(result.stdout)
        views = output["results"]
        if len(views) != len(turns) or any(
            output[field] for field in ("socket_attempts", "verified_world_writes", "external_actions")
        ):
            raise RuntimeError(f"Fresh extraction runtime accounting failed: {label}")
        answer = views[3]["answer"] or ""
        if "办公室" not in answer or "教室" in answer or views[-1]["answer"] is not None:
            raise RuntimeError(f"Fresh extraction commitment control failed: {label}")
        if mode == "off":
            off = views
        elif views != off:
            raise RuntimeError(f"Fresh extraction observation changed functional output: {label}")
        receipts[label] = {
            **info, "verified_turns": len(views), "correction_and_negation": "pass",
            "functional_sha256": digest(json_bytes(views)), "socket_attempts": 0,
            "verified_world_writes": 0, "external_actions": 0,
        }
    return receipts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--fda-archive", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--receipt", action="append", type=Path, default=[])
    args = parser.parse_args()
    out = args.out.resolve()
    if out.suffix.lower() != ".zip":
        raise ValueError("--out must end in .zip")
    outputs = (out, out.with_suffix(".zip.sha256"), out.with_suffix(".verification.json"))
    if any(path.exists() for path in outputs):
        raise FileExistsError("Archive or verification sidecar already exists")
    files, manifest = archive_inputs(args.repo, args.commit, args.fda_archive, args.receipt)
    stage = Path(mkdtemp(prefix="sl02-clean-replay-", dir=out.parent))
    draft = stage / out.name
    with ZipFile(draft, "x", ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(files.items()):
            member = ZipInfo(name, date_time=(2026, 12, 2, 0, 0, 0))
            member.external_attr = 0o100644 << 16
            archive.writestr(member, data, ZIP_DEFLATED, compresslevel=6)
    unpacked = stage / "unpacked"
    with ZipFile(draft) as archive:
        checked, count = verified_archive_files(archive, "SL02 delivery")
        if checked != files:
            raise ValueError("SL02 archive differs from the validated inputs")
        archive.extractall(unpacked)
    sum_file = unpacked / "SHA256SUMS.txt"
    for name, expected in sum_records(sum_file.read_bytes()).items():
        if digest((unpacked / name).read_bytes()) != expected:
            raise ValueError(f"Unpacked member SHA differs: {name}")
    tests = smoke(unpacked, stage)
    signature = digest(draft.read_bytes())
    verification = {
        "archive": out.name, "sha256": signature, "bytes": draft.stat().st_size,
        "crc": "pass", "verified_members": count, "zip_entries": len(files),
        "commit": args.commit, "release_weights_sha256": manifest["release_weights_sha256"],
        "clean_extraction_checks": tests, "privacy_allowlist": "pass",
        "verification_directory": stage.name, "validation_utc": datetime.now(timezone.utc).isoformat(),
    }
    with draft.open("rb") as source, out.open("xb") as target:
        copyfileobj(source, target)
    if digest(out.read_bytes()) != signature:
        raise ValueError("Final archive copy differs from the tested ZIP")
    with outputs[1].open("x", encoding="utf-8", newline="\n") as fp:
        fp.write(f"{signature}  {out.name}\n")
    with outputs[2].open("xb") as fp:
        fp.write(json_bytes(verification))
    print(json_bytes(verification).decode(), end="")


if __name__ == "__main__":
    main()
