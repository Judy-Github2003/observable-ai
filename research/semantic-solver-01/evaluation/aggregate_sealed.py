"""Codex, 2026-12-02. Publish aggregates only from an already frozen replay."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from replay import digest, read


def facets(node, path=()):
    result = {key: set() for key in ("scope", "role_labels", "role_values")}
    if not isinstance(node, dict):
        return result
    if "operator" in node:
        result["scope"].add((path, node["operator"]))
        for index, child in enumerate(node.get("args", [])):
            for key, values in facets(child, (*path, index)).items():
                result[key].update(values)
    if "predicate" in node:
        for label, value in node.get("roles", {}).items():
            key = (path, node["predicate"], label)
            result["role_labels"].add(key)
            named = value.get("name") if isinstance(value, dict) else value
            if named:
                result["role_values"].add((*key, named))
    return result


def tally_facets(references, replies):
    counts = {key: Counter() for key in ("scope", "role_labels", "role_values")}
    dialogues = Counter()
    instrumentation = Counter()
    for answer in replies:
        sample = references[answer["id"]]["reference"]
        gold = sample.get("turns", [sample])
        requested_answers = 0
        answers_ok = 0
        if len(gold) > 1:
            dialogues["scenarios"] += 1
        for left, right in zip(gold, answer["turns"]):
            if len(gold) == 1:
                instrumentation["single_turn_root_instrumented"] += 1
            if "graph" in left:
                want, got = facets(left["graph"]), facets(right["graph"])
                for measure, expected in want.items():
                    found = got[measure]
                    counts[measure].update(expected=len(expected), observed=len(found),
                                           matched=len(expected & found))
            if "answer" in left:
                expected = left["answer"]
                # Keep exact dialogue values and set alternatives distinct.
                allowed = expected if isinstance(expected, list) else [expected]
                requested_answers += 1
                answers_ok += right.get("answer") in allowed
        if requested_answers:
            dialogues.update(required_answer_turns=requested_answers, correct_answer_turns=answers_ok,
                             scenarios_with_required_answers=1,
                             all_required_answers_correct=answers_ok == requested_answers)
    for count in counts.values():
        if count["expected"] + count["observed"]:
            count["f1"] = 2 * count["matched"] / (count["expected"] + count["observed"])
    return {"facets_on_returned_graphs": counts, "dialogues": dialogues, "instrumentation": instrumentation}


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("custody", "replay", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    custody = json.loads((args.custody / "PUBLIC_AGGREGATE.json").read_bytes())
    for file, expected in custody["hashes"].items():
        if digest(args.custody / file) != expected:
            raise ValueError("held-out file differs from public freeze manifest")
    refs = {row["id"]: row for row in read(args.custody / "references.jsonl")}
    summaries = {}
    for mode in ("baseline", "native"):
        results = json.loads((args.replay / f"sealed-score-{mode}.json").read_bytes())
        answers = args.replay / f"sealed-final-{mode}.jsonl"
        receipt = json.loads(answers.with_suffix(".run.json").read_bytes())
        if digest(answers) != receipt["answers_sha256"] or receipt["input_sha256"] != custody["hashes"]["inputs.jsonl"]:
            raise ValueError("answer receipt does not bind the frozen input")
        if results["answers_sha256"] != receipt["answers_sha256"]:
            raise ValueError("score does not bind the frozen answer")
        results.pop("case_items")
        aggregate = Counter()
        for counts in results["by_group"].values():
            aggregate.update(counts)
        summaries[mode] = {"population": aggregate, **results, "execution": receipt,
                           **tally_facets(refs, read(answers))}
    args.output.write_text(json.dumps({"custody": custody, "arms": summaries},
                                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
