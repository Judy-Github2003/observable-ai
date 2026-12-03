"""Codex, 2026-12-03. Verify, unpack and replay the committed SSE-01 delivery."""
from argparse import ArgumentParser
from collections import Counter
from gzip import decompress, open as gzip_open
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from shutil import which
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import json
import os
import re
import subprocess
import sys


SOURCE = "research/sse-02-lexical/"
PARENT = "research/standard-chinese-01/"
BASE = "80e8f5f0cfcc11ca1218d356ce837c13a6bf9e9d"
BASELINES = (
    ("STANDARD_CHINESE_01R_SSE_01_RESULT_2026-12-03.zip",
     "f12f045540e485ec168bed67a36a7a22f32f753fb1d13d689cb53d941d5e4eb8", 87),
    ("STANDARD_CHINESE_01_RESULT_2026-12-03.zip",
     "f684a538489e1b20fe5d74bac02e6b4452922d2818a9bec51772e1a8dae443a9", 90),
    ("FDA_REPAIR_01_RESULT_2026-12-02.zip",
     "9b05bd5d679f79d9f00d6d7df3610edc64876f081ff339b81e058d16a4895223", 60),
    ("FDA_03_RESULT_2026-12-02.zip",
     "af0b9ef3f434c6bbcfb896dce1e775b4c73ee52cf00172b768d9a5c94e7173cf", 83),
    ("FDA_02_RESULT_2026-12-02.zip",
     "4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd", 93),
    ("SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip",
     "ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e", 203),
)
EXTRA_NAMES = frozenset((
    "sealed.inputs.jsonl", "sealed.B.inputs.jsonl", "sealed.reference.jsonl",
    "L0A.jsonl.gz", "L5A.jsonl.gz", "L5B.jsonl.gz",
    "L0A.grade.cases.jsonl.gz", "L5A.grade.cases.jsonl.gz", "L5B.grade.cases.jsonl.gz",
    "FDA_TRIALS.jsonl.gz", "FDA_PANEL.json", "POS_COEFFICIENTS.json.gz",
))
REQUIRED = frozenset(("SSE02_TASK.md", "PREREGISTRATION.md", "examples/public_inputs.jsonl",
                      "evidence/INDEPENDENT_ACCEPTANCE.md", "sse02/runtime.py",
                      "tools/predict.py", "tools/grade.py", "delivery/package.py"))
CREDENTIAL = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    rb"AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{20,}|"
    rb"\"?(?:authorization|api[_-]?key|access[_-]?token)\"?\s*[:=]\s*\"?[A-Za-z0-9_-]{32,})",
    re.IGNORECASE,
)
MACHINE_PATH = re.compile(r"(?:[a-z]:[/\\]+(?:Users[/\\]+|自研逻辑模型[/\\]+)|/(?:home|mnt/c)/[^/\s]+/)", re.I)
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:[.]|$)", re.I)
REPLAY_GUARD = """
import os, runpy, sys
def prohibit_socket(event, args):
    if event.startswith("socket."):
        raise RuntimeError("Network attempt in unpacked portable SSE-02 replay")
sys.addaudithook(prohibit_socket)
program = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(program, run_name="__main__")
"""


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf8")


def member_path(name):
    path = PurePosixPath(name)
    if (not name.isascii() or not re.fullmatch(r"[0-9A-Za-z_./+-]+", name)
            or path.is_absolute() or path.as_posix() != name or not path.parts
            or any(part.startswith(".") or part.endswith(".") or RESERVED.search(part)
                   or part.lower() in {"private", "raw", "__pycache__"} for part in path.parts)):
        raise ValueError("unsafe ZIP member " + name)
    return path


def scan_public(name, payload, *, compression=None):
    member_path(name)
    if compression == "gzip":
        payload = decompress(payload)
    text = payload.decode("utf-8-sig")
    if CREDENTIAL.search(payload):
        raise ValueError("credential pattern in " + name)
    if MACHINE_PATH.search(text):
        raise ValueError("host path in " + name)
    return text


