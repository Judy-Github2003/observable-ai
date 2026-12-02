"""Codex, 2026-12-02: archive verified scoped source and safe aggregates, then replay them."""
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

SCOPE = "research/semantic-conversion-02/"
RESULT = "SEMANTIC_CONVERSION_02_R03_RESULT_2026-12-02.zip"
FORMATS = {".py", ".md", ".json", ".txt"}
DOTFILES = {".gitattributes", ".gitignore"}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def pack(args):
    sync = json.loads(args.sync.read_text(encoding="utf-8-sig"))
    head = git(args.repo, "rev-parse", "HEAD").decode().strip()
    if sync["local_sha"] != head or sync["remote_sha"] != head or sync["pr"]["head_sha"] != head:
        raise ValueError("published SHA and archive HEAD differ")
    if git(args.repo, "status", "--porcelain", "--", SCOPE).strip():
        raise ValueError("task worktree is dirty")
    archive_path = args.build / RESULT
    with ZipFile(BytesIO(git(args.repo, "archive", "--format=zip", "HEAD", SCOPE))) as source:
        with ZipFile(archive_path, "x", ZIP_DEFLATED) as result:
            for name in source.namelist():
                if name.endswith("/"):
                    continue
                path = PurePosixPath(name)
                if not name.startswith(SCOPE) or (".." in path.parts):
                    raise ValueError(f"outside package scope: {name}")
                if (path.name not in DOTFILES and path.suffix not in FORMATS
                        and name != SCOPE + "evidence/dev_probes.jsonl"):
                    raise ValueError(f"private or unrecognized file: {name}")
                result.writestr(name, source.read(name))
            result.writestr("PUBLISH_RECEIPT.json", json.dumps(sync, indent=2, ensure_ascii=False) + "\n")
            result.writestr("SYNC_RECEIPT.md", "# GitHub publish receipt\n\n"
                            f"- Branch {sync['branch']}\n- Local and remote SHA {head}\n"
                            f"- Base SHA {sync['pr']['base_sha']}\n"
                            f"- [Pull request]({sync['pr']['url']})\n"
                            f"- Working tree at verification clean. Unpushed commits 0.\n")
    with ZipFile(archive_path) as archive, tempfile.TemporaryDirectory(prefix="scvc02-replay-", dir=args.build) as folder:
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC mismatched")
        entries = len(archive.namelist())
        archive.extractall(folder)
        implementation = Path(folder) / SCOPE
        python = shutil.which("python") if sys.platform == "win32" else sys.executable
        replay = subprocess.check_output(
            [python, "-B", "-X", "utf8", "verify_delivery.py",
             "--parent", str(args.parent), "--overlay", str(args.overlay), "--context", str(args.context)],
            cwd=implementation, encoding="utf-8")
    with archive_path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    receipt = {"archive": archive_path.name, "bytes": archive_path.stat().st_size, "entries": entries,
               "sha256": digest, "crc": "PASS", "clean_replay": json.loads(replay), "git": sync}
    archive_path.with_suffix(".zip.sha256").write_text(f"{digest}  {archive_path.name}\n", encoding="ascii")
    archive_path.with_suffix(".verification.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("repo", "build", "sync", "parent", "overlay", "context"):
        p.add_argument("--" + field, type=Path, required=True)
    print(json.dumps(pack(p.parse_args()), ensure_ascii=False))
