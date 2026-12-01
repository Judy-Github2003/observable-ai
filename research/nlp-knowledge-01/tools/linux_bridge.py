"""Binary staging for the OS-isolated lexical study. Codex, 2026-12-01."""

import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile


HERE = Path(__file__).resolve().parent
SUPERVISOR = r"""
set -euo pipefail
umask 077
scratch=$(mktemp -d /tmp/nlpk01-transfer.XXXXXXXX)
cleanup() { case "$scratch" in /tmp/nlpk01-transfer.*) find "$scratch" -depth -delete;; esac; }
trap cleanup EXIT
tar -xf - -C "$scratch"
printf 'sealed-host-only-sentinel\n' > "$scratch/host-canary"
bash "$scratch/isolate.sh" "$scratch/debs" "$scratch/prepared" "$1" "$scratch/export" \
    "$scratch/host-canary" >&2
tar -cf - -C "$scratch/export" .
"""


def add_path(archive, source, destination):
    if source.is_symlink():
        raise ValueError("sandbox staging cannot contain symlinks")
    if source.is_file():
        archive.add(source, arcname=destination, recursive=False)
    elif source.is_dir():
        archive.add(source, arcname=destination, recursive=False)
        for path in sorted(source.iterdir()):
            add_path(archive, path, f"{destination}/{path.name}")
    else:
        raise ValueError(f"unsupported staged file {source}")


def archive_inputs(debs, stage):
    bundle = io.BytesIO()
    with tarfile.open(fileobj=bundle, mode="w") as archive:
        add_path(archive, HERE / "isolate.sh", "isolate.sh")
        for source in (debs, stage):
            add_path(archive, source, "debs" if source == debs else "prepared")
    return bundle.getvalue()


def export_contents(archive_bytes, out):
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as archive:
        files = []
        for entry in archive:
            path = out / entry.name
            if not path.resolve().is_relative_to(out) or entry.issym() or entry.islnk():
                raise ValueError("sandbox returned an unsafe export")
            if not (entry.isdir() or entry.isfile()):
                raise ValueError("sandbox returned an unsupported entry")
            if entry.isfile():
                files.append((path, entry))
        out.mkdir()
        for path, entry in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(entry) as stream:
                path.write_bytes(stream.read())


def run(debs, stage, phase, out, distro, audit_log):
    out = out.resolve()
    if out.exists():
        raise FileExistsError(out)
    invocation = ["wsl.exe", "-d", distro, "-u", "root", "--exec", "/bin/bash", "-c",
                  SUPERVISOR, "nlpk-transfer", phase]
    result = subprocess.run(invocation, input=archive_inputs(debs, stage),
                            capture_output=True, timeout=360, check=False)
    audit_log.write_bytes(result.stderr)
    if result.returncode:
        raise SystemExit(f"Isolated {phase} exited {result.returncode}; see local stderr receipt")
    namespace = re.search(rb"namespaces host=(net:\[\d+\]) guest=(net:\[\d+\])", result.stderr)
    if not namespace or namespace[1] == namespace[2]:
        raise RuntimeError("namespace separation missing from supervisor receipt")
    export_contents(result.stdout, out)
    isolation = json.loads((out / "isolation.json").read_bytes())
    isolation["namespace_separated"] = True
    (out / "isolation.json").write_text(json.dumps(isolation, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(isolation, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debs", type=Path, required=True)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--phase", choices=("probe", "teach", "evaluate"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--distro", default="ARLS-R03-Course-debian")
    parser.add_argument("--audit-log", type=Path, required=True)
    args = parser.parse_args()
    run(args.debs, args.stage, args.phase, args.out, args.distro, args.audit_log)


if __name__ == "__main__":
    main()
