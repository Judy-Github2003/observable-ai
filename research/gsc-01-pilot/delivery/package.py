"""Verify, package, unpack, and replay the GSC-01-PILOT / FDA-04A delivery ZIP.

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: produce an ASCII-only, deterministically verifiable result ZIP
(GSC_01_PILOT_FDA_04A_RESULT_2026-12-03.zip) with MANIFEST.json, SHA256SUMS.txt,
CRC & member SHA-256 checks, credential/host-path scan, frozen baseline chain
receipt, and clean-extraction unittest + portable smoke + sealed re-grade replay.
"""
from argparse import ArgumentParser
from gzip import decompress
from hashlib import sha256
from pathlib import Path, PurePosixPath
from shutil import which
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import json
import os
import re
import subprocess
import sys

SOURCE = "research/gsc-01-pilot/"
BASE = "fe99036110945e150d67592b9d83836cbd6248ea"
BASE_ZIP_NAME = "SSE_02_LEX_GRAM_01_RESULT_2026-12-03.zip"
BASE_ZIP_SHA256 = "dff0b467fb73520dd1b0260323022cc260d85f257032605660eceef3554b3da0"

REQUIRED = frozenset((
    "PREREGISTRATION.md",
    "INTERFACES.md",
    "FDA04A_REPORT.md",
    "PILOT_REPORT.md",
    "RESUME.md",
    "gsc01/adapter.py",
    "gsc01/constructor.py",
    "gsc01/validator.py",
    "gsc01/compatibility.py",
    "gsc01/polarity.py",
    "gsc01/rules.py",
    "gsc01/runtime.py",
    "fda04a/ledger.py",
    "fda04a/diagnose.py",
    "fda04a/injection.py",
    "fda04a/interventions.py",
    "tools/predict.py",
    "tools/grade.py",
    "tools/run_fda04a.py",
    "tools/smoke_history.py",
    "tests/test_gsc01_and_fda04a.py",
    "delivery/package.py",
))

EXTRA_NAMES = frozenset((
    "sealed.inputs.jsonl",
    "sealed.reference.jsonl",
    "SEALED_FREEZE.json",
    "SEALED_PREDICATE_HASHES.json",
    "AUTHORING_LOG.md",
    "sealed.A-L0.jsonl.gz",
    "sealed.A-L5.jsonl.gz",
    "sealed.A-GSC.jsonl.gz",
    "sealed.A-GSC-FREE.jsonl.gz",
    "sealed.C-GSC.jsonl.gz",
    "sealed.B-GSC-smoke20.jsonl.gz",
    "sealed.A-L0.jsonl.receipt.json",
    "sealed.A-L5.jsonl.receipt.json",
    "sealed.A-GSC.jsonl.receipt.json",
    "sealed.A-GSC-FREE.jsonl.receipt.json",
    "sealed.C-GSC.jsonl.receipt.json",
    "sealed.B-GSC-smoke20.jsonl.receipt.json",
    "sealed.A-L0.grade.json",
    "sealed.A-L5.grade.json",
    "sealed.A-GSC.grade.json",
    "sealed.A-GSC.vs-L5.grade.json",
    "sealed.A-GSC-FREE.grade.json",
    "sealed.C-GSC.grade.json",
    "sealed.A-L0.grade.cases.jsonl.gz",
    "sealed.A-L5.grade.cases.jsonl.gz",
    "sealed.A-GSC.grade.cases.jsonl.gz",
    "sealed.C-GSC.grade.cases.jsonl.gz",
    "FDA04A_TRIALS.jsonl.gz",
    "FDA04A_FULL_RECEIPTS.json",
    "HISTORICAL_SPOT_CHECK.json",
))

CREDENTIAL = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    rb"AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{20,}|"
    rb"\"?(?:authorization|api[_-]?key|access[_-]?token)\"?\s*[:=]\s*\"?[A-Za-z0-9_-]{32,})",
    re.IGNORECASE,
)
MACHINE_PATH = re.compile(r"(?:[a-z]:[/\\]+(?:Users[/\\]+|\u81ea\u7814\u903b\u8f91\u6a21\u578b[/\\]+)|/(?:home|mnt/c)/[^/\s]+/)", re.I)
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:[.]|$)", re.I)

REPLAY_GUARD = """
import runpy, sys
def prohibit_socket(event, args):
    if event.startswith("socket."):
        raise RuntimeError("Network attempt in unpacked GSC-01 replay: " + event)
sys.addaudithook(prohibit_socket)
program = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(program, run_name="__main__")
"""


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def member_path(name):
    path = PurePosixPath(name)
    if (not name.isascii() or not re.fullmatch(r"[0-9A-Za-z_./+-]+", name)
            or path.is_absolute() or path.as_posix() != name or not path.parts
            or any(part.startswith(".") or part.endswith(".") or RESERVED.search(part)
                   or part.lower() in {"private", "raw", "__pycache__"} for part in path.parts)):
        raise ValueError("unsafe ZIP member: " + name)
    return path


