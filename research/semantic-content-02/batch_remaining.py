"""Run independent SC02 categories and keep a resumable log. Codex, 2026-12-02."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess
import shutil
import sys

from sc02.store import BUILD

LANES = {
    "PREDICATE": (102_131, "sources_annotation:assrl_train", "sources_grammar:ud_predicate_observations"),
    "GRAMMAR": (110_000, "sources:grammar_material"),
    "SENTENCE": (200_000, "sources_annotation:assrl_train", "sources_grammar:ud_views",
                 "sources_grammar:ud_modern_operator_views", "sources_annotation:hkcancor"),
    "EVENT_DISCOURSE": (150_000, "sources_annotation:docfee_train", "sources_annotation:gcdt_train"),
    "DIALOGUE": (55_000, "sources_annotation:crosswoz_train"),
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("lanes", nargs="*")
    args = parser.parse_args()
    root = args.root.resolve()
    operations = root / BUILD / "operations"
    failures = []
    for category in args.lanes or LANES:
        target, *selectors = LANES[category]
        command = [shutil.which("python") or sys.executable, "-X", "utf8", "-B", "-m", "sc02.batch_run", "--root", str(root),
                   "--category", category, "--target", str(target), *selectors]
        log = operations / f"{category}.jsonl"
        with log.open("a", encoding="utf-8", newline="\n") as stream:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace")
            for line in process.stdout:
                stream.write(line)
                stream.flush()
                print(line.rstrip("\r\n"), flush=True)
            code = process.wait()
            if code:
                failures.append(category)
                print(json.dumps({"event": "lane_failed", "category": category, "exit_code": code}), flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
