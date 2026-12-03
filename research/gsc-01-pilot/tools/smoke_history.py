"""Default-route historical regression spot-check (24 structure + 39 dialogue + hash/diff audit).

Author: Antigravity (Gemini 4 Neon), 2026-12-03.
Reason: fulfill GSC01_FDA04A_PILOT_TASK.md §6 by actually replaying >=20 frozen
structure cases (24 from published.A.inputs.jsonl via frozen SSE-02 L5) and >=10
frozen dialogue cases (all 39 from legacy39/PROMPTS.private.jsonl via untouched E3
default route), comparing exact per-case outputs against archived frozen baselines,
verifying SHA-256 of frozen SSE-02 sources/assets, and checking git diff against
frozen commit fe99036110945e150d67592b9d83836cbd6248ea. This is a bounded spot-check,
NOT a full 2030/770 regression claim.
"""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
from shutil import which
import gzip
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parents[1]
BASE_COMMIT = "fe99036110945e150d67592b9d83836cbd6248ea"
SSE02_DIR = HERE.parent / "sse-02-lexical"
sys.path.insert(0, str(SSE02_DIR))


def fsha(path):
    with Path(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def load_gz_by_id(paths):
    out = {}
    for p in paths:
        with gzip.open(p, "rt", encoding="utf-8-sig") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                out[r["id"]] = r
    return out


def check_structure_24(build_dir, out_dir):
    from sse02.runtime import open_environment, predict as sse02_predict

    inp_path = build_dir / "stcn01r/private/panels/published.A.inputs.jsonl"
    frozen_pred_path = build_dir / "sse02/private/history-final-24-A.jsonl.gz"
    frozen_rows = load_gz_by_id([frozen_pred_path])

    replay_path = out_dir / "structure24.replay.jsonl.gz"
    matched_trace = 0
    matched_adm = 0
    diffs = []
    with open_environment(
        build_dir,
        lex_index=build_dir / "sse02/private/lexical.sqlite",
        pos_model=build_dir / "sse02/private/pos-fit/POS_WEIGHTS.json",
        valency=build_dir / "sse02/private/valency.json",
    ) as env:
        with inp_path.open("r", encoding="utf-8-sig") as src, gzip.open(replay_path, "wt", encoding="utf-8") as dst:
            for line in src:
                if not line.strip():
                    continue
                row = json.loads(line)
                res = sse02_predict(row, env, arm="A", profile="L5", observe=False)
                dst.write(json.dumps(res, ensure_ascii=False, separators=(",", ":")) + "\n")
                old = frozen_rows[row["id"]]
                if res["trace_id"] == old["trace_id"]:
                    matched_trace += 1
                else:
                    diffs.append({"id": row["id"], "old_trace": old["trace_id"], "new_trace": res["trace_id"]})
                if res["admission"] == old["admission"]:
                    matched_adm += 1

    return {
        "panel": "published-24-A (frozen SSE-02 L5 default route)",
        "cases": len(frozen_rows),
        "exact_trace_id_match": matched_trace,
        "exact_admission_match": matched_adm,
        "diffs": diffs,
        "input_sha256": fsha(inp_path),
        "frozen_baseline_sha256": fsha(frozen_pred_path),
        "pass": matched_trace == len(frozen_rows) and len(frozen_rows) >= 20,
    }


def check_dialogue_39(build_dir, out_dir):
    replay_script = build_dir / "fda-repair-01/worktree/research/fda-repair-01/tools/replay.py"
    prompts = build_dir / "fda-repair-01/private/legacy39/PROMPTS.private.jsonl"
    frozen_dir = build_dir / "fda-repair-01/private/legacy39/E3"
    live_dir = out_dir / "dialogue39-replay"
    if not live_dir.exists():
        launcher = sys.executable if Path(sys.executable).is_file() else (which("python") or which("python3"))
        subprocess.run(
            [launcher, "-B", "-X", "utf8", str(replay_script),
             "--build", str(build_dir), "--inputs", str(prompts),
             "--out", str(live_dir), "--arm", "E3", "--profile", "natural",
             "--shards", "2", "--workers", "2"],
            check=True, timeout=180,
        )
    old_rows = load_gz_by_id(sorted(frozen_dir.glob("pred-*.jsonl.gz")))
    new_rows = load_gz_by_id(sorted(live_dir.glob("pred-*.jsonl.gz")))
    if old_rows.keys() != new_rows.keys():
        raise ValueError("dialogue39 case IDs differ")
    equal = sum(1 for cid in old_rows if old_rows[cid]["turns"] == new_rows[cid]["turns"])
    turns = sum(len(v["turns"]) for v in old_rows.values())
    return {
        "panel": "legacy39 E3 natural default route (spot-check >=10; all 39 replayed)",
        "cases": len(old_rows),
        "turns": turns,
        "exact_turn_by_turn_match": equal,
        "diffs": len(old_rows) - equal,
        "input_sha256": fsha(prompts),
        "pass": equal == len(old_rows) and len(old_rows) >= 10,
    }


def check_frozen_hashes_and_git(repo_dir, build_dir):
    # Verify frozen SSE-02 source file hashes match history-final-24 receipt
    receipt = json.loads((build_dir / "sse02/private/history-final-24-A.jsonl.receipt.json").read_text(encoding="utf-8"))
    expected_src = receipt["source_sha256"]
    actual_src = {p.name: fsha(p) for p in sorted((repo_dir / "research/sse-02-lexical/sse02").glob("*.py"))}
    src_match = actual_src == expected_src

    changed = subprocess.check_output(
        ["git", "-C", str(repo_dir), "diff", "--name-only", BASE_COMMIT],
        text=True, encoding="utf-8",
    ).splitlines()
    untracked = subprocess.check_output(
        ["git", "-C", str(repo_dir), "ls-files", "--others", "--exclude-standard"],
        text=True, encoding="utf-8",
    ).splitlines()
    all_touched = sorted(set(changed) | set(untracked))
    outside = [p for p in all_touched if not p.startswith("research/gsc-01-pilot/")]

    return {
        "base_commit": BASE_COMMIT,
        "frozen_sse02_source_sha256_match": src_match,
        "frozen_sse02_source_files_checked": len(actual_src),
        "all_touched_files_count": len(all_touched),
        "touched_outside_gsc01_pilot": outside,
        "pass": src_match and not outside,
    }


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--build", type=Path, required=True)
    cli.add_argument("--repo", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    s24 = check_structure_24(args.build, args.out)
    d39 = check_dialogue_39(args.build, args.out)
    gchk = check_frozen_hashes_and_git(args.repo, args.build)

    report = {
        "scope_note": "Bounded historical regression spot-check (24 structure + 39 dialogue + frozen hash/git diff audit); NOT a claim of full 2030/770 regression.",
        "overall_pass": bool(s24["pass"] and d39["pass"] and gchk["pass"]),
        "structure_spot_check": s24,
        "dialogue_spot_check": d39,
        "frozen_assets_and_git_audit": gchk,
    }
    (args.out / "HISTORICAL_SPOT_CHECK.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