def scan_public(name, payload, *, compression=None):
    member_path(name)
    raw = decompress(payload) if compression == "gzip" else payload
    text = raw.decode("utf-8-sig")
    if CREDENTIAL.search(raw):
        raise ValueError("credential pattern in " + name)
    if MACHINE_PATH.search(text):
        raise ValueError("host path in " + name)
    return text


def verify_zip(path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len({e.filename.casefold() for e in entries}) != len(entries) or archive.testzip():
            raise ValueError("duplicate ZIP members or corrupt CRC")
        contents = {}
        for entry in entries:
            member_path(entry.filename)
            if entry.is_dir():
                raise ValueError("archive must only contain regular files")
            contents[entry.filename] = archive.read(entry)
    member_hashes = {}
    for row in contents["SHA256SUMS.txt"].decode("ascii").splitlines():
        checksum, name = row.split("  ", 1)
        member_path(name)
        if name in member_hashes or not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise ValueError("duplicate or invalid checksum")
        member_hashes[name] = checksum
    if set(contents) != set(member_hashes) | {"SHA256SUMS.txt"}:
        raise ValueError("SHA256SUMS.txt does not match ZIP members")
    for name, checksum in member_hashes.items():
        if checksum != digest(contents[name]):
            raise ValueError("member SHA256 mismatch: " + name)
    return contents


def verify_baseline_zip(path):
    payload = Path(path).read_bytes()
    actual = digest(payload)
    if actual != BASE_ZIP_SHA256:
        raise ValueError(f"baseline ZIP SHA256 differs: {actual}")
    contents = verify_zip(path)
    return {
        "archive": BASE_ZIP_NAME,
        "sha256": actual,
        "zip_entries": len(contents),
        "verified_members": len(contents) - 1,
        "crc": "PASS",
    }


def from_commit(repo, commit):
    def git(*argv):
        return subprocess.check_output(["git", "-C", str(repo), *argv], timeout=60)

    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError("full 40-hex commit SHA required")
    git("merge-base", "--is-ancestor", BASE, commit)
    changed = set(git("diff", "--name-only", "-z", BASE, commit).decode().split("\0")) - {""}
    if any(not path.startswith(SOURCE) for path in changed):
        bad = [p for p in changed if not p.startswith(SOURCE)]
        raise ValueError(f"committed changes outside {SOURCE}: {bad}")

    def tree_files(at, selected, *, inherited=False):
        result = {}
        raw = git("ls-tree", "-r", "-z", at, selected).decode().strip("\0")
        for item in raw.split("\0") if raw else ():
            if not item:
                continue
            props, path = item.split("\t", 1)
            mode, kind, oid = props.split()
            if kind != "blob" or mode not in {"100644", "100755"}:
                raise ValueError("non-regular tree member: " + path)
            if path.endswith("/.gitattributes"):
                continue
            attr = member_path(path)
            if attr.suffix not in {".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".diff"}:
                raise ValueError("unapproved committed suffix: " + path)
            payload = git("cat-file", "blob", oid)
            if not inherited:
                scan_public(path, payload)
            result[path] = payload
        return result

    files = tree_files(commit, SOURCE)
    missing_req = sorted(SOURCE + name for name in REQUIRED if SOURCE + name not in files)
    if missing_req:
        raise ValueError(f"required files missing from commit: {missing_req}")

    # Include minimal frozen inherited read-only dependencies so clean-extraction portable replay works!
    for scope in (
        "research/sse-02-lexical/sse02/",
        "research/standard-chinese-01r/sse/",
        "research/standard-chinese-01r/evidence/SEGMENTATION_WEIGHTS.json",
        "research/standard-chinese-01/stcn/",
        "research/standard-chinese-01/parameters/segmentation.fit1.json",
    ):
        inherited_files = tree_files(BASE, scope, inherited=True)
        if not inherited_files:
            raise ValueError("missing inherited frozen dependency: " + scope)
        files.update(inherited_files)

    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def load_extras(pairs):
    files = {}
    for pair in pairs:
        name, sep, raw_path = pair.partition("=")
        if not sep or name not in EXTRA_NAMES or "evidence/" + name in files:
            raise ValueError("unexpected or duplicate extra name: " + name)
        payload = Path(raw_path).read_bytes()
        scan_public("evidence/" + name, payload, compression="gzip" if name.endswith(".gz") else None)
        files["evidence/" + name] = payload
    missing = sorted(EXTRA_NAMES - {k.removeprefix("evidence/") for k in files})
    if missing:
        raise ValueError(f"missing required evidence extras: {missing}")
    return files


def make_archive(path, content, *, commit, tree, status, baseline_receipt):
    content = dict(content)
    content["MANIFEST.json"] = encode({
        "task": "GSC-01-PILOT / FDA-04A",
        "status": status,
        "base_commit": BASE,
        "commit": commit,
        "tree": tree,
        "verified_baseline": baseline_receipt,
        "members": {k: {"sha256": digest(v), "bytes": len(v)} for k, v in sorted(content.items())},
    })
    content["SHA256SUMS.txt"] = "".join(
        f"{digest(v)}  {k}\n" for k, v in sorted(content.items())
    ).encode("ascii")
    if path.exists():
        path.unlink()
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=5) as bundle:
        for name, payload in sorted(content.items()):
            info = ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, payload)
    reopened = verify_zip(path)
    if reopened != content:
        raise ValueError("reopened archive differs from expected bytes")
    return reopened


