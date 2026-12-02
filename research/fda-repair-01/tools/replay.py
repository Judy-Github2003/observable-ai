"""Codex, 2026-12-02. Assemble positional copy-only patches and run the frozen SL02 replay."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copytree, which
from time import perf_counter
import os
import subprocess
import sys

from common import TASK, assets, checksum, read, save


ARMS = {"E3": (), "T1": ("t1",), "T2": ("t2",), "B": ("t1", "t2"), "B-off": ()}
ALLOWED = {"source_frames.py", "source_specs.py", "nominal.py", "nominal_lexical.py", "events.py"}
NEW_MODULES = {"source_role_repair.py"}


def stage(frozen_app, out, arm):
    target = out / "app"
    copytree(frozen_app, target, ignore=lambda _path, names: [name for name in names if name == "__pycache__"])
    updated = {}
    for family in ARMS[arm]:
        root = TASK / "patches" / family
        found = list(root.rglob("*.py"))
        if not found:
            raise ValueError("Frozen patch missing for " + family)
        for patch in found:
            relative = patch.relative_to(root)
            if len(relative.parts) != 2 or relative.parts[0] != "sl02" or relative.name not in ALLOWED | NEW_MODULES:
                raise ValueError("Patch file outside the SL02 repair surface")
            name = relative.as_posix()
            installed = target / relative
            if name in updated or (not installed.is_file() and relative.name not in NEW_MODULES):
                raise ValueError("Conflicting or unexpected file in staged arm")
            before = checksum(installed) if installed.is_file() else None
            installed.write_bytes(patch.read_bytes())
            updated[name] = {"group": family, "before": before, "after": checksum(installed)}
    return target, updated


def run(args):
    args.inputs = args.inputs.resolve(strict=True)
    args.out = args.out.absolute()
    args.build = args.build.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    release, locations = assets(args.build)
    app, patch = stage(release / "app", args.out, args.arm)
    weights = args.weights or (args.build / "semantic-learning-02/private/training/epoch3.json"
                               if args.profile == "native" else locations["weights"])
    locations["weights"] = weights.resolve(strict=True)
    launcher = sys.executable if Path(sys.executable).is_file() else which("python")
    if launcher is None:
        raise RuntimeError("Cannot start isolated Python runner")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    common = [launcher, "-B", "-X", "utf8", "tools/run_research.py", "--arm", "ABCD",
              "--route", "b", "--inputs", str(args.inputs), "--run", args.arm + "-" + args.profile]
    for field, path in locations.items():
        common.extend(("--" + field.replace("_", "-"), str(path)))
    if args.profile == "native":
        common += ["--budget", "768", "--cap", "2800", "--training-capture", "--no-knowledge"]
    else:
        common += ["--budget", "2048", "--cap", "2400", "--historical-trace"]
        if args.profile == "local-exam":
            common += ["--training-capture"]
    started = perf_counter()

    def replay(index):
        dst = args.out / f"pred-{index}.jsonl.gz"
        with (args.out / f"pred-{index}.log").open("xb") as log:
            p = subprocess.run([*common, "--out", str(dst), "--shard", str(index), "--shards", str(args.shards)],
                               cwd=app, stdout=log, stderr=subprocess.STDOUT, env=env,
                               timeout=args.timeout, check=False)
        if p.returncode:
            raise RuntimeError(f"Frozen runner shard {index} exited {p.returncode}; see private log")
        receipt = read(dst.with_name(dst.name + ".receipt.json"))
        if checksum(dst) != receipt["prediction_sha256"] or receipt["socket_attempts"]:
            raise ValueError("Prediction receipt or isolation failed")
        return receipt

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        records = list(pool.map(replay, range(args.shards)))
    result = {"status": "PASS", "arm": args.arm, "profile": args.profile, "sources": patch,
              "input_sha256": checksum(args.inputs), "weights_sha256": checksum(weights),
              "predictions": records, "cases": sum(item["cases"] for item in records),
              "wall_seconds": perf_counter() - started,
              "oracle_or_labels_supplied_to_runner": False,
              "input_contract": "prompt-only args; shared filesystem process access was not OS-restricted"}
    save(args.out / "REPLAY_RECEIPT.json", result)
    print(args.arm, args.profile, result["cases"], round(result["wall_seconds"], 2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for option in ("build", "inputs", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--profile", choices=("native", "natural", "local-exam"), required=True)
    parser.add_argument("--arm", choices=ARMS, required=True)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=720)
    run(parser.parse_args())