def verify_zip(path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len({entry.filename.casefold() for entry in entries}) != len(entries) or archive.testzip():
            raise ValueError("duplicate ZIP members or corrupt CRC")
        contents = {}
        for entry in entries:
            member_path(entry.filename)
            if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("archive must only contain regular files")
            contents[entry.filename] = archive.read(entry)
    member_hashes = {}
    for row in contents["SHA256SUMS.txt"].decode("ascii").splitlines():
        checksum, name = row.split("  ", 1)
        member_path(name)
        if name in member_hashes or not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise ValueError("duplicate or invalid member checksum")
        member_hashes[name] = checksum
    if set(contents) != set(member_hashes) | {"SHA256SUMS.txt"}:
        raise ValueError("SHA256 list does not match the ZIP members")
    for name, checksum in member_hashes.items():
        if checksum != digest(contents[name]):
            raise ValueError("member SHA256 mismatch: " + name)
    return contents


def baseline_chain(payload):
    receipts = []
    for index, (name, checksum, entries) in enumerate(BASELINES):
        if digest(payload) != checksum:
            raise ValueError("not the exact frozen baseline archive: " + name)
        cleared = verify_zip(BytesIO(payload))
        if len(cleared) != entries:
            raise ValueError("unexpected baseline entry count for " + name)
        receipts.append({"archive": name, "sha256": checksum, "zip_entries": entries,
                         "verified_members": entries - 1, "crc": "PASS"})
        if index + 1 < len(BASELINES):
            payload = cleared["baseline/" + BASELINES[index + 1][0]]
    return receipts


def from_commit(repo, commit):
    def git(*argv):
        return subprocess.check_output(["git", "-C", str(repo), *argv], timeout=60)

    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError("a full commit SHA is required")
    git("merge-base", "--is-ancestor", BASE, commit)
    changed = set(git("diff", "--name-only", "-z", BASE, commit).decode().split("\0")) - {""}
    if any(not path.startswith(SOURCE) for path in changed):
        raise ValueError("a committed change is outside the SSE research directory")

    def tree_files(at, selected, inherited=False):
        result = {}
        for item in git("ls-tree", "-r", "-z", at, selected).decode().strip("\0").split("\0"):
            if not item:
                continue
            properties, path = item.split("\t", 1)
            mode, kind, oid = properties.split()
            if kind != "blob" or mode not in {"100644", "100755"}:
                raise ValueError("non-regular source tree member: " + path)
            if path.endswith("/.gitattributes"):
                continue
            attr = member_path(path)
            if attr.suffix not in {".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".diff"}:
                raise ValueError("unapproved committed type: " + path)
            payload = git("cat-file", "blob", oid)
            if not inherited:
                scan_public(path, payload)
            result[path] = payload
        return result

    files = tree_files(commit, SOURCE)
    if any(SOURCE + name not in files for name in REQUIRED):
        raise ValueError("required source or acceptance file missing")
    for scope in ("stcn/", "parameters/segmentation.fit1.json", "tools/learn_segmentation.py"):
        frozen = tree_files(BASE, PARENT + scope, inherited=True)
        if not frozen:
            raise ValueError("required portable parent source missing: " + scope)
        files.update(frozen)
    for scope in ("sse/", "tools/grade.py", "tools/predict.py", "evidence/SEGMENTATION_WEIGHTS.json"):
        frozen = tree_files(BASE, "research/standard-chinese-01r/" + scope, inherited=True)
        if not frozen:
            raise ValueError("required SSE-01 runtime missing: "+scope)
        files.update(frozen)
    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def extra_files(pairs, require):
    files = {}
    for pair in pairs:
        name, separator, raw_path = pair.partition("=")
        if not separator or name not in EXTRA_NAMES or "evidence/" + name in files:
            raise ValueError("unexpected or repeated external evidence name: " + name)
        payload = Path(raw_path).read_bytes()
        decoded = scan_public("evidence/" + name, payload, compression="gzip" if name.endswith(".gz") else None)
        if name.removesuffix(".gz").endswith(".jsonl"):
            records = [json.loads(row) for row in decoded.splitlines() if row.strip()]
            if not records or any(not isinstance(row, dict) for row in records):
                raise ValueError("external JSONL evidence not a nonempty object sequence")
        else:
            json.loads(decoded)
        files["evidence/" + name] = payload
    if require and set(files) != {"evidence/" + name for name in EXTRA_NAMES}:
        raise ValueError("one or more approved experiment evidence files are missing")
    return files


def make_archive(path, content, *, commit, tree, status):
    content = dict(content)
    content["MANIFEST.json"] = encode({"task": "SSE-02 / LEX-GRAM-01", "status": status,
                                    "base_commit": BASE, "commit": commit, "tree": tree,
                                    "members": {key: {"sha256": digest(value), "bytes": len(value)}
                                                for key, value in sorted(content.items())}})
    content["SHA256SUMS.txt"] = "".join(
        f"{digest(value)}  {name}\n" for name, value in sorted(content.items())).encode("ascii")
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=5) as bundle:
        for name, payload in sorted(content.items()):
            info = ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, payload)
    reopened = verify_zip(path)
    if reopened != content:
        raise ValueError("verified archive differs from the expected artifact bytes")
    return reopened


