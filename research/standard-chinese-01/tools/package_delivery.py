"""Codex, 2026-12-03. Verify and replay the committed public STCN01 delivery."""
from argparse import ArgumentParser
from gzip import open as gzip_open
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


PREFIX = "research/standard-chinese-01/"
BASE = "5d49aa95e7ce90f5b2ccda0040958559d12998df"
TASK = "STANDARD-CHINESE-01"
BASELINE_CHAIN = (
    ("FDA_REPAIR_01_RESULT_2026-12-02.zip",
     "9b05bd5d679f79d9f00d6d7df3610edc64876f081ff339b81e058d16a4895223", 60),
    ("FDA_03_RESULT_2026-12-02.zip",
     "af0b9ef3f434c6bbcfb896dce1e775b4c73ee52cf00172b768d9a5c94e7173cf", 83),
    ("FDA_02_RESULT_2026-12-02.zip",
     "4829007b8a3b9b6876eb5584ecaca756b7faecb27c576ff16aff2b53189ecbbd", 93),
    ("SEMANTIC_LEARNING_02_RESULT_2026-12-02.zip",
     "ad47ebe091d7cefcd164139b40fa717108367a3b32ffc0382b5b1d965224de6e", 203),
)
BASE_ZIP = BASELINE_CHAIN[0][0]
E3_COMMIT = "3bca1fd4369d5fe778ba4e9c1b3b785b57b49001"
E3_WEIGHTS = "cab5165ac936b441d2480ab2a1e4d6fc0eb2fd8b625381f7f59003e981569f5d"
REPORTS = {
    "EVALUATION_REPORT", "ASSET_AND_POS_AUDIT", "SEGMENTATION_REPORT", "GRAMMAR_REPORT",
    "SEMANTIC_AGGREGATION_REPORT", "REALIZATION_AND_COMPUTATION", "FDA_COVERAGE_AND_CAUSAL_REPORT",
    "LEARNING_REPORT", "DATA_AND_REFERENCE_AUDIT", "REGRESSION_AND_PERFORMANCE",
    "LIMITATIONS_AND_NEXT_STEPS", "RESUME",
}
REQUIRED = {name + ".md" for name in REPORTS} | {"tools/run.py", "tools/package_delivery.py"}
PUBLIC_LINE_RECORDS = {"examples/public_inputs.jsonl", "examples/public_expectations.jsonl"}
GENERATED = {"sync_receipt.md", "verification.json", "manifest.json", "sha256sums.txt"}
PROTECTED = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|"
    rb"AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{20,}|"
    rb"sl02-sealed-[gdc][0-9]{3}|SCV2:[a-f0-9]{24}|FDA02-D[0-7]-[0-9]{4}|"
    rb"STCN-(?:DEV|SEAL(?:ED)?|PRIVATE|TEACHER)-[A-Za-z0-9-]*[0-9][A-Za-z0-9-]*)"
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
                   or part.startswith(".") or part.endswith((" ", ".")) or RESERVED.search(part)
                   for part in path.parts)
            or re.search(r"[\\:<>|?*\x00-\x1f]", name)):
        raise ValueError("unsafe archive name: " + name)
    return path


