"""Retrieve manifest-pinned official files into the local raw store. Codex, 2026-12-01."""

import argparse
from contextlib import ExitStack
import gzip
import shutil
import tarfile
import zipfile
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from convert import HERE, load_manifest, pinned_path, sha256


# GitHub's two asset hosts are official delivery infrastructure.
GITHUB_HOSTS = {"github.com", "api.github.com", "codeload.github.com",
                "raw.githubusercontent.com", "release-assets.githubusercontent.com",
                "objects.githubusercontent.com"}


class OfficialRedirects(HTTPRedirectHandler):
    def __init__(self, initial, allowed):
        self.hosts = {initial, *allowed}

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.hostname not in self.hosts:
            raise ValueError(f"unapproved redirect destination: {url.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, target, allowed):
    origin = urlsplit(url)
    if origin.scheme != "https" or origin.username or not origin.hostname:
        raise ValueError("official retrieval requires a credential-free HTTPS URL")
    hosts = {*allowed}
    if origin.hostname in GITHUB_HOSTS:
        hosts.update(GITHUB_HOSTS)
    opener = build_opener(OfficialRedirects(origin.hostname, hosts))
    request = Request(url, headers={"User-Agent": "Observable-AI-NLP-Foundation/1.0"})
    with opener.open(request, timeout=45) as response:
        shutil.copyfileobj(response, target)


def copy_member(archive, member, destination):
    if isinstance(archive, zipfile.ZipFile):
        if archive.getinfo(member).is_dir():
            raise ValueError("archive member is a directory")
        with archive.open(member) as stream:
            shutil.copyfileobj(stream, destination)
    elif isinstance(archive, tarfile.TarFile):
        metadata = archive.getmember(member)
        if not metadata.isfile():
            raise ValueError("archive member is not a regular file")
        with archive.extractfile(metadata) as stream:
            shutil.copyfileobj(stream, destination)
    elif member == "@gzip":
        with gzip.open(archive, "rb") as stream:
            shutil.copyfileobj(stream, destination)
    else:
        raise ValueError(f"unsupported archive: {archive.name}")


def fetch_source(source, raw):
    files = source["files"]
    unresolved = []
    # Download archives/direct files before pulling specific regular members.
    by_path = {file["path"]: file for file in files}
    archives = {}
    with ExitStack() as opened:
        for file in sorted(files, key=lambda entry: bool(entry.get("archive_path"))):
            destination = (raw / file["path"]).resolve()
            if not destination.is_relative_to(raw) or Path(file["path"]).is_absolute():
                raise ValueError(f"unsafe raw path: {file['path']}")
            if destination.is_file():
                pinned_path(raw, file)
                continue
            url = file.get("url") or file.get("download_url")
            member = file.get("archive_member")
            if not url and not member:
                unresolved.append(file["path"])
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
                temporary = Path(stream.name)
                try:
                    if member:
                        archive_name = file["archive_path"]
                        if archive_name not in archives:
                            archive = pinned_path(raw, by_path[archive_name])
                            if zipfile.is_zipfile(archive):
                                archive = opened.enter_context(zipfile.ZipFile(archive))
                            elif tarfile.is_tarfile(archive):
                                archive = opened.enter_context(tarfile.open(archive, "r:*"))
                            archives[archive_name] = archive
                        copy_member(archives[archive_name], member, stream)
                    else:
                        download(url, stream, file.get("redirect_hosts", []))
                except BaseException:
                    stream.close()
                    temporary.unlink()
                    raise
            try:
                if temporary.stat().st_size != file["bytes"] or sha256(temporary) != file["sha256"]:
                    raise ValueError(f"official bytes differ from pin: {file['path']}")
                if destination.exists():
                    raise FileExistsError(f"another process populated {file['path']}")
                temporary.replace(destination)
                print(file["path"], flush=True)
            finally:
                temporary.unlink(missing_ok=True)
    if unresolved:
        raise ValueError(f"see official retrieval steps for {unresolved!r}")


def fetch(manifest, raw, selected=()):
    raw = raw.resolve()
    sources = load_manifest(manifest)
    if set(selected) - {entry["source_id"] for entry in sources}:
        raise ValueError("unknown selected source")
    failed = []
    for source in sources:
        identifier = source["source_id"]
        if selected and identifier not in selected:
            continue
        if not source["files"]:
            print(f"{identifier}: {source['access_status']}", flush=True)
            continue
        try:
            fetch_source(source, raw)
        except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile) as error:
            failed.append(identifier)
            print(f"{identifier}: FAILED ({type(error).__name__}: {error})", flush=True)
    if failed:
        raise SystemExit(f"official retrieval did not complete for {', '.join(failed)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=HERE / "resource_manifest.json")
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--source", action="append", default=[])
    args = parser.parse_args()
    fetch(args.manifest, args.raw, args.source)


if __name__ == "__main__":
    main()
