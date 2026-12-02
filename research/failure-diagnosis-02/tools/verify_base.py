"""Codex, 2026-12-02. Verify the exact released bytes, private pins and current Git."""
from argparse import ArgumentParser
from pathlib import Path
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fda2.stream import sha256_file
from study_env import BUILD, HOME_DIR, locations


def verify(build, report, remote):
    pin = json.loads((HOME_DIR / "contracts/baseline.json").read_bytes())
    runtime = pin["release_manifest"]
    paths = locations(build)

    def check(path, expected):
        actual = sha256_file(path)
        if actual != expected:
            raise ValueError("release bytes differ: " + path.name)
        return {"bytes": path.stat().st_size, "sha256": actual}

    result = {"archive": check(paths["previous"] / pin["archive"], pin["archive_sha256"]),
              "archive_members_verified_in_r0": pin["verified_members"],
              "candidate_commit": runtime["candidate_commit"], "published_head": pin["published_head"],
              "w1_runtime": runtime["frozen_sl01_runtime"], "assets": {}, "runtime": {}, "upstream_pr": remote}
    if remote["headRefOid"] != pin["published_head"] or not remote["isDraft"]:
        raise ValueError("verified remote SL02 candidate differs")
    root = HOME_DIR.parents[1]
    git = lambda *args: subprocess.check_output(["git", "-C", str(root), *args], timeout=60)
    prefix = "research/semantic-learning-02/"
    for name, expected in runtime["runtime_and_replay_tools_sha256"].items():
        check(paths["app"] / name, expected)
        result["runtime"][name] = check(paths["freeze"] / "app" / name, expected)
        from hashlib import sha256
        actual_blob = sha256(git("show", f"{runtime['candidate_commit']}:{prefix}{name}")).hexdigest()
        if actual_blob != expected:
            raise ValueError("Git frozen file differs: " + name)
    for key, val in runtime["assets_sha256"].items():
        path = paths["fda"] / "frozen/checkpoint.json" if key == "w1" else paths[key]
        result["assets"][key] = check(path, val)
    result["assets"]["source_overlay"] = check(paths["source_overlay"], runtime["private_source_overlay_sha256"])
    result["assets"]["E3"] = check(paths["weights"], runtime["weights_sha256"])
    result["assets"]["historical_650_inputs"] = check(paths["freeze"] / "predict-only/inputs.jsonl",
                                                      runtime["blind"]["inputs_sha256"])
    result["assets"]["historical_650_refs"] = check(paths["freeze"] / "grading-only/references.jsonl",
                                                    runtime["blind"]["references_sha256"])
    before = str(root)
    result["head"] = git("rev-parse", "HEAD").decode().strip()
    result["worktree"] = before
    permitted = "research/failure-diagnosis-02/"
    changed = set(git("diff", "--name-only", pin["published_head"], "HEAD").decode().splitlines())
    if any(not path.startswith(permitted) for path in changed):
        raise ValueError("FDA02 branch changed frozen or production files")
    result["changed_outside_fda02"] = []
    result["status"] = "PASS"
    report.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    print("Exact runtime files, Git, and private asset SHA verified:", len(result["runtime"]), len(result["assets"]))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=BUILD)
    parser.add_argument("--pr", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    verify(args.build, args.report, json.loads(args.pr.read_bytes()))


if __name__ == "__main__":
    main()