def clean_replay(workspace, payloads):
    for name, payload in payloads.items():
        dest = workspace / member_path(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)

    project = workspace / SOURCE
    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")

    def run(*args):
        done = subprocess.run([launcher, "-B", "-X", "utf8", *map(str, args)],
                              cwd=project, env=env, capture_output=True, timeout=180)
        if done.returncode:
            raise RuntimeError("unpacked replay failed:\n" + done.stderr.decode("utf-8", "replace")[-4000:])
        return done

    # 1. Unit tests inside clean unpacked tree
    unit = run("-m", "unittest", "discover", "-s", "tests", "-v")
    m = re.search(rb"\bRan (\d+) tests?\b", unit.stderr)
    if not m or int(m.group(1)) == 0 or b"skipped=" in unit.stderr:
        raise ValueError("unpacked unit tests did not execute cleanly")

    # 2. Portable student smoke on public probes under strict socket audit hook
    portable_out = workspace / "portable.public.GSC-A.jsonl.gz"
    run("-c", REPLAY_GUARD, str(project / "tools/predict.py"),
        "--system", "gsc", "--arm", "A", "--portable", "--observe",
        "--input", str(project / "data/public_probes.jsonl"),
        "--out", str(portable_out))
    portable_receipt = json.loads(portable_out.with_suffix(".receipt.json").read_text(encoding="utf-8"))

    # 3. Independent re-grade of packaged sealed predictions inside clean unpacked tree
    ev = workspace / "evidence"
    regrade = {}
    for arm in ("A-L0", "A-L5", "A-GSC", "C-GSC"):
        out_g = workspace / f"regrade.{arm}.json"
        run(str(project / "tools/grade.py"),
            "--input", str(ev / "sealed.inputs.jsonl"),
            "--reference", str(ev / "sealed.reference.jsonl"),
            "--prediction", str(ev / f"sealed.{arm}.jsonl.gz"),
            "--out", str(out_g))
        new_g = json.loads(out_g.read_text(encoding="utf-8"))
        pkg_g = json.loads((ev / f"sealed.{arm}.grade.json").read_text(encoding="utf-8"))
        if new_g["overall"] != pkg_g["overall"] or new_g["strata"] != pkg_g["strata"]:
            raise ValueError(f"clean re-grade mismatch on {arm}")
        regrade[arm] = {
            "cases": new_g["overall"]["cases"],
            "status": new_g["pilot_target_status"],
            "top1_core_rate": new_g["overall"]["ii_top1_core_exact"]["rate"],
            "matches_packaged_grade": True,
        }

    return {
        "unittest_cases": int(m.group(1)),
        "portable_public_cases": portable_receipt["cases"],
        "portable_public_decisions": portable_receipt["decisions"],
        "portable_socket_attempts": portable_receipt["network_attempts"],
        "sealed_regrade": regrade,
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--repo", type=Path, required=True)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--baseline-zip", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--status", choices=["PASS", "PARTIAL", "FAIL"], required=True)
    cli.add_argument("--extra", action="append", default=[])
    args = cli.parse_args()

    baseline_receipt = verify_baseline_zip(args.baseline_zip)
    files, tree = from_commit(args.repo, args.commit)
    files.update(load_extras(args.extra))
    archived = make_archive(args.output, files, commit=args.commit, tree=tree,
                            status=args.status, baseline_receipt=baseline_receipt)
    zip_sha = digest(args.output.read_bytes())

    with TemporaryDirectory(prefix="gsc01-verify-") as tmp:
        replay_receipt = clean_replay(Path(tmp), archived)

    ver = {
        "archive": args.output.name,
        "bytes": args.output.stat().st_size,
        "sha256": zip_sha,
        "crc": "PASS",
        "status": args.status,
        "base_commit": BASE,
        "commit": args.commit,
        "tree": tree,
        "zip_entries": len(archived),
        "verified_members": len(archived) - 1,
        "approved_evidence_members": len(EXTRA_NAMES),
        "verified_baseline": baseline_receipt,
        "clean_extraction": replay_receipt,
    }
    args.output.with_suffix(".zip.sha256").write_text(f"{zip_sha}  {args.output.name}\n", encoding="ascii")
    args.output.with_suffix(".verification.json").write_text(
        json.dumps(ver, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(ver, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
