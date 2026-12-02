"""Codex, 2026-12-02. Stage an ephemeral WSL CLI test without Windows mounts."""
import argparse
from pathlib import Path
import subprocess
import tarfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-files", type=Path, required=True)
    parser.add_argument("--packages", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stage")
    args = parser.parse_args()
    shell = Path(__file__).with_name("offline_transport.sh")
    with tarfile.open(args.archive, "x", format=tarfile.PAX_FORMAT) as archive:
        archive.add(shell, arcname="offline_transport.sh")
        archive.add(args.stage_files, arcname="prepared")
        archive.add(args.packages, arcname="packages")
    command = """set -euo pipefail
root=$(mktemp -d /tmp/ss01-bundle.XXXXXXXX)
cleanup(){ case "$root" in /tmp/ss01-bundle.*) find "$root" -depth -delete;; esac; }
trap cleanup EXIT
tar -xf - -C "$root"
bash "$root/offline_transport.sh" "$root/packages" "$root/prepared" "$1"
"""
    with args.archive.open("rb") as archive, args.out.open("xb") as output, \
            args.out.with_suffix(".stderr").open("xb") as error:
        child = subprocess.run([
            "wsl.exe", "-d", "ARLS-R03-Course-debian", "-u", "root", "--exec",
            "/bin/bash", "-c", command, "offline-transport", args.stage or "",
        ], stdin=archive, stdout=output, stderr=error, timeout=80)
    if child.returncode:
        raise SystemExit(child.returncode)


if __name__ == "__main__":
    main()
