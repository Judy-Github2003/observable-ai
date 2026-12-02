"""Codex, 2026-12-02. Prepare exact Git blobs for the isolated grading CLI."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

RUNTIME = (
    ("semantic-solver-02", "solver02"),
    ("semantic-solver-01", "solver01"),
    ("semantic-conversion-02", "scvc02"),
)


def sha(data):
    return sha256(data).hexdigest()


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--repo", type=Path, required=True)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--destination", type=Path, required=True)
    cli.add_argument("--native-db", type=Path)
    cli.add_argument("--weights", help="Git path of a frozen runtime configuration")
    args = cli.parse_args()

    def git(*command):
        return subprocess.check_output(["git", "-C", str(args.repo), *command], timeout=20)

    head = git("rev-parse", "--verify", args.commit + "^{commit}").decode().strip()
    app = args.destination / "app"
    app.mkdir(parents=True, exist_ok=False)
    entries = {}
    for project, package in RUNTIME:
        names = git("ls-tree", "-r", "--name-only", head, "research/" + project + "/" + package)
        for name in names.decode().splitlines():
            rel = Path(name).relative_to("research/" + project)
            if rel.suffix not in {".py", ".json"}:
                continue
            text = git("show", head + ":" + name)
            out = app / rel
            out.parent.mkdir(exist_ok=True, parents=True)
            out.write_bytes(text)
            entries[str(rel).replace("\\", "/")] = sha(text)
    runner = git("show", head + ":research/semantic-solver-02/evaluation/offline_probe.py")
    (app / "offline_transport.py").write_bytes(runner)
    entries["offline_transport.py"] = sha(runner)
    if args.weights:
        weights = git("show", head + ":" + args.weights)
        (app / "runtime-weights.json").write_bytes(weights)
        entries["runtime-weights.json"] = sha(weights)
    sources = {}
    if args.native_db:
        store = args.destination / "state"
        store.mkdir()
        native = store / "native-observations.sqlite"
        shutil.copy2(args.native_db, native)
        sources["native-observations.sqlite"] = sha(native.read_bytes())
    print(json.dumps({"commit": head, "runtime_sha256": entries, "assets_sha256": sources},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
