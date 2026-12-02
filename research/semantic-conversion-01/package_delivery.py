"""Codex, 2026-12-02: archive only the scoped, committed V2 deliverable."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


SCOPE = "research/semantic-conversion-01/"
NAME = "SEMANTIC_CONVERSION_01_V2_RESULT_2026-12-02.zip"
TEXT = {".py", ".md", ".json", ".txt", ".gitignore", ".gitattributes"}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def package(repo, build, sync, parent, overlay, split):
    receipt = json.loads(sync.read_text(encoding="utf-8-sig"))
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    if head != receipt["local_sha"] or head != receipt["remote_sha"] or not receipt["pr"]["url"]:
        raise ValueError("Sync receipt does not match archived HEAD")
    if git(repo, "status", "--porcelain", "--", SCOPE).strip():
        raise ValueError("Scope contains uncommitted changes")
    raw = git(repo, "archive", "--format=zip", "HEAD", SCOPE)
    result = build / NAME
    with ZipFile(BytesIO(raw)) as input_zip, ZipFile(result, "x", ZIP_DEFLATED) as archive:
        for member in input_zip.infolist():
            if member.is_dir():
                continue
            item = PurePosixPath(member.filename)
            if not member.filename.startswith(SCOPE) or (item.suffix not in TEXT and item.name not in TEXT):
                raise ValueError(f"invalid archive member: {member.filename}")
            archive.writestr(member.filename, input_zip.read(member))
        archive.writestr("REMOTE_VERIFICATION.json", json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        archive.writestr("SYNC_RECEIPT.md",
                         "# GitHub verification\n\n"
                         f"- Branch `{receipt['branch']}`\n"
                         f"- Local and remote SHA `{head}`\n"
                         f"- Verified base SHA `{receipt['base_sha']}`\n"
                         f"- [Pull request]({receipt['pr']['url']})\n"
                         f"- Scoped added files {receipt['pr']['changed_files']}\n"
                         f"- Unpushed commits {receipt['unpushed_commits']}\n")
    with result.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    verify_args = ["--parent", str(parent), "--overlay", str(overlay), "--split", str(split)]
    with ZipFile(result) as archive, tempfile.TemporaryDirectory(prefix="scv2-replay-", dir=build) as tmp:
        if archive.testzip() is not None:
            raise ValueError("CRC failed")
        sizes = len(archive.namelist())
        archive.extractall(tmp)
        extracted = Path(tmp) / SCOPE
        runner = shutil.which("python") if sys.platform == "win32" else sys.executable
        replay = subprocess.check_output(
            [runner, "-B", str(extracted / "verify_delivery.py"), *verify_args],
            cwd=extracted, text=True, encoding="utf-8")
        replay_data = json.loads(replay)
    response = {"zip": result.name, "sha256": sha, "bytes": result.stat().st_size,
                "entry_count": sizes, "crc": "PASS", "extracted_replay": replay_data,
                "local_sha": head, "remote_sha": receipt["remote_sha"], "pr": receipt["pr"]["url"]}
    result.with_suffix(".zip.sha256").write_text(f"{sha}  {result.name}\n", encoding="ascii")
    result.with_suffix(".verification.json").write_text(
        json.dumps(response, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return response


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for value in ("repo", "build", "sync", "parent", "overlay", "split"):
        cli.add_argument(f"--{value}", required=True, type=Path)
    arguments = cli.parse_args()
    print(json.dumps(package(arguments.repo, arguments.build, arguments.sync,
                             arguments.parent, arguments.overlay, arguments.split), ensure_ascii=False))
