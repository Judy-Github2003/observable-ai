"""Codex, 2026-12-02. Archive the FDA-02 commit and verify a fresh extraction."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path, PurePosixPath
from shutil import which
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile
import json
import os
import re
import subprocess
import sys


PREFIX = "research/failure-diagnosis-02/"
BASE = "29045a17034cee7a6878996fe74e2bef7b2b650e"
BASE_ZIP = "SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip"
BASE_ZIP_SHA = "ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e"
JSONL = {"contracts/public_probes.jsonl", "evidence/CROSS_DOMAIN_TRACES.jsonl",
         "evidence/CAUSAL_RECEIPTS.jsonl"}
ARTIFACTS = {"README.md", "RESUME.md", "evidence/BASELINE_RECEIPT.json", "evidence/PATH_INVENTORY.csv",
             "evidence/COVERAGE_MATRIX.json", "evidence/FAILURE_CENSUS.json", "evidence/CAUSAL_RECEIPTS.jsonl",
             "evidence/CAPABILITY_MATRIX.csv", "evidence/LEARNABILITY_FUNNEL.json",
             "evidence/MODE_EQUIVALENCE.json", "evidence/PERFORMANCE.json", "evidence/OFFLINE_RUNTIME.json",
             "evidence/TEST_RESULTS.txt", "evidence/PRIVATE_EVIDENCE_INDEX.json", "evidence/ROUND_LEDGER.json",
             "fda2/__main__.py", "contracts/provenance.schema.json"}
REQUIRED_REPORTS = {"ARCHITECTURE_AND_CALL_GRAPH", "COVERAGE_AND_GAPS", "FAILURE_CENSUS",
                    "CAUSAL_INTERVENTIONS", "CAPABILITY_L0_L7", "LEARNABILITY_AND_TEACHER_FORCING",
                    "REFERENCE_AND_DIFFICULTY", "PERFORMANCE_AND_ISOLATION", "NEXT_RESEARCH_PRIORITY"}
PRIVATE_BYTES = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    rb"sl02-sealed-[gdc][0-9]{3}|SCV2:[a-f0-9]{24}|FDA02-D[0-7]-[0-9]{4})"
)


def checksum(value):
    return sha256(value).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def path_ok(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or not path.parts or
            any(part.casefold() in {"..", ".", "private", "raw", ".git", "__pycache__"} for part in path.parts)
            or re.search(r"[\\:<>|?*\x00-\x1f]", name)):
        raise ValueError("unsafe path: " + name)
    return path


def public(name, content):
    path = path_ok(name)
    if path.suffix.lower() not in {".py", ".txt", ".json", ".md", ".csv"} and name not in JSONL:
        raise ValueError("unexpected public file: " + name)
    if path.stem.casefold() in {"authoring_source", "inputs", "answers", "predictions", "labels", "references", "gold"}:
        raise ValueError("unexpected item-level payload: " + name)
    if PRIVATE_BYTES.search(content):
        raise ValueError("private identifier or credential pattern in " + name)
    content.decode("utf-8")


def verify_zip(zip_file):
    with ZipFile(zip_file) as bundle:
        names = bundle.namelist()
        if len({name.casefold() for name in names}) != len(names) or bundle.testzip():
            raise ValueError("duplicate paths or ZIP CRC mismatch")
        files = {name: bundle.read(name) for name in names}
    expected = {}
    for line in files["SHA256SUMS.txt"].decode().splitlines():
        value, name = line.split("  ", 1)
        path_ok(name)
        if name in expected:
            raise ValueError("duplicate sums member")
        expected[name] = value
    if set(files) != set(expected) | {"SHA256SUMS.txt"}:
        raise ValueError("archive list differs")
    for name, sha in expected.items():
        if checksum(files[name]) != sha:
            raise ValueError("ZIP member SHA mismatch: " + name)
    return files


def git_files(repo, commit):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], timeout=45)
    if git("rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError("archive requires full commit SHA")
    for name in git("diff", "--name-only", "-z", BASE, commit).decode().strip("\0").split("\0"):
        if not name.startswith(PREFIX):
            raise ValueError("unexpected change outside FDA-02: " + name)
    files = {}
    for row in git("ls-tree", "-r", "-z", commit, PREFIX).decode().strip("\0").split("\0"):
        owners, path = row.split("\t", 1)
        perms, kind, blob = owners.split()
        if kind != "blob" or perms not in {"100644", "100755"} or not path.startswith(PREFIX):
            raise ValueError("archive refuses non-regular Git member")
        name = path.removeprefix(PREFIX)
        files[name] = git("cat-file", "blob", blob)
        public(name, files[name])
    missing = (ARTIFACTS | {f"reports/{name}.md" for name in REQUIRED_REPORTS}) - files.keys()
    if missing:
        raise ValueError("required artifacts are missing: " + ", ".join(sorted(missing)))
    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def clean_replay(files, outside):
    # Embedded Windows Python may report its installation directory as sys.executable.
    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    if launcher is None:
        raise RuntimeError("no usable Python launcher for the separate clean process")
    with TemporaryDirectory(prefix="fda02-replay-", dir=outside) as handle:
        directory = Path(handle)
        for name, payload in files.items():
            path = directory / path_ok(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        baseline = directory / "baseline"
        reference = verify_zip(baseline / BASE_ZIP)
        for name, value in reference.items():
            path = baseline / path_ok(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)

        def run(*cmd):
            result = subprocess.run([launcher, "-B", "-X", "utf8", *map(str, cmd)], cwd=directory, env=env,
                                    capture_output=True, timeout=180, check=False)
            if result.returncode:
                raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[-5000:])
            return result.stdout, result.stderr

        _, unit = run("-m", "unittest", "discover", "-s", "tests", "-v")
        match = re.search(rb"Ran (\d+) tests?", unit)
        if not match or b"skipped=" in unit:
            raise ValueError("clean extraction omitted tests")
        trace_result, _ = run("-m", "fda2", "trace-check", "evidence/CROSS_DOMAIN_TRACES.jsonl",
                              "--schema", "contracts/provenance.schema.json")
        examples = {}
        for domain in ("HORN", "INVENTORY"):
            output, _ = run("-m", "fda2", "replay", f"evidence/CROSS_DOMAIN_REPLAY_{domain}.json",
                            "--fda", baseline / "fda-base")
            examples[domain] = json.loads(output)["equal"]
        if not all(examples.values()):
            raise ValueError("clean cross-domain replay differed")
        file = directory / "public-run.jsonl"
        file.write_bytes(encode({"id": "fresh-public-replay", "turns": ["地图在盒子里。", "盒子在教室。", "地图在哪里？"]}).replace(
            b"\n", b"") + b"\n")
        app = baseline / "sl02-task"
        output, _ = run("tools/semantic_replay.py", "--fda", baseline / "fda-base", "--sl02-app", app,
                        "--release-manifest", app / "RELEASE_MANIFEST.json", "--weights",
                        app / "sl02/release_weights.json", "--inputs", file, "--out", "observed", "--paired")
        session = json.loads(output)
        if session["state"] != "OK" or session["mode_differences"] or session["turns"] != 3:
            raise ValueError("clean semantic trace differed across modes")
        return {"tests": int(match.group(1)), "test_log_sha256": checksum(unit),
                "graph_check": json.loads(trace_result), "cross_domain_replayed": examples,
                "actual_semantic_turns_each_mode": session["turns"], "semantic_mode_differences": 0}


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("repo", "baseline", "receipt", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    files, tree = git_files(args.repo, args.commit)
    data = args.baseline.read_bytes()
    if checksum(data) != BASE_ZIP_SHA:
        raise ValueError("incorrect baseline ZIP bytes")
    verify_zip(args.baseline)
    files["baseline/" + BASE_ZIP] = data
    sync = args.receipt.read_bytes()
    public("evidence/SYNC_RECEIPT.md", sync)
    files["evidence/SYNC_RECEIPT.md"] = sync
    files["MANIFEST.json"] = encode({
        "task": "FDA-02", "status": "PARTIAL", "commit": args.commit, "tree": tree, "base_commit": BASE,
        "members": {key: {"sha256": checksum(value), "bytes": len(value)} for key, value in sorted(files.items())},
    })
    files["SHA256SUMS.txt"] = "".join(f"{checksum(value)}  {key}\n" for key, value in sorted(files.items())).encode()
    with TemporaryDirectory(prefix="fda02-package-", dir=out.parent) as scratch:
        staged = Path(scratch) / out.name
        with ZipFile(staged, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
            for name, value in sorted(files.items()):
                archive.writestr(name, value)
        checked = verify_zip(staged)
        result = clean_replay(checked, out.parent)
        archive_data = staged.read_bytes()
        with out.open("xb") as store:
            store.write(archive_data)
    sha = checksum(out.read_bytes())
    if sha != checksum(archive_data):
        raise ValueError("final file differs from tested archive")
    receipt = {"archive": out.name, "crc": "PASS", "verified_members": len(files) - 1,
               "bytes": out.stat().st_size, "sha256": sha, "commit": args.commit, "clean_extraction": result}
    out.with_suffix(".zip.sha256").write_text(f"{sha}  {out.name}\n", encoding="ascii")
    out.with_suffix(".verification.json").write_bytes(encode(receipt))
    print(encode(receipt).decode(), end="")


if __name__ == "__main__":
    main()
