"""Codex, 2026-12-02. Freeze registered historical and official test memberships."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from common import checksum, rows, save, write_line


def output(dir_, name, prompts, refs):
    if prompts.keys() != refs.keys():
        raise ValueError("Unmatched extra panel")
    result = {"cases": len(prompts)}
    for suffix, data in (("prompts", prompts), ("references", refs)):
        target = dir_ / (name + "." + suffix + ".jsonl")
        with target.open("x", encoding="utf8", newline="\n") as writer:
            for case in prompts:
                write_line(writer, data[case])
        result[suffix + "_sha256"] = checksum(target)
    return result


def main(build, out):
    sl = build / "semantic-learning-02/private"
    train = sl / "b/expanded"
    out.mkdir(parents=True, exist_ok=False)
    source = train / "test.prompts.jsonl"
    native = {row["id"]: {"id": row["id"], "text": row["text"]} for row in rows(source)}
    local = {row["id"]: row for row in rows(train / "test.labels.jsonl")}
    occurrences = {(row["id"], item["predicate"], tuple(item["anchor"])) for row in local.values()
                   for item in row["local_labels"] if item["kind"] == "role"}
    if len(native) != 129 or len(occurrences) != 137:
        raise ValueError("Official test projection membership differs")
    native_data = output(out, "native-test", native, local) | {"comparable_local_occurrences": len(occurrences)}
    older = build / "semantic-learning-01/private/custody/frozen/references.jsonl"
    fda12 = {item["id"]: item for item in rows(older)}
    strict = {item["id"]: item for item in rows(sl / "history-diagnosis-e0/strict-prompts.jsonl")}
    history = output(out, "history770", strict, {case: fda12[case] for case in strict})
    dlg_in = {item["id"]: item for item in rows(sl / "historical-prompts/FDA1242.jsonl")}
    selection = {case: item for case, item in fda12.items()
                 if item["group"].startswith(("qa/", "control/"))}
    groups = Counter(x["group"].split("/")[0] for x in selection.values())
    if groups != {"qa":181, "control":128} or len(strict) != 770:
        raise ValueError("Unexpected legacy exam cohort")
    dialogue = output(out, "dialogue309", {key:dlg_in[key] for key in selection}, selection) | dict(groups)
    data = {"native_test": native_data, "history770": history, "dialogue309": dialogue,
            "notes": "Official test preserved publisher split; projected occurrences and unique prompts separate. Historical exams have been exposed."}
    save(out / "EXTRA_CUSTODY.json", data)
    print(data)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for opt in ("build", "out"):
        parser.add_argument("--" + opt, type=Path, required=True)
    args = parser.parse_args()
    main(args.build, args.out)
