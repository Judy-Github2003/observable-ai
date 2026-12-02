"""Codex, 2026-12-02. Bind the public FDA-REPAIR-01 archive to exact committed Git blobs."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from shutil import which
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile
import json
import os
import re
import subprocess
import sys


PREFIX = "research/fda-repair-01/"
BASE = "28ee12919a0ae939d414ebbc258871302eb8a8b2"
BASE_ZIP = "FDA_03_RESULT_2026-12-02.zip"
BASE_ZIP_SHA = "af0b9ef3f434c6bbcfb896dce1e775b4c73ee52cf00172b768d9a5c94e7173cf"
PARENT_ZIP = "FDA_02_RESULT_2026-12-02.zip"
PARENT_ZIP_SHA = "4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd"
SL02_ZIP = "SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip"
SL02_ZIP_SHA = "ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e"
REPORTS = {"README", "EVALUATION_REPORT", "T1_REPAIR", "T2_REPAIR", "CAUSAL_REPAIR_REPORT",
           "TRAINABILITY_REPORT", "REGRESSION_REPORT", "RESUME"}
REQUIRED = {name + ".md" for name in REPORTS} | {
    "PRE_REGISTRATION.json", "ARM_INDEPENDENCE.json", "BASELINE_RECEIPT.json",
    "PATCH_LEDGER.jsonl", "TEACHER_COST.csv", "PAIRED_METRICS.csv", "REFERENCE_CUSTODY.json",
    "evidence/PATCH_FREEZE.json", "evidence/OFFLINE_CANDIDATE.json",
}
PUBLIC_LINE_RECORDS = {"PATCH_LEDGER.jsonl"}
PROTECTED = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    rb"sl02-sealed-[gdc][0-9]{3}|SCV2:[a-f0-9]{24}|FDA02-D[0-7]-[0-9]{4})"
)
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:[.]|$)", re.I)


def checksum(value):
    return sha256(value).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf8")


def path_ok(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or not path.parts
            or any(part.casefold() in {"..", ".", "private", "raw", ".git", "__pycache__"}
                   or part.endswith((" ", ".")) or RESERVED.search(part) for part in path.parts)
            or re.search(r"[\\:<>|?*\x00-\x1f]", name)):
        raise ValueError("unsafe archive name: " + name)
    return path


def public(name, content):
    path = path_ok(name)
    if path.suffix.lower() not in {".py", ".txt", ".json", ".md", ".csv", ".diff"} and name not in PUBLIC_LINE_RECORDS:
        raise ValueError("unexpected public file: " + name)
    if path.stem.casefold() in {"authoring_source", "inputs", "answers", "predictions", "labels", "references", "gold"}:
        raise ValueError("unexpected item-level payload: " + name)
    text = content.decode("utf-8-sig")
    if PROTECTED.search(content) or re.search(r"[A-Za-z]:[/\\](?:Users[/\\]|自研逻辑模型[/\\])", text):
        raise ValueError("private identifier, machine path or credential pattern in " + name)
    if name in PUBLIC_LINE_RECORDS:
        for line in text.splitlines():
            row = json.loads(line)
            if row.get("task") not in {"T1", "T2"} or "research_code_sha256" not in row:
                raise ValueError("patch ledger row is outside the public contract")


def verify_zip(zip_file):
    with ZipFile(zip_file) as bundle:
        names = bundle.namelist()
        if len({name.casefold() for name in names}) != len(names) or bundle.testzip():
            raise ValueError("duplicate names or ZIP CRC mismatch")
        files = {}
        for entry in bundle.infolist():
            path_ok(entry.filename)
            if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("non-regular archive member")
            files[entry.filename] = bundle.read(entry)
    expected = {}
    for line in files["SHA256SUMS.txt"].decode().splitlines():
        digest, name = line.split("  ", 1)
        path_ok(name)
        if name in expected or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("duplicate or invalid member hash")
        expected[name] = digest
    if set(files) != set(expected) | {"SHA256SUMS.txt"}:
        raise ValueError("archive list differs from SHA256SUMS")
    for name, digest in expected.items():
        if checksum(files[name]) != digest:
            raise ValueError("ZIP member hash mismatch: " + name)
    return files


def git_files(repo, commit):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], timeout=45)

    if not re.fullmatch("[0-9a-f]{40}", commit) or git("rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError("archive requires the full exact commit SHA")
    git("merge-base", "--is-ancestor", BASE, commit)
    for name in git("diff", "--name-only", "-z", BASE, commit).decode().strip("\0").split("\0"):
        if not name.startswith(PREFIX):
            raise ValueError("unexpected change outside FDA-REPAIR-01: " + name)
    files = {}
    for row in git("ls-tree", "-r", "-z", commit, PREFIX).decode().strip("\0").split("\0"):
        owners, path = row.split("\t", 1)
        perms, kind, blob = owners.split()
        if kind != "blob" or perms not in {"100644", "100755"} or not path.startswith(PREFIX):
            raise ValueError("archive refuses non-regular Git member")
        name = path.removeprefix(PREFIX)
        files[name] = git("cat-file", "blob", blob)
        public(name, files[name])
    missing = REQUIRED - files.keys()
    if missing:
        raise ValueError("required artifacts are missing: " + ", ".join(sorted(missing)))
    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def materialize(directory, files):
    for name, payload in files.items():
        path = directory / path_ok(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)


def verified_public_receipts(files):
    freeze = json.loads(files["evidence/PATCH_FREEZE.json"])
    if len(freeze["code_sha256"]) != 4:
        raise ValueError("unexpected candidate patch count")
    for name, expected in freeze["code_sha256"].items():
        if checksum(files[name]) != expected:
            raise ValueError("patch bytes differ from evaluated code")
    return {"patch_sha256": freeze["code_sha256"],
            "offline_evidence_sha256": checksum(files["evidence/OFFLINE_CANDIDATE.json"]),
            "reference_custody_sha256": checksum(files["REFERENCE_CUSTODY.json"])}


def pinned_zip(data, sha):
    if checksum(data) != sha:
        raise ValueError("incorrect frozen archive bytes")
    return verify_zip(BytesIO(data))


def verified_baseline(data):
    members = pinned_zip(data, BASE_ZIP_SHA)
    if len(members) != 83:
        raise ValueError("incorrect FDA-03 archive member count")
    return data


def clean_replay(files, outside):
    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    if not launcher:
        raise RuntimeError("no Python launcher for unpacked replay")
    with TemporaryDirectory(prefix="fr01-replay-", dir=outside) as handle:
        directory = Path(handle)
        materialize(directory, files)
        base = pinned_zip(files["baseline/" + BASE_ZIP], BASE_ZIP_SHA)
        parent = pinned_zip(base["baseline/" + PARENT_ZIP], PARENT_ZIP_SHA)
        inherited = pinned_zip(parent["baseline/" + SL02_ZIP], SL02_ZIP_SHA)
        frozen = directory / "frozen"
        materialize(frozen, inherited)
        env = {**os.environ, "PYTHONUTF8":"1", "PYTHONDONTWRITEBYTECODE":"1"}
        env.pop("PYTHONPATH", None)

        def run(*argv, cwd=directory):
            child = subprocess.run([launcher, "-B", "-X", "utf8", *map(str, argv)],
                                   cwd=cwd, env=env, capture_output=True, timeout=120, check=False)
            if child.returncode:
                raise RuntimeError("unpacked command failed: " + child.stderr.decode("utf8","replace")[-3000:])
            return child

        child = run("-m", "unittest", "discover", "-s", "tests", "-v")
        count = re.search(rb"Ran (\d+) tests?", child.stderr)
        if not count or b"skipped=" in child.stderr:
            raise ValueError("unpacked tests did not all execute")
        stage = directory / "candidate"
        stage.mkdir()
        run("-c", "import sys; from pathlib import Path; sys.path.insert(0, 'tools');"
            "from replay import stage; stage(Path(sys.argv[1]),Path(sys.argv[2]),'B')",
            frozen / "sl02-task", stage)
        app = stage / "app"
        probe = directory / "public-replay.jsonl"
        prompts = [{"id":"PUBLIC-TAKE","text":"小明拿了红苹果。"},
                   {"id":"PUBLIC-MEASURE","text":"总额达到五万元。"},
                   {"id":"PUBLIC-STATE","turns":["图册在盒子里。","盒子在教室。","图册在哪里？"]}]
        probe.write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in prompts), encoding="utf8")
        prediction = directory / "unpacked-naturals.jsonl.gz"
        run("tools/run_research.py", "--fda", frozen / "fda-base",
            "--weights", app / "sl02/release_weights.json", "--inputs", probe, "--out", prediction,
            "--arm","ABCD","--run","FR01-UNPACKED","--budget",2048,"--paired", cwd=app)
        receipt = json.loads(prediction.with_name(prediction.name + ".receipt.json").read_bytes())
        if receipt["cases"] != 3 or receipt["turns"] != 5 or receipt["inconsistent"] or receipt["socket_attempts"]:
            raise ValueError("unpacked real natural replay differs")
        return {"tests":int(count.group(1)), "test_log_sha256":checksum(child.stderr),
                "fda03_archive_members_verified":len(base), "fda02_archive_members_verified":len(parent),
                "sl02_archive_members_verified":len(inherited),
                "real_natural_cases":receipt["cases"], "real_natural_turns_each_mode":receipt["turns"],
                "mode_differences":receipt["inconsistent"], "runtime_socket_attempts":receipt["socket_attempts"],
                "prediction_sha256":receipt["prediction_sha256"],
                "scope":"public nested baseline bytes only; no private Release data"}


def manifest(files, commit, tree, status):
    payload = {name: data for name, data in files.items() if name not in {"MANIFEST.json", "SHA256SUMS.txt"}}
    payload["MANIFEST.json"] = encode({
        "task": "FDA-REPAIR-01", "status": status, "commit": commit, "tree": tree, "base_commit": BASE,
        "members": {key: {"sha256": checksum(value), "bytes": len(value)} for key, value in sorted(payload.items())},
    })
    payload["SHA256SUMS.txt"] = "".join(
        f"{checksum(value)}  {key}\n" for key, value in sorted(payload.items())
    ).encode()
    return payload


def zip_into(path, files):
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, value in sorted(files.items()):
            archive.writestr(name, value)


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("repo", "baseline", "receipt", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--status", choices=("PASS", "PARTIAL", "REVIEW_FAILED"), default="PARTIAL")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.suffix.lower() != ".zip":
        raise ValueError("output must be a new ZIP path")
    sidecars = (out.with_suffix(".zip.sha256"), out.with_suffix(".verification.json"))
    if any(file.exists() for file in (out, *sidecars)):
        raise FileExistsError("release files already exist")
    files, tree = git_files(args.repo, args.commit)
    public_receipts = verified_public_receipts(files)
    files["baseline/" + BASE_ZIP] = verified_baseline(args.baseline.read_bytes())
    if "SYNC_RECEIPT.md" in files or "verification.json" in files:
        raise ValueError("external release evidence must not shadow a committed member")
    sync = args.receipt.read_bytes()
    public("SYNC_RECEIPT.md", sync)
    files["SYNC_RECEIPT.md"] = sync
    with TemporaryDirectory(prefix="fr01-package-", dir=out.parent) as scratch:
        # The internal receipt describes extraction of this pre-receipt archive.
        staged = Path(scratch) / "verified-payload.zip"
        zip_into(staged, manifest(files, args.commit, tree, args.status))
        checked = verify_zip(staged)
        result = clean_replay(checked, out.parent)
        files["verification.json"] = encode({
            "clean_extraction": result, "tested_payload_sha256": checksum(staged.read_bytes()),
            "public_receipts": public_receipts,
            "final_archive_digest_location": "external .verification.json and .zip.sha256",
        })
        final = Path(scratch) / out.name
        released = manifest(files, args.commit, tree, args.status)
        zip_into(final, released)
        confirmed = verify_zip(final)
        if confirmed != released or any(confirmed[name] != value for name, value in checked.items()
                                       if name not in {"MANIFEST.json", "SHA256SUMS.txt"}):
            raise ValueError("final members differ from extracted and tested bytes")
        archive_data = final.read_bytes()
        with out.open("xb") as store:
            store.write(archive_data)
    sha = checksum(out.read_bytes())
    if sha != checksum(archive_data):
        raise ValueError("final file differs from verified archive")
    receipt = {"archive": out.name, "crc": "PASS", "verified_members": len(released) - 1,
               "zip_entries": len(released), "bytes": out.stat().st_size, "sha256": sha,
               "commit": args.commit, "clean_extraction": result, "public_receipts": public_receipts}
    sidecars[0].write_text(f"{sha}  {out.name}\n", encoding="ascii")
    sidecars[1].write_bytes(encode(receipt))
    print(encode(receipt).decode(), end="")


if __name__ == "__main__":
    main()
