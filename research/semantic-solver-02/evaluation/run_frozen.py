"""Codex, 2026-12-02. Export frozen Git blobs and run label-free sealed prediction."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SS01 = "1a855047e7f4d06665fb0da03facd849741555e1"
SCVC02 = "0dd06b1bce68ab4f7430154018fb59034387aea4"
TASK = "research/semantic-solver-02"


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def text_hash(text):
    return sha256(text).hexdigest()


def git(repo, *values):
    return subprocess.check_output(["git", "-C", str(repo), *values], timeout=45)


def choose_python():
    if sys.platform == "win32":
        known_core = Path(sys.executable) / "bin/python.exe"
        # LibreOffice's launcher sets PYTHONHOME. Run the normal executable
        # from PATH where needed to keep the appropriate interpreter contract.
        which = shutil.which("python")
        return (which if which else str(known_core))
    return sys.executable


def export(repo, commit, case_file, weights_file, run, release):
    if git(repo, "rev-parse", commit).decode().strip() != commit:
        raise ValueError("pass the full frozen candidate commit")
    git(repo, "merge-base", "--is-ancestor", SS01, commit)
    current = release.get("candidate_git_sha", release.get("runtime_commit", release.get("commit_sha")))
    if current and current != commit:
        raise ValueError("runtime commit differs from release manifest")
    hashes = {}
    for pinned, paths in (
        (commit, [TASK + "/solver02", TASK + "/evaluation/replay.py"]),
        (SS01, ["research/semantic-solver-01/solver01"]),
        (SCVC02, ["research/semantic-conversion-02/scvc02"]),
    ):
        files = git(repo, "ls-tree", "-r", "--name-only", pinned, "--", *paths).decode().splitlines()
        if not files or any(not name.endswith(".py") and name != TASK + "/solver02/weights.json" for name in files):
            raise ValueError("frozen runtime scope has unexpected files")
        for name in files:
            raw = git(repo, "show", f"{pinned}:{name}")
            hashes[name] = text_hash(raw)
            path = run / "snapshot" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(raw)
    declared = release.get("runtime_blob_sha256", release.get("files_sha256", release.get("files")))
    if not isinstance(declared, dict):
        raise ValueError("release manifest must identify frozen source blob hashes")
    seen = set()
    for name, expected in declared.items():
        if name.startswith("solver02/"):
            name = TASK + "/" + name
        elif name.startswith("semantic-solver-02/"):
            name = "research/" + name
        if not name.startswith(TASK + "/solver02/"):
            continue
        if isinstance(expected, dict):
            expected = expected.get("sha256")
        if hashes.get(name) != expected:
            raise ValueError("runtime blob hash mismatch")
        seen.add(name)
    runtime = {name for name in hashes if name.startswith(TASK + "/solver02/")}
    if not runtime or not runtime <= seen:
        raise ValueError("runtime source SHA mapping incomplete")
    stage = run / "stage"
    stage.mkdir()
    copied = stage / "inputs.jsonl"
    shutil.copyfile(case_file, copied)
    boxed_weights = stage / "weights.json"
    shutil.copyfile(weights_file, boxed_weights)
    known_weights = release.get("weights_sha256")
    if isinstance(known_weights, str) and digest(boxed_weights) != known_weights:
        raise ValueError("frozen weights hash mismatch")
    return copied, boxed_weights, hashes


def execute(args, run, case_file, model_weights, arm):
    entry = run / "snapshot" / TASK / "evaluation/replay.py"
    out = run / f"{arm}.jsonl"
    env = os.environ.copy()
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)
    options = ["--input", str(case_file), "--output", str(out), "--arm", arm, "--route", "b",
               "--stages", "--budget", str(args.budget)]
    if args.trace:
        options.append("--trace")
    if arm in {"learned", "hybrid"}:
        options.extend(("--weights", str(model_weights)))
    for flag, path in (("--source", args.source), ("--overlay", args.overlay),
                       ("--context-overlay", args.context_overlay)):
        if path is not None:
            options.extend((flag, str(path.resolve(strict=True))))
    with (run / f"{arm}.stdout").open("xb") as stdout, (run / f"{arm}.stderr").open("xb") as stderr:
        result = subprocess.run([choose_python(), "-B", "-X", "utf8", str(entry), *options],
                                cwd=run / "stage", env=env, check=False,
                                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=args.timeout)
    if result.returncode:
        raise RuntimeError(f"{arm} failed with exit code {result.returncode}; see private logs")
    receipt = json.loads(out.with_suffix(".run.json").read_bytes())
    if (receipt.get("input_sha256") != digest(case_file)
            or receipt.get("answer_sha256", receipt.get("answers_sha256")) != digest(out)):
        raise RuntimeError("frozen runner hash not bound to staged bytes")
    return {"arm": arm, "output_name": out.name, "answer_sha256": digest(out),
            "source_arguments_read_only": args.source is not None, "receipt": receipt}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("repo", "run", "custody", "weights", "release", "source", "overlay", "context-overlay"):
        p.add_argument("--" + name, type=Path, required=name in {"repo", "run", "custody", "weights", "release"})
    p.add_argument("--commit", required=True)
    p.add_argument("--arms", nargs="+", default=("baseline", "hybrid"))
    p.add_argument("--trace", action="store_true")
    p.add_argument("--budget", default=2048, type=int)
    p.add_argument("--timeout", default=900, type=int)
    args = p.parse_args()
    if len(set(args.arms)) != len(args.arms) or any(a not in {"baseline", "strict", "hybrid", "learned"} for a in args.arms):
        raise ValueError("unsupported or repeated sealed arm")
    run = args.run.resolve()
    run.mkdir(exist_ok=False)
    custody = json.loads((args.custody / "PUBLIC_CUSTODY.json").read_bytes())
    release = json.loads(args.release.read_bytes())
    case_file = args.custody / "inputs.jsonl"
    if digest(case_file) != custody["hashes"]["inputs.jsonl"]:
        raise ValueError("sealed input hash mismatch")
    inputs, weights, sources = export(args.repo, args.commit, case_file, args.weights, run, release)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {arm: pool.submit(execute, args, run, inputs, weights, arm) for arm in args.arms}
        answers = {arm: job.result() for arm, job in jobs.items()}
    receipt = {"candidate_commit": args.commit, "baseline_ss01": SS01, "baseline_scvc02": SCVC02,
               "input_sha256": digest(inputs), "weights_sha256": digest(weights),
               "source_scope_blob_hashes": sources, "execution_access":
                   "Prediction process invoked only with staged inputs, frozen weights, and immutable local source paths. "
                   "Host process with Python socket audit, not OS filesystem or kernel isolation.",
               "arms": answers}
    with (run / "REPLAY_RECEIPT.json").open("x", encoding="utf-8") as output:
        json.dump(receipt, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps({"candidate_commit": args.commit, "input_sha256": digest(inputs),
                      "weights_sha256": digest(weights),
                      "arms": {name: item["answer_sha256"] for name, item in answers.items()}},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