def replay(workspace, payloads):
    for name, payload in payloads.items():
        dest = workspace / member_path(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)
    project = workspace / SOURCE
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(map(str, (project, workspace / PARENT)))

    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    if not launcher:
        raise RuntimeError("no Python launcher for unpacked replay")

    def run(*args):
        done = subprocess.run([launcher, "-B", "-X", "utf8", *map(str, args)],
                              cwd=project, env=env, capture_output=True, timeout=180)
        if done.returncode:
            raise RuntimeError(("unpacked subprocess failed\n" +
                                done.stderr.decode("utf8", "replace"))[-4800:])
        return done

    unit = run("-m", "unittest", "discover", "-s", "tests", "-v")
    count = re.search(rb"\bRan (\d+) tests?\b", unit.stderr)
    if not count or not int(count.group(1)) or b"skipped=" in unit.stderr:
        raise ValueError("clean unittest discovery did not execute all tests")
    probe = project / "examples/public_inputs.jsonl"
    parent_run = project / "tools/predict.py"
    result_path = workspace / "portable.prediction.jsonl.gz"
    run("-c", REPLAY_GUARD, parent_run, "--input", probe, "--out", result_path, "--arm", "A", "--portable", "--profile", "L5")
    receipt = json.loads(result_path.with_suffix(".receipt.json").read_bytes())
    inputs = [json.loads(x) for x in probe.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    with gzip_open(result_path, "rt", encoding="utf8") as lines:
        answers = [json.loads(line) for line in lines]
    if len(answers) != len(inputs) or len(answers) < 20:
        raise ValueError("public A replay was incomplete")
    for request, answer in zip(inputs, answers, strict=True):
        if (request["id"] != answer["id"] or request["text"] != answer["raw_text"] or answer["arm"] != "A"
                or request["tokens"] != [token["surface"] for token in answer["tokens"]]):
            raise ValueError("public replay identity or supplied word boundaries changed")
    counts = Counter(row["admission"]["status"] for row in answers)
    if (receipt["network_attempts"] or receipt["lexical_scope"] != "PORTABLE_SEED"
            or receipt["prediction_sha256"] != digest(result_path.read_bytes())
            or not {"ACCEPT", "REJECT"} <= counts.keys()):
        raise ValueError("portable A provenance or expected mixed decision check failed")
    sealed_regrade = {}
    frozen_data = workspace / "evidence"
    if (frozen_data / "sealed.reference.jsonl").is_file():
        for arm in ("L0A", "L5A", "L5B"):
            prediction = frozen_data / f"{arm}.jsonl.gz"
            scored = workspace / f"{arm}.regrade.json"
            run(project / "tools/grade.py", "--input", frozen_data / "sealed.inputs.jsonl",
                "--reference", frozen_data / "sealed.reference.jsonl", "--prediction", prediction,
                "--out", scored)
            expected = project / "evidence" / f"{arm}_GRADE.json"
            if json.loads(expected.read_bytes()) != json.loads(scored.read_bytes()):
                raise ValueError(f"extracted serialized {arm} outputs grade differently")
            sealed_regrade[arm] = {"cases": json.loads(scored.read_bytes())["cases"],
                                   "grade_sha256": digest(scored.read_bytes())}
    return {"sealed_regrade": sealed_regrade, "unittest_cases": int(count.group(1)), "unittest_log_sha256": digest(unit.stderr),
            "public_A_cases": len(inputs), "public_A_exact_supplied_boundaries": len(inputs),
            "public_A_decisions": dict(counts), "public_A_input_sha256": digest(probe.read_bytes()),
            "portable_prediction_sha256": receipt["prediction_sha256"], "socket_attempts": 0,
            "network_guard": "Python socket audit raised on any socket.* event in portable predictor",
            "lexical_scope": "PORTABLE_SEED public smoke; full independently scored evidence is separate"}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--ancestor", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--extra", action="append", default=[])
    parser.add_argument("--require-extras", action="store_true")
    parser.add_argument("--status", choices=("PASS", "PARTIAL", "FAIL"), default="PARTIAL")
    args = parser.parse_args()
    out = args.output.resolve()
    report = out.with_suffix(".verification.json")
    sums = out.with_suffix(".zip.sha256")
    if out.suffix != ".zip" or any(path.exists() for path in (out, report, sums)):
        raise ValueError("output and sidecars must be new paths")
    files, tree = from_commit(args.repo, args.commit)
    ancestor = args.ancestor.read_bytes()
    chain = baseline_chain(ancestor)
    files["baseline/" + BASELINES[0][0]] = ancestor
    files.update(extra_files(args.extra, args.require_extras))
    with TemporaryDirectory(dir=out.parent, prefix="sse-delivery-") as temp:
        stage = Path(temp)
        reviewed = make_archive(stage / "replay-payload.zip", files, commit=args.commit, tree=tree, status=args.status)
        checked = replay(stage / "fresh-unzip", reviewed)
        files["UNPACKED_REPLAY.json"] = encode({"clean_extraction": checked, "verified_ancestor_chain": chain})
        final = stage / out.name
        reopened = make_archive(final, files, commit=args.commit, tree=tree, status=args.status)
        if any(reopened[name] != data for name, data in reviewed.items()
               if name not in {"MANIFEST.json", "SHA256SUMS.txt"}):
            raise ValueError("final archive differs from the bytes verified by clean replay")
        with out.open("xb") as release:
            release.write(final.read_bytes())
    checksum = digest(out.read_bytes())
    receipt = {"archive": out.name, "sha256": checksum, "bytes": out.stat().st_size, "crc": "PASS",
               "verified_members": len(reopened) - 1, "zip_entries": len(reopened), "commit": args.commit,
               "tree": tree, "status": args.status, "clean_extraction": checked,
               "verified_ancestor_chain": chain, "approved_evidence_members": len(args.extra)}
    with report.open("xb") as file:
        file.write(encode(receipt))
    with sums.open("x", encoding="ascii") as file:
        file.write(f"{checksum}  {out.name}\n")
    print(encode(receipt).decode(), end="")


if __name__ == "__main__":
    main()
