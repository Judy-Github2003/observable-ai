"""Codex, 2026-12-02. Bind the public FDA-03 archive to exact committed Git blobs."""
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


PREFIX = "research/failure-diagnosis-03/"
BASE = "b8346d226b2fbdae769947da429ae306aecb8b39"
BASE_ZIP = "FDA_02_RESULT_2026-12-02.zip"
BASE_ZIP_SHA = "4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd"
SL02_ZIP = "SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip"
SL02_ZIP_SHA = "ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e"
PUBLIC_LINE_RECORDS = {"evidence/PUBLIC_PROBES.jsonl"}
REPORTS = {
    "README", "EVALUATION_REPORT", "COVERAGE_AND_GAPS", "OPPORTUNITY_REPORT",
    "EXPRESSIBILITY_AND_REACHABILITY", "KNOWLEDGE_LIFECYCLE_PROVENANCE",
    "CAUSAL_AND_SUCCESS_ATTRIBUTION", "LEARNING_LINEAGE_REPORT", "REFERENCE_AND_DIFFICULTY_AUDIT",
    "META_OBSERVABILITY_REPORT", "PERFORMANCE_AND_ISOLATION", "RESUME",
}
PRIVATE_INDEX = "evidence/PRIVATE_INDEX_RECEIPT.json"
OFFLINE_RUNTIME = "evidence/OFFLINE_RUNTIME.json"
OFFLINE_CODE = {
    "fda3/__init__.py", "fda3/opportunities.py", "fda3/execution.py",
    "tools/run_opportunities.py", "tools/offline_opportunities.py",
}
REQUIRED = {name + ".md" for name in REPORTS} | OFFLINE_CODE | {PRIVATE_INDEX, OFFLINE_RUNTIME}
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
    if path.suffix.lower() not in {".py", ".txt", ".json", ".md", ".csv"} and name not in PUBLIC_LINE_RECORDS:
        raise ValueError("unexpected public file: " + name)
    if path.stem.casefold() in {"authoring_source", "inputs", "answers", "predictions", "labels", "references", "gold"}:
        raise ValueError("unexpected item-level payload: " + name)
    text = content.decode("utf-8-sig")
    if PROTECTED.search(content) or re.search(r"[A-Za-z]:[/\\](?:Users[/\\]|自研逻辑模型[/\\])", text):
        raise ValueError("private identifier, machine path or credential pattern in " + name)
    if name in PUBLIC_LINE_RECORDS:
        for line in text.splitlines():
            row = json.loads(line)
            if set(row) != {"id", "turns"} or not row["id"].casefold().startswith("public-"):
                raise ValueError("public probe has a non-public identity or unexpected fields")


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
            raise ValueError("unexpected change outside FDA-03: " + name)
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
    if len([name for name in files if name.startswith("schemas/") and name.endswith(".schema.json")]) == 0:
        raise ValueError("archive requires JSON Schema contracts")
    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def verified_public_receipts(files):
    private = json.loads(files[PRIVATE_INDEX])
    digest_fields = (
        "fda03_private_inventory_sha256", "fda02_frozen_index_sha256", "fda02_postrun_custody_sha256",
    )
    if (private["status"] != "PASS" or private["fda03_changed_during_scan_count"] != 0
            or private["fda03_private_file_count"] <= 0
            or sum(private["fda03_private_path_categories"].values()) != private["fda03_private_file_count"]
            or private["fda02_original_private_file_counts"] != {"VERIFIED": 991}
            or private["fda02_frozen_head"] != BASE
            or private["fda02_worktree_clean_at_frozen_head_before_and_after"] is not True
            or not all(re.fullmatch("[0-9a-f]{64}", private[key]) for key in digest_fields)):
        raise ValueError("private custody public receipt did not pass")

    offline = json.loads(files[OFFLINE_RUNTIME])
    pins = offline["tested_code_sha256"]
    if set(pins) != OFFLINE_CODE or any(checksum(files[name]) != digest for name, digest in pins.items()):
        raise ValueError("kernel-isolation receipt does not match the committed executable code")
    true_checks = ("no_host_mounts", "code_and_assets_readonly", "distinct_network_namespace")
    if (offline["status"] != "PASS" or offline["network_sentinel"] != "ENETUNREACH" or offline["uid"] <= 0
            or offline["sockets_and_subprocesses"] or offline["model_modules"]
            or offline["external_actions"] != 0 or offline["verified_world_writes"] != 0
            or not all(offline[key] is True for key in true_checks)):
        raise ValueError("kernel-isolation receipt did not pass")

    return {
        "private_custody_receipt_sha256": checksum(files[PRIVATE_INDEX]),
        "offline_runtime_receipt_sha256": checksum(files[OFFLINE_RUNTIME]),
        "offline_runtime_code_pins_verified": len(pins),
    }


