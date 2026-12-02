"""Hash the full physical acquisition directory and publish a per-source summary.

Codex, 2026-12-02. Archive-member paths that could identify speakers stay local.
"""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from inventory import fileinfo, write


def hash_archive(path):
    members, locked = [], 0
    with ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            if member.flag_bits & 1:
                locked += 1
                continue
            # Reading to EOF independently checks ZIP CRC and obtains the byte digest.
            with archive.open(member) as contents:
                members.append({"name": member.filename, "bytes": member.file_size,
                                "sha256": file_digest(contents, "sha256").hexdigest()})
    return {"verified_members": members, "encrypted_members": locked,
            "encrypted_member_note": "Checked separately by acquire_tongjiazi.py"
            if locked and "TONGJIAZI-CCL2023" in path.parts else None}


def run(root, private_output, public_output):
    raw = root / "build/semantic-resource-02/private/downloads"
    manifests, summaries = {}, {}
    for folder in sorted(raw.iterdir()):
        if not folder.is_dir():
            continue
        paths = [path for path in sorted(folder.rglob("*")) if path.is_file()]
        files = [fileinfo(path, root) for path in paths]
        zips, failures = {}, {}
        for path in paths:
            if path.suffix.lower() == ".zip":
                relative = path.relative_to(root).as_posix()
                try:
                    zips[relative] = hash_archive(path)
                except BadZipFile as error:
                    failures[relative] = str(error)
        manifests[folder.name] = {"physical_files": files, "zip_members": zips, "failed_zip_checks": failures}
        summaries[folder.name] = {"physical_files": len(files), "physical_bytes": sum(file["bytes"] for file in files),
                                  "zip_containers": len(zips), "failed_zip_checks": len(failures),
                                  "zip_members_crc_sha256_verified": sum(len(a["verified_members"]) for a in zips.values()),
                                  "separately_encrypted_zip_members": sum(a["encrypted_members"] for a in zips.values())}
    write(private_output, manifests)
    write(public_output, {"sources": summaries, "complete_local_manifest": fileinfo(private_output, root),
                         "physical_files": sum(s["physical_files"] for s in summaries.values()),
                         "physical_bytes": sum(s["physical_bytes"] for s in summaries.values())})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--private-output", type=Path, required=True)
    p.add_argument("--public-output", type=Path, required=True)
    args = p.parse_args()
    run(args.root.resolve(), args.private_output, args.public_output)
