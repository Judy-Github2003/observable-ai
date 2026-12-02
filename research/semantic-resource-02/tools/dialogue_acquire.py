"""Codex, 2026-12-01. Acquire pinned, licensed dialogue transcript releases."""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import time
import urllib.request
from zipfile import ZipFile


UPSTREAMS = {
    "CROSSWOZ": (
        "thu-coai/CrossWOZ/df82c9fdff91b9b130f2d6b89110d3870ba6260e",
        {
            "LICENSE": (11357, "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64"),
            "data/crosswoz/train.json.zip": (13624132, "57eb9cbd004a2e59f301f9e1bdc5500ddf2a98ef"),
            "data/crosswoz/val.json.zip": (1368203, "6de13a813f308802dab90d851132a17bc5064a73"),
            "data/crosswoz/test.json.zip": (1367462, "5408e20adcc61347533b5ab1fa9ca4e65f269743"),
        },
    ),
    "HKCANCOR": (
        "fcbond/hkcancor/39aeadf920e0b5ca93d0ad7792c59e740e7bdd65",
        {
            "data/LICENSE": (15037, "1f4f70460c48bf8086a429cc96f8b8d434f5800f"),
            "data/README": (1143, "90c7a50d5ad257ddbddce51fe8ad4c4721343f47"),
            "data/hkcancor-utf8.zip": (961514, "bb5f033358da450b70e8c287bbfeccdf022ed046"),
        },
    ),
    "AS-SRL": (
        "fangfang123gh/SpeechSRL/000c985a968580588176e383dd4767c2d7b2b2ab",
        {
            "LICENSE": (11357, "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64"),
            "data/aishell_srl/aishell_srl_train_data_audio.json": (3615073, "ae6fdb1f8f869ec7f61dfdadd4c09bdcc0756aa8"),
            "data/aishell_srl/aishell_srl_dev_data_audio.json": (230697, "ab0d7c4ff2810062e78918045890e807cfd9754f"),
            "data/aishell_srl/aishell_srl_test_data_audio.json": (490282, "ba5d16689b12af4e6d5e731b09718e56f76b53f4"),
        },
    ),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def acquire(root, resource, source_path, size, blob_sha):
    url = f"https://raw.githubusercontent.com/{UPSTREAMS[resource][0]}/{source_path}"
    destination = root / "downloads" / resource / Path(source_path).name
    destination.parent.mkdir(parents=True, exist_ok=True)
    status = "LOCAL_REUSED"
    if destination.exists():
        if destination.stat().st_size != size:
            raise ValueError(f"Existing asset differs from pinned upstream size: {destination.name}")
        payload = destination.read_bytes()
    else:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=20) as response:
                    payload = response.read(size + 1)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(1 + attempt)
        if len(payload) != size:
            raise ValueError(f"{source_path} byte count {len(payload)} != {size}")
        status = "DOWNLOADED"
    # GitHub trees supply the publisher's Git object IDs independently of
    # the bytes consumed above. Preserve SHA-256 for our local file receipts.
    blob = hashlib.sha1(f"blob {size}\0".encode("ascii"), usedforsecurity=False)
    blob.update(payload)
    if blob.hexdigest() != blob_sha:
        raise ValueError(f"Content disagrees with pinned upstream Git blob: {source_path}")
    if status == "DOWNLOADED":
        with destination.open("xb") as stream:
            stream.write(payload)
    receipt = {
        "resource_id": resource,
        "path": destination.relative_to(root.parent).as_posix(),
        "status": status,
        "url": url,
        "bytes": size,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "verified_upstream_git_blob_id": blob_sha,
    }
    if destination.suffix == ".zip":
        with ZipFile(destination) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"Failed CRC check: {destination.name}")
            receipt["archive_members"] = len(archive.infolist())
            receipt["archive_uncompressed_bytes"] = sum(item.file_size for item in archive.infolist())
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_root", type=Path)
    parser.add_argument("resources", nargs="*", choices=UPSTREAMS)
    args = parser.parse_args()
    results = []
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        futures = {}
        for resource in args.resources or UPSTREAMS:
            for source_path, (byte_count, blob_sha) in UPSTREAMS[resource][1].items():
                future = executor.submit(acquire, args.private_root, resource, source_path, byte_count, blob_sha)
                futures[future] = resource, source_path
        for future in concurrent.futures.as_completed(futures):
            try:
                results.append(future.result())
            except (OSError, ValueError) as exc:
                resource, source_path = futures[future]
                failures.append({"resource_id": resource, "upstream_path": source_path, "error": str(exc)})
    print(json.dumps({"files": sorted(results, key=lambda row: row["path"]), "errors": failures}, indent=2))
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
