"""Inspect the public author release for the Ancient Chinese Tongjiazi project.

Codex, 2026-12-01. Keep archives and individual records local.
"""
from argparse import ArgumentParser
from collections import Counter
import json
import re
from pathlib import Path, PurePosixPath
import shutil
import subprocess
from zipfile import ZipFile

from acquire_ud import dump, record, safe_members

ID = "TONGJIAZI-CCL2023"
REPO = "tongjiazi-resources"
PIN = "ac5273e854724ef33b8912e050afb984695a1065"
URL = f"https://codeload.github.com/frederick-wang/{REPO}/zip/{PIN}"


def acquire(root, reuse_archive=False):
    private = root / "build/semantic-resource-02/private"
    directory = private / "downloads" / ID
    directory.mkdir(parents=True, exist_ok=reuse_archive)
    archive_path = directory / "repository.zip"
    if not reuse_archive:
        subprocess.run(["curl.exe", "-fLsS", "--retry", "2", "--connect-timeout", "12",
                        "--max-time", "100", "--output", str(archive_path), URL], check=True, timeout=315)
    prefix = f"{REPO}-{PIN}"
    with ZipFile(archive_path) as archive:
        allowed = safe_members(archive, prefix)
        if archive.testzip() is not None or b"MIT" not in archive.read(f"{prefix}/LICENSE"):
            raise ValueError("archive or MIT statement changed")
        readme = archive.read(f"{prefix}/README.md").decode("utf-8")
        public_key = re.search(r"解压密码均为\s*`([A-Z_]{1,80})`", readme)
        if public_key is None:
            raise ValueError("official public README no longer supplies the archive key")
        password = public_key[1].encode("ascii")
        for item, name in allowed:
            file = directory.joinpath(*name.parts)
            file.parent.mkdir(parents=True, exist_ok=True)
            if reuse_archive and file.exists():
                if file.read_bytes() != archive.read(item):
                    raise ValueError(f"reused extracted member differs from its original archive: {name}")
                continue
            with archive.open(item) as src, file.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    extracted = directory / prefix
    summaries = {}
    overlap = private / "overlap" / f"{ID}.jsonl"
    overlap.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if reuse_archive and overlap.exists() and overlap.stat().st_size == 0 else "x"
    with overlap.open(mode, encoding="utf-8", newline="\n") as stream:
        for archive_path_inner in sorted(extracted.rglob("*.zip")):
            folder = archive_path_inner.with_suffix("")
            folder.mkdir(exist_ok=reuse_archive)
            with ZipFile(archive_path_inner) as archive:
                archive.setpassword(password)
                if archive.testzip() is not None or sum(item.file_size for item in archive.infolist()) > 60 << 20:
                    raise ValueError("inner archive failed integrity or size check")
                for item in archive.infolist():
                    path = PurePosixPath(item.filename)
                    if item.is_dir() or path.suffix not in {".jsonl",".json"} or path.parts[0] == "__MACOSX":
                        continue
                    if path.is_absolute() or any(part in {".",".."} or "\\" in part or ":" in part
                                                or part.rstrip(". ") != part for part in path.parts):
                        raise ValueError("unsafe nested corpus member")
                    output = folder / path.name
                    with archive.open(item) as src, output.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    fields = Counter()
                    count, malformed = 0, 0
                    with output.open(encoding="utf-8-sig") as source:
                        for line in source:
                            if not line.strip():
                                continue
                            obj = json.loads(line)
                            if not isinstance(obj, dict):
                                malformed += 1
                                continue
                            count += 1
                            fields.update(obj.keys())
                            if output.name == "corpus.jsonl":
                                text = (obj.get("文段") or obj.get("原文") or obj.get("语料") or obj.get("语料文本")
                                        or obj.get("text") or obj.get("文本"))
                                if isinstance(text, str) and text:
                                    projected = {"text": text, "split": "SOURCE_CORPUS",
                                                 "document_id": str(obj.get("出处") or obj.get("文献") or "")}
                                    stream.write(json.dumps(projected, ensure_ascii=False) + "\n")
                    summaries[f"{folder.name}/{output.name}"] = {
                        "records": count, "malformed": malformed, "field_names": sorted(fields)}
    files = [record(path, root) for path in sorted(extracted.rglob("*")) if path.is_file()]
    receipt = {"resource_id": ID, "version": PIN, "download_url": URL, "archive": record(archive_path, root),
               "data_license": "Project MIT (author's complete corpus/graph/evaluation project statement)",
               "crc_verified": True, "inner_archive_key_source": f"{prefix}/README.md (public publisher instructions)",
               "extracted_file_count": len(files), "extracted_files": files,
               "extracted_bytes": sum(x["bytes"] for x in files), "parsed": summaries,
               "local_overlap_projection": record(overlap, root)}
    dump(private / f"{ID}.receipt.json", receipt)
    print(ID, {file: row["records"] for file,row in summaries.items()})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--reuse-reviewed-archive", action="store_true")
    args = cli.parse_args()
    acquire(args.root.resolve(), args.reuse_reviewed_archive)
