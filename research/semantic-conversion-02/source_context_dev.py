"""Codex, 2026-12-02. Actual raw lexical-view and paired MiCLS development diagnostics."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path

from scvc02.engine import Engine


def lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        yield from (json.loads(line) for line in stream if line.strip())


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def replay(directory, parent, overlay, context):
    result = {}
    for split in ("main_dev", "extended_dev"):
        label_path = directory / f"{split}.reference.jsonl"
        input_path = directory / f"{split}.input.jsonl"
        refs = [r for r in lines(label_path) if r["reference"]["mode"] == "wsd"]
        inputs = {row["id"]: row["turns"][0] for row in lines(input_path)}
        score = {}
        for key, payload in (("legacy", None), ("compiled", context)):
            engine = Engine(parent, overlay=overlay, context_overlay=payload)
            results, correct = Counter(), set()
            try:
                for row in refs:
                    form, start, stop = row["reference"]["target"]
                    text = inputs[row["id"]]
                    if text[start:stop] != form:
                        results["invalid_gold_span"] += 1
                        continue
                    results["eligible"] += 1
                    expected = {digest(value) for value in row["reference"]["positive"]}
                    # Student lexical matcher sees only the full raw utterance.
                    views = engine.lexical_views(text)
                    verified = [view for view in views if view["span"] == (start, stop)]
                    results["any_student_view"] += bool(views)
                    selected = {view["selection"]["sense"] for view in verified if view["selection"]}
                    results["at_gold_span"] += bool(verified)
                    results["native_selected"] += bool(selected)
                    results["native_correct"] += bool(selected & expected)
                    results["native_wrong"] += bool(selected and not selected & expected)
                    if selected & expected:
                        correct.add(row["id"])
                        # Also verify full learner API reaches the same lexical
                        # stage on selected cases, independently of parse status.
                        converted = engine.parse(text, route="b")
                        actual = {view["selection"]["sense"] for view in converted.get("lexical_views", ())
                                  if view["selection"]}
                        results["correct_visible_on_parse"] += bool(expected & actual)
            finally:
                engine.sources.close()
            score[key] = dict(results)
            if key == "legacy":
                before = correct
            else:
                score["paired"] = {"wins": len(correct - before), "losses": len(before - correct)}
        score["data"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (input_path, label_path)}
        result[split] = score
    return {"scope": "legacy development native MiCLS only, no heldout read", "scores": result,
            "raw_input": "No supplied gold spans in lexical_views or Engine.parse; references only score overlap"}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for name in ("split", "parent", "overlay", "context", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args()
    report = replay(args.split, args.parent, args.overlay, args.context)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({k: v["paired"] for k, v in report["scores"].items()}))
