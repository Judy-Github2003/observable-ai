"""Acquire reviewed, commit-pinned UD releases for local inventory only.

Codex, 2026-12-01. No upstream executable code is run.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
from zipfile import ZipFile

RELEASES = {
    "UD-CLASSICAL-CHINESE-TUECL": ("UD_Classical_Chinese-TueCL", "0d35ec4b78bba618ff621b63c57fe9542ab61240",
                                  "lzh_tuecl", "CC BY-SA 4.0", "lzh-Hant-literary"),
    "UD-CLASSICAL-CHINESE-KYOTO": ("UD_Classical_Chinese-Kyoto", "ce0a5837f4bc31e5b0fffb8da6a2fd079d18ded9",
                                   "lzh_kyoto", "CC BY-SA 4.0", "lzh-Hant-literary"),
    "UD-CHINESE-PUD": ("UD_Chinese-PUD", "49e46c3520fe412d6b9dc5f8fe43e65bfe423f0f",
                       "zh_pud", "CC BY-SA 3.0", "cmn-Hant-translated"),
    "UD-CHINESE-GSD": ("UD_Chinese-GSD", "666317e1b3030c18ecc19871367f6a98eb77b137",
                       "zh_gsd", "CC BY-SA 4.0", "cmn-Hant-written"),
}


def sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def record(path, project):
    return {"path": path.relative_to(project).as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)}


def dump(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False, sort_keys=True)
        stream.write("\n")


def safe_members(archive, expected_prefix, cap=500 << 20):
    """Validate all paths before any extraction, including unexpected case-fold aliases."""
    names = set()
    members = []
    total = 0
    for info in archive.infolist():
        name = PurePosixPath(info.filename)
        if (name.is_absolute() or not name.parts or name.parts[0] != expected_prefix
                or "\\" in info.filename or any(part in {"..", "."} or ":" in part or
                    part.rstrip(". ") != part for part in name.parts)
                or stat.S_ISLNK((info.external_attr >> 16) & 0xFFFF)):
            raise ValueError(f"unsafe package member: {info.filename}")
        folded = "/".join(part.casefold() for part in name.parts)
        if folded in names:
            raise ValueError(f"duplicate package member: {info.filename}")
        names.add(folded)
        if not info.is_dir():
            total += info.file_size
            members.append((info, name))
    if not members or total > cap:
        raise ValueError("unexpected extracted archive size")
    return members


def parse_conllu(path, split, output):
    counters = Counter()
    native_ids = set()
    labels, features = Counter(), Counter()
    document = None
    rows, comments = [], {}

    def emit():
        if not rows:
            return
        counters["sentences"] += 1
        rows_by_id = {}
        for fields in rows:
            if len(fields) != 10:
                counters["malformed_token_rows"] += 1
                continue
            native_id = fields[0]
            if native_id.isdigit():
                rows_by_id[native_id] = fields
                counters["words"] += 1
                labels[fields[7]] += 1
                features[fields[3]] += 1
                if fields[8] != "_":
                    counters["enhanced_word_lines"] += 1
            elif "-" in native_id:
                counters["multiword_surface_rows"] += 1
            elif "." in native_id:
                counters["empty_nodes"] += 1
            else:
                counters["malformed_token_id"] += 1
        for fields in rows_by_id.values():
            if fields[6] not in rows_by_id and fields[6] != "0":
                counters["missing_basic_head"] += 1
        sid = comments.get("sent_id")
        if sid in native_ids:
            counters["repeat_native_sent_id_in_file"] += 1
        if sid:
            native_ids.add(sid)
        else:
            counters["missing_native_sent_id"] += 1
        text = comments.get("text")
        if not text:
            counters["missing_original_text"] += 1
            return
        if document is not None:
            counters["sentences_with_native_document"] += 1
        data = {"text": text, "split": split, "sentence_id": sid, "document_id": document,
                "parallel_id": comments.get("parallel_id"),
                "forms": [fields[1] for fields in rows_by_id.values()],
                "lemmas": [fields[2] for fields in rows_by_id.values() if fields[2] != "_"]}
        output.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        counters["records_for_overlap"] += 1

    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            text = line.rstrip("\r\n")
            if not text:
                emit()
                rows, comments = [], {}
            elif text.startswith("#"):
                key, sep, value = text[1:].strip().partition(" = ")
                if sep:
                    comments[key] = value
                if key == "newdoc id" and sep:
                    document = value
                    counters["native_document_boundaries"] += 1
                if key == "newdoc" and not sep:
                    document = None
                    counters["unnamed_document_boundaries"] += 1
            else:
                rows.append(text.split("\t"))
        emit()
    return dict(counters), dict(labels), dict(features)


def acquire(identity, root):
    repo, commit, prefix, license_id, profile = RELEASES[identity]
    base = root / "build/semantic-resource-02/private"
    destination = base / "downloads" / identity
    destination.mkdir(parents=True, exist_ok=False)
    archive_path = destination / "repository.zip"
    url = f"https://codeload.github.com/UniversalDependencies/{repo}/zip/{commit}"
    result = subprocess.run(["curl.exe", "--fail", "--location", "--show-error", "--silent",
                             "--retry", "2", "--connect-timeout", "12", "--max-time", "100",
                             "--output", str(archive_path), url], text=True, capture_output=True, timeout=320)
    if result.returncode:
        raise OSError(f"curl {result.returncode}: {result.stderr.strip()}")
    if not archive_path.is_file() or archive_path.stat().st_size == 0:
        raise ValueError("empty archive")
    with ZipFile(archive_path) as archive:
        members = safe_members(archive, f"{repo}-{commit}")
        if archive.testzip():
            raise ValueError("archive CRC mismatch")
        license_blob = archive.read(f"{repo}-{commit}/LICENSE.txt")
        if b"ShareAlike" not in license_blob or (b"3.0" if "3.0" in license_id else b"4.0") not in license_blob:
            raise ValueError("bundled data license differs from the reviewed policy")
        for info, rel in members:
            path = destination.joinpath(*rel.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output)

    extracted = destination / f"{repo}-{commit}"
    tally, native_labels, native_forms = defaultdict(Counter), Counter(), Counter()
    overlap_path = base / "overlap" / f"{identity}.jsonl"
    overlap_path.parent.mkdir(parents=True, exist_ok=True)
    with overlap_path.open("x", encoding="utf-8", newline="\n") as overlap:
        for path in sorted(extracted.glob("*.conllu")):
            match = re.search(r"-ud-(train|test|dev)", path.name)
            if not match:
                raise ValueError(f"unknown native split for {path.name}")
            counts, labels, forms = parse_conllu(path, match[1].upper(), overlap)
            tally[match[1].upper()].update(counts)
            native_labels.update(labels)
            native_forms.update(forms)
    overall = Counter()
    for item in tally.values():
        overall.update(item)
    if not overall["sentences"]:
        raise ValueError("nothing parsed from confirmed archive")
    files = [record(path, root) for path in sorted(extracted.rglob("*")) if path.is_file()]
    receipt = {"resource_id": identity, "version": "r2.19", "commit": commit, "source_profile": profile,
               "download_url": url, "archive": record(archive_path, root), "crc_verified": True,
               "extracted_files": files, "extracted_file_count": len(files),
               "extracted_bytes": sum(row["bytes"] for row in files),
               "license_file": record(extracted / "LICENSE.txt", root), "data_license": license_id,
               "parsed": dict(overall), "split_counts": tally,
               "dependency_label_counts": native_labels, "upos_counts": native_forms,
               "local_overlap_projection": record(overlap_path, root)}
    dump(base / f"{identity}.receipt.json", receipt)
    print(identity, overall["sentences"], overall["words"], len(files), archive_path.stat().st_size)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("resource", choices=tuple(RELEASES))
    args = cli.parse_args()
    acquire(args.resource, args.root.resolve())


if __name__ == "__main__":
    main()
