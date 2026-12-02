"""Codex, 2026-12-02. Run the frozen historically approved comparators in a separate process."""
from argparse import ArgumentParser
from pathlib import Path
from shutil import which
import os
import subprocess
import sys

from common import assets, checksum, read


def grade(args):
    release, paths = assets(args.build)
    previous = args.build / "semantic-learning-02/worktree/research/semantic-learning-01/evaluation/score_frozen.py"
    receipt = read(args.build / "semantic-learning-02/private/final-replays/SEALED_SCORE.json")
    if checksum(previous) != receipt["score_frozen_sha256"]:
        raise ValueError("Frozen history comparator differs")
    if args.profile == "history650" and checksum(args.labels) != receipt["reference_sha256"]:
        raise ValueError("Frozen history references differ")
    mode = receipt["mode"] if args.profile == "history650" else "legacy"
    launcher = sys.executable if Path(sys.executable).is_file() else which("python")
    if not launcher:
        raise RuntimeError("No Python executable")
    cmd = [launcher, "-B", "-X", "utf8", str(release / "app/tools/grade_research.py"),
           "--fda", str(paths["fda"]), "--old-score", str(previous),
           "--mode", mode, "--references", str(args.labels.resolve()),
           "--expected-reference-sha256", checksum(args.labels),
           "--out", str(args.out.resolve())]
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    for name, realm in args.arm:
        folder = Path(realm).resolve()
        predictions = sorted(folder.glob("pred-*.jsonl.gz"))
        if not predictions:
            raise FileNotFoundError("No prediction shards in specified arm")
        cmd.extend(("--arm", name, *map(str,predictions)))
    subprocess.run(cmd, cwd=release / "app", env=env, timeout=240, check=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for opt in ("build", "labels", "out"):
        p.add_argument("--" + opt, type=Path, required=True)
    p.add_argument("--profile", choices=("history650","history770","dialogue309"), required=True)
    p.add_argument("--arm", nargs=2, action="append", required=True)
    grade(p.parse_args())