def public(name, content):
    path = path_ok(name)
    if path.suffix.lower() not in {".py", ".txt", ".json", ".md", ".csv", ".diff"} and name not in PUBLIC_LINE_RECORDS:
        raise ValueError("unexpected public file: " + name)
    if path.stem.casefold() in {"authoring_source", "inputs", "answers", "predictions",
                                "labels", "references", "gold"}:
        raise ValueError("unexpected item-level payload: " + name)
    text = content.decode("utf-8-sig")
    if PROTECTED.search(content) or re.search(r"[A-Za-z]:[/\\](?:Users[/\\]|自研逻辑模型[/\\])", text):
        raise ValueError("private identifier, machine path or credential pattern in " + name)
    if name in PUBLIC_LINE_RECORDS:
        for line in text.splitlines():
            row = json.loads(line)
            if not re.fullmatch(r"STCN-PUB-[A-Za-z0-9-]+", str(row.get("id", ""))):
                raise ValueError("example record is outside the approved public ID namespace")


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
        if name and not name.startswith(PREFIX):
            raise ValueError("unexpected change outside STCN01: " + name)
    files = {}
    for row in git("ls-tree", "-r", "-z", commit, PREFIX).decode().strip("\0").split("\0"):
        if not row:
            continue
        owners, path = row.split("\t", 1)
        perms, kind, blob = owners.split()
        if kind != "blob" or perms not in {"100644", "100755"} or not path.startswith(PREFIX):
            raise ValueError("archive refuses non-regular Git member")
        name = path.removeprefix(PREFIX)
        if name.casefold() in GENERATED:
            raise ValueError("committed path would shadow generated release evidence: " + name)
        files[name] = git("cat-file", "blob", blob)
        public(name, files[name])
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError("case-insensitive collision in public files")
    missing = REQUIRED - files.keys()
    if missing:
        raise ValueError("required artifacts are missing: " + ", ".join(sorted(missing)))
    return files, git("rev-parse", commit + "^{tree}").decode().strip()


def materialize(directory, files):
    for name, payload in files.items():
        path = directory / path_ok(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)


def verified_baseline(data):
    """Return the verified chain receipt and the exact archived SL02 working set."""
    chain = []
    for index, (name, expected, count) in enumerate(BASELINE_CHAIN):
        if checksum(data) != expected:
            raise ValueError("incorrect frozen archive bytes: " + name)
        files = verify_zip(BytesIO(data))
        if len(files) != count:
            raise ValueError("incorrect frozen archive member count: " + name)
        chain.append({"archive": name, "sha256": expected, "zip_entries": count})
        if index + 1 < len(BASELINE_CHAIN):
            data = files["baseline/" + BASELINE_CHAIN[index + 1][0]]
    return chain, files


