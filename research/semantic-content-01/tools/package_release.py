"""Hash the scoped Git index and assemble a verifiable result archive.

Codex, 2026-12-01. No corpus material or prior experiment inputs are staged.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

SOURCE = "research/semantic-content-01"
REPLAY_DEPENDENCIES = (
    "research/semantic-foundation-01/sfo/aes.py",
    "research/semantic-foundation-01/sfo/catalogue.py",
    "research/semantic-foundation-01/sfo/inject.py",
    "research/semantic-foundation-01/sfo/runtime.py",
    "research/semantic-foundation-01/sfo/runtime_lexicon.py",
    "research/semantic-foundation-01/sfo/runtime_rules.py",
    "research/semantic-foundation-01/sfo/runtime_semantics.py",
    "research/semantic-foundation-01/tools/evaluate.py",
    "research/semantic-foundation-01/tools/source_projection.py",
    "research/semantic-foundation-01/tests/heldout.json",
    "research/semantic-foundation-01/evidence/BASELINE_INTEGRITY.json",
    "research/semantic-foundation-01/evidence/TEACHER_DEV_CONTROL.json",
    "research/semantic-foundation-01/evidence_registry.json",
    "research/semantic-foundation-01/treebank_manifest.json",
    "research/nlp-foundation-01/nlpir.py",
    "research/nlp-foundation-01/adapters/syntax.py",
    "research/nlp-foundation-01/resource_manifest.json",
    "research/nlp-knowledge-01/tools/linux_bridge.py",
    "research/nlp-knowledge-01/tools/isolate.sh",
    "research/nlp-knowledge-01/tools/isolated_student.py",
)
HASHES = "SHA256SUMS.txt"
NAME = "SEMANTIC_CONTENT_01_RESULT_2026-12-01.zip"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def digest(data):
    return sha256(data).hexdigest()


def scoped_index(repo):
    prefix = SOURCE + "/"
    paths = git(repo, "ls-files", "-z", "--", SOURCE).decode().split("\0")
    hashes = []
    for path in paths:
        if path and path != prefix + HASHES:
            hashes.append(f"{digest(git(repo, 'cat-file', 'blob', ':' + path))}  {path[len(prefix):]}")
    (repo / SOURCE / HASHES).write_bytes(("\n".join(hashes) + "\n").encode())


def package(repo, build):
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    branch = git(repo, "branch", "--show-current").decode().strip()
    if git(repo, "status", "--porcelain=v1", "--untracked-files=all").strip():
        raise ValueError("scoped publishing worktree must be clean")
    operations = build / "operations"
    remote = json.loads((operations / "REMOTE_RELEASE.json").read_bytes())
    if not (branch == "research/semantic-content-01" and remote["local_sha"] ==
            head == remote["remote_sha"] == remote["pr"]["headRefOid"]):
        raise ValueError("GitHub publish head did not match the clean local commit")
    if remote["pr"]["baseRefName"] != "research/semantic-foundation-01" or remote["pr"]["state"] != "OPEN":
        raise ValueError("incorrect PR base or state")
    target = build / NAME
    temporary = operations / (NAME + ".partial")
    if target.exists() or temporary.exists():
        raise FileExistsError(target)
    subprocess.run(["git", "-C", str(repo), "archive", "--format=zip", f"--output={temporary}", head, SOURCE,
                    *REPLAY_DEPENDENCIES], check=True)
    with zipfile.ZipFile(temporary, "a", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("DELIVERY.json", json.dumps(remote, ensure_ascii=False, indent=2) + "\n")
        archive.write(operations / "SYNC_RECEIPT.md", "SYNC_RECEIPT.md")
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC error")
        prefix = SOURCE + "/"
        checked = set()
        for row in archive.read(prefix + HASHES).decode().splitlines():
            expected, path = row.split("  ", 1)
            member = PurePosixPath(path)
            if member.is_absolute() or ".." in member.parts or "\\" in path:
                raise ValueError("unsafe archive entry")
            name = prefix + path
            if digest(archive.read(name)) != expected or name in checked:
                raise ValueError(f"archive checksum differs: {name}")
            checked.add(name)
        files = {name for name in archive.namelist() if not name.endswith("/")}
        for name in REPLAY_DEPENDENCIES:
            if digest(archive.read(name)) != digest(git(repo, "show", f"HEAD:{name}")):
                raise ValueError(f"inherited replay dependency differs: {name}")
            checked.add(name)
        if files != checked | {"DELIVERY.json", "SYNC_RECEIPT.md", prefix + HASHES}:
            raise ValueError("unexpected archive content")
        if any(name.endswith((".xml", ".tar.gz", ".jsonl", ".whl", ".conllu", ".sqlite", ".deb"))
               for name in files):
            raise ValueError("corpus, package or private data slipped into archive")
    temporary.rename(target)
    full_sha = digest(target.read_bytes())
    target.with_suffix(".zip.sha256").write_bytes(f"{full_sha}  {target.name}\n".encode())
    details = {"result": target.name, "sha256": full_sha, "verified_git_members": len(checked),
               "verified_inherited_replay_dependencies": len(REPLAY_DEPENDENCIES),
               "files": len(files), "crc_verified": True, "bytes": target.stat().st_size,
               "git_branch": branch, "git_commit": head, "remote_sha": remote["remote_sha"], "pr": remote["pr"]["url"]}
    target.with_suffix(".verification.json").write_bytes((json.dumps(details, indent=2) + "\n").encode())
    print(json.dumps(details, ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--index", action="store_true")
    args = parser.parse_args()
    if args.index:
        scoped_index(args.repo.resolve())
    else:
        package(args.repo.resolve(), args.build.resolve())


if __name__ == "__main__":
    main()