def materialize(directory, files):
    for name, payload in files.items():
        path = directory / path_ok(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)


def clean_replay(files, outside):
    # LibreOffice's embedded Python may report a directory instead of an executable.
    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    if launcher is None:
        raise RuntimeError("no usable Python launcher for the clean process")
    with TemporaryDirectory(prefix="fda03-replay-", dir=outside) as handle:
        directory = Path(handle)
        materialize(directory, files)
        base = directory / "baseline" / "FDA02"
        reference = verify_zip(directory / "baseline" / BASE_ZIP)
        materialize(base, reference)
        sl02 = base / "baseline" / SL02_ZIP
        if checksum(sl02.read_bytes()) != SL02_ZIP_SHA:
            raise ValueError("nested SL02 archive SHA mismatch")
        inherited = base / "baseline" / "SL02"
        materialize(inherited, verify_zip(sl02))
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)

        def run(*cmd):
            result = subprocess.run(
                [launcher, "-B", "-X", "utf8", *map(str, cmd)], cwd=directory, env=env,
                capture_output=True, timeout=180, check=False,
            )
            if result.returncode:
                msg = result.stderr.decode("utf-8", errors="replace")[-5000:]
                raise RuntimeError("clean replay child failed: " + msg)
            return result.stdout, result.stderr

        _, unit = run("-m", "unittest", "discover", "-s", "tests", "-v")
        match = re.search(rb"Ran (\d+) tests?", unit)
        if not match or b"skipped=" in unit:
            raise ValueError("clean extraction omitted tests")
        probe = directory / "public-replay.jsonl"
        probe.write_text(json.dumps({
            "id": "PUBLIC-ARCHIVE", "turns": ["地图在盒子里。", "盒子在教室。", "地图在哪里？"],
        }, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")
        app = inherited / "sl02-task"
        output, _ = run(
            "tools/run_opportunities.py", "--fda02", base, "--fda", inherited / "fda-base",
            "--sl02-app", app, "--release-manifest", app / "RELEASE_MANIFEST.json",
            "--weights", app / "sl02/release_weights.json", "--inputs", probe,
            "--out", "public-observed", "--paired",
        )
        session = json.loads(output.decode("utf-8").splitlines()[-1])
        if (session["counts"].get("functional_differences", 0) or session["counts"]["turns"] != 3
                or session["counts"]["cases"] != 1 or session["socket_attempts"]
                or set(session["modes"]) != {"off", "counters", "targeted", "full"}):
            raise ValueError("clean semantic trace differed between modes")
        return {
            "tests": int(match.group(1)), "test_log_sha256": checksum(unit),
            "fda02_archive_members_verified": len(reference),
            "sl02_runtime": session["runtime"], "scope": "public prompt with exact nested archive assets only",
            "actual_semantic_turns_each_mode": session["counts"]["turns"],
            "semantic_mode_differences": 0, "runtime_socket_attempts": session["socket_attempts"],
            "public_replay_input_sha256": session["input_sha256"],
            "prediction_sha256": session["prediction_sha256"], "ledger_sha256": session["ledger_sha256"],
        }


def verified_baseline(data):
    if checksum(data) != BASE_ZIP_SHA:
        raise ValueError("incorrect FDA-02 archive bytes")
    members = verify_zip(BytesIO(data))
    if len(members) != 93:
        raise ValueError("incorrect FDA-02 archive member count")
    return data


def manifest(files, commit, tree, status):
    payload = {name: data for name, data in files.items() if name not in {"MANIFEST.json", "SHA256SUMS.txt"}}
    payload["MANIFEST.json"] = encode({
        "task": "FDA-03", "status": status, "commit": commit, "tree": tree, "base_commit": BASE,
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
    with TemporaryDirectory(prefix="fda03-package-", dir=out.parent) as scratch:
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