def clean_replay(files, outside):
    launcher = sys.executable if Path(sys.executable).is_file() else which("python") or which("python3")
    if not launcher:
        raise RuntimeError("no Python launcher for unpacked replay")
    with TemporaryDirectory(prefix="stcn01-replay-", dir=outside) as handle:
        directory = Path(handle)
        materialize(directory, files)
        chain, inherited = verified_baseline(files["baseline/" + BASE_ZIP])
        frozen = directory / "frozen"
        materialize(frozen, inherited)
        app = frozen / "sl02-task"
        weights = app / "sl02" / "release_weights.json"
        if checksum(weights.read_bytes()) != E3_WEIGHTS:
            raise ValueError("archived SL02 weights differ from frozen E3")
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)

        def run(*argv):
            child = subprocess.run([launcher, "-B", "-X", "utf8", *map(str, argv)],
                                   cwd=directory, env=env, capture_output=True, timeout=150, check=False)
            if child.returncode:
                raise RuntimeError("unpacked command failed: " + child.stderr.decode("utf8", "replace")[-3500:])
            return child

        child = run("-m", "unittest", "discover", "-s", "tests", "-v")
        count = re.search(rb"Ran (\d+) tests?", child.stderr)
        if not count or int(count.group(1)) == 0 or b"skipped=" in child.stderr:
            raise ValueError("unpacked tests did not all execute")

        probe = directory / "public-replay.jsonl"
        # These authored probes keep each A-arm boundary explicit without supplying POS or gold.
        prompts = (
            ("STCN-PUB-REPLAY-ACTIVE", ("小王", "吃", "了", "苹果", "。")),
            ("STCN-PUB-REPLAY-NOMINAL", ("三", "个", "红色", "的", "苹果")),
            ("STCN-PUB-REPLAY-PASSIVE", ("苹果", "被", "小王", "吃", "了", "。")),
        )
        cases = []
        for ident, words in prompts:
            offset = 0
            tokens = []
            for index, word in enumerate(words):
                end = offset + len(word)
                tokens.append({"id": f"t{index}", "text": word, "start": offset, "end": end})
                offset = end
            cases.append({"id": ident, "arm": "A", "text": "".join(words), "tokens": tokens})
        probe.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in cases),
                         encoding="utf8", newline="\n")
        prediction = directory / "unpacked-public.jsonl.gz"
        run("tools/run.py", "--app", app, "--fda", frozen / "fda-base", "--weights", weights,
            "--inputs", probe, "--out", prediction, "--mode", "counters")
        receipt = json.loads(prediction.with_name(prediction.name + ".receipt.json").read_bytes())
        with gzip_open(prediction, "rt", encoding="utf8") as stream:
            outputs = [json.loads(line) for line in stream]
        if (receipt["cases"] != len(prompts) or receipt["modes"] != ["counters"]
                or receipt["runtime"] != E3_COMMIT or receipt["prediction_sha256"] != checksum(prediction.read_bytes())
                or receipt["input_sha256"] != checksum(probe.read_bytes())
                or receipt["socket_attempts"] or receipt["mode_mismatches"] or receipt["rejects"]
                or receipt["telemetry"].get("verified_world_writes") or receipt["telemetry"].get("external_actions")
                or [(row["id"], row["arm"]) for row in outputs] != [(ident, "A") for ident, _ in prompts]
                or not receipt["telemetry"].get("bridge_native_graphs")):
            raise ValueError("unpacked public A-arm replay failed its provenance or side-effect checks")
        keys = ("id", "text", "start", "end")
        for given, output in zip(cases, outputs, strict=True):
            token_view = [{key: token[key] for key in keys} for token in output["tokens"]]
            if given["tokens"] != token_view:
                raise ValueError("unpacked replay changed supplied A-arm boundaries")
        return {
            "tests": int(count.group(1)), "test_log_sha256": checksum(child.stderr),
            "frozen_baseline_chain": chain, "e3_commit": receipt["runtime"], "e3_weights_sha256": E3_WEIGHTS,
            "public_a_cases": receipt["cases"], "public_a_boundaries_preserved": len(cases),
            "public_a_statuses": receipt["statuses"],
            "actual_bridge_graphs": receipt["telemetry"]["bridge_native_graphs"],
            "world_writes": receipt["telemetry"]["verified_world_writes"],
            "external_actions": receipt["telemetry"]["external_actions"],
            "socket_attempts": receipt["socket_attempts"],
            "probe_sha256": receipt["input_sha256"], "prediction_sha256": receipt["prediction_sha256"],
            "scope": "Public A-arm smoke only, with exact reconstructed SL02 archive and no private corpus.",
        }


def manifest(files, commit, tree, status):
    payload = {name: data for name, data in files.items() if name not in {"MANIFEST.json", "SHA256SUMS.txt"}}
    payload["MANIFEST.json"] = encode({
        "task": TASK, "status": status, "commit": commit, "tree": tree, "base_commit": BASE,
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
    base = args.baseline.read_bytes()
    if checksum(base) != BASELINE_CHAIN[0][1]:
        raise ValueError("expected the original FR01 archive")
    files["baseline/" + BASE_ZIP] = base
    sync = args.receipt.read_bytes()
    public("SYNC_RECEIPT.md", sync)
    files["SYNC_RECEIPT.md"] = sync
    with TemporaryDirectory(prefix="stcn01-package-", dir=out.parent) as scratch:
        # The internal receipt describes extraction of this pre-receipt archive.
        staged = Path(scratch) / "verified-payload.zip"
        zip_into(staged, manifest(files, args.commit, tree, args.status))
        checked = verify_zip(staged)
        result = clean_replay(checked, out.parent)
        files["verification.json"] = encode({
            "clean_extraction": result, "tested_payload_sha256": checksum(staged.read_bytes()),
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
               "commit": args.commit, "tree": tree, "status": args.status, "clean_extraction": result}
    sidecars[0].write_text(f"{sha}  {out.name}\n", encoding="ascii")
    sidecars[1].write_bytes(encode(receipt))
    print(encode(receipt).decode(), end="")


if __name__ == "__main__":
    main()
