"""Fill actual source shortages before freezing the SC02 research release.

Codex, 2026-12-02. Uses the authenticated local ledger and never creates dummy rows.
"""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import shutil
import subprocess
import sys

from sc02.store import BUILD, connect

MILLION = 1_000_000


def measured(path):
    with closing(connect(path)) as db:
        result = {name: count for name, count in db.execute(
            "SELECT category,COUNT(*) FROM knowledge GROUP BY category")}
    return result


def top_up(root, category, target, *selectors):
    operations = root / BUILD / "operations"
    command = [shutil.which("python") or sys.executable, "-X", "utf8", "-B", "-m", "sc02.batch_run",
               "--root", str(root), "--category", category, "--target", str(target), *selectors]
    with (operations / f"SUPPLEMENT-{category}.jsonl").open("a", encoding="utf-8", newline="\n") as log:
        with subprocess.Popen(command, text=True, encoding="utf-8", errors="replace",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as program:
            for line in program.stdout:
                print(line.rstrip(), flush=True)
                log.write(line)
                log.flush()
            if program.wait():
                raise SystemExit(f"supplemental {category} batch was rolled back; inspect its operation receipt")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    database = root / BUILD / "private/release.sqlite"
    counts = measured(database)
    non_sentence = sum(total for kind, total in counts.items() if kind != "SENTENCE")
    sentence_goal = min(220_000, max(180_000, MILLION - non_sentence - 20_000))
    selectors = ["sources_extra_sentence:risawoz_sentence_views"]
    if (Path(__file__).parent / "sources_crosswoz_sentence.py").exists():
        import sources_crosswoz_sentence as cross
        cross.freeze_active_dialogue_turns(root)
        selectors.append("sources_crosswoz_sentence:crosswoz_sentence_views")
    top_up(root, "SENTENCE", sentence_goal, *selectors)

    for category, capacity, selector in (
        ("LEXICAL", 220_000, "sources_lexical_extra:cld_wordform_attributes"),
        ("RELATION", 220_000, "sources:relation_extension"),
    ):
        counts = measured(database)
        gap = MILLION - sum(counts.values())
        if gap <= 0:
            break
        target = min(capacity, counts.get(category, 0) + gap)
        if target > counts.get(category, 0):
            top_up(root, category, target, selector)
    counts = measured(database)
    if sum(counts.values()) > MILLION:
        raise ValueError("exact total would be exceeded")
    print(json.dumps({"active": sum(counts.values()), "categories": counts, "requested": MILLION}))


if __name__ == "__main__":
    main()
