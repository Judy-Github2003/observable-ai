"""Codex, 2026-12-02. Audit controlled Mandarin labels independently of predictions.

This is a reviewer utility for the authored development grammar. A review
reads inputs only, chooses spans from recognized surface markers, and stages
its semantic projection before a separate command reads the supplied labels.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re


def read(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def emit(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def event(predicate, **roles):
    return {"predicate": predicate, "roles": roles}


def operation(name, *args):
    return {"operator": name, "args": list(args)}


def classify_event(text):
    patterns = (
        (r"([^，：]+)把([^，：]+)交给了([^，：]+)", "give", ("agent", "theme", "recipient")),
        (r"([^，：]+)把([^，：]+)放在([^，：]+里)", "place", ("agent", "theme", "location")),
        (r"([^，：]+)看见了?([^，：]+)", "see", ("experiencer", "theme")),
        (r"([^，：]+)买了([^，：]+)", "buy", ("agent", "theme")),
        (r"([^，：]+)吃了([^，：]+)", "eat", ("agent", "theme")),
    )
    for pattern, predicate, names in patterns:
        if match := re.fullmatch(pattern, text):
            if any(cue in value for value in match.groups()
                   for cue in ("把", "没", "如果", "看见", "只有", "或者", "交给")):
                continue
            return event(predicate, **dict(zip(names, match.groups())))
    raise ValueError(f"Unrecognized event shape: {text}")


def label(text):
    # Read each operator cue at its own boundary and project child clauses.
    if match := re.fullmatch(r"(.+)说：“(.+)”", text):
        speaker, quoted = match.groups()
        return "quotation", operation("reported", {"name": speaker},
                                      operation("quote", classify_event(quoted))), ()
    if match := re.fullmatch(r"只有(.+)，(.+)才看见(.+)", text):
        before, viewer, object_ = match.groups()
        return "necessary", operation("necessary_condition", classify_event(before),
                                      event("see", experiencer=viewer, theme=object_)), ()
    if "，这是因为" in text:
        effect, reason = text.split("，这是因为", 1)
        return "reverse-cause", operation("cause", classify_event(reason), classify_event(effect)), ()
    if "之前，" in text:
        later, earlier = text.split("之前，", 1)
        return "before", operation("temporal_order", classify_event(earlier), classify_event(later)), ()
    if text.startswith("如果") and "，那么" in text:
        condition, conclusion = text.removeprefix("如果").split("，那么", 1)
        antecedent = classify_event(condition)
        if match := re.fullmatch(r"(.+)没有看见(.+)", conclusion):
            viewer, object_ = match.groups()
            consequence = operation("not_actual", event("see", experiencer=viewer, theme=object_))
            return "nonactual-conditional", operation("conditional", antecedent, consequence), ()
        for marker, relation in (("，而且", "and"), ("，接着", "sequence")):
            if marker in conclusion:
                first, second = map(classify_event, conclusion.split(marker, 1))
                preferred = operation("conditional", antecedent, operation(relation, first, second))
                return relation + "-conditional", preferred, ("context_can_change_coordination_scope",)
    if "，随后交给了" in text:
        left, recipient = text.split("，随后交给了", 1)
        bought = classify_event(left)
        if bought["predicate"] != "buy":
            raise ValueError("subject and transferred-item review requires a purchasing antecedent")
        a, theme = bought["roles"]["agent"], bought["roles"]["theme"]
        given = event("give", agent=a, theme=theme, recipient=recipient)
        return "argument-sharing", operation("sequence", bought, given), ("favored_local_ellipsis",)
    if "，或者" in text:
        first, second = map(classify_event, text.split("，或者", 1))
        return "alternative", operation("or", first, second), ()
    if match := re.fullmatch(r"(苹果|香蕉)把(.+)吃了", text):
        return "type-negative", None, ("type_negative_partial_or_unknown",)
    result = classify_event(text)
    return "atomic-" + result["predicate"], result, ()


def blind(options):
    strata = defaultdict(list)
    for row in read(options.input):
        (turn,) = row["turns"]
        family, graph, notes = label(turn)
        strata[family].append({"id": row["id"], "review_family": family,
                               "review_graph": graph, "notes": notes})
    sample = []
    for family in sorted(strata):
        strata[family].sort(key=lambda r: sha256(("SS01-AUDIT-2026-12-02|" + r["id"]).encode()).digest())
    order = sorted(strata)
    while len(sample) < options.count and order:
        order = list(filter(lambda family: strata[family], order))
        for family in order[:options.count - len(sample)]:
            sample.append(strata[family].pop(0))
    if len(sample) != options.count:
        raise ValueError("review count can not be met")
    emit(options.out, sample)
    print(json.dumps({"inputs_sha256": digest(options.input), "review_sha256": digest(options.out),
                      "sample": len(sample)}, sort_keys=True))


def compare(options):
    snapshot = read(options.review)
    labels = {row["id"]: row for row in read(options.labels)}
    rows, by_family, results = [], defaultdict(Counter), Counter()
    for row in snapshot:
        supplied = labels[row["id"]]["reference"]
        expected = row["review_graph"]
        if expected is None:
            category = ("type_negative_status_too_specific" if supplied.get("status") == "UNKNOWN"
                        else "type_negative_criterion_unresolved")
        elif supplied.get("graph") != expected:
            category = "operator_contract_mismatch" if row["review_family"] == "nonactual-conditional" else "mismatch"
        elif row["notes"]:
            category = "preferred_projection_with_ambiguity_note"
        else:
            category = "exact_agreement"
        by_family[row["review_family"]][category] += 1
        results[category] += 1
        rows.append({"id": row["id"], "family": row["review_family"], "result": category,
                     "notes": row["notes"]})
    summary = {"labels_sha256": digest(options.labels), "review_sha256": digest(options.review),
               "reviewed": len(rows), "outcomes": results, "by_family": by_family, "individual_receipts": rows}
    with options.out.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "individual_receipts"}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    first = command.add_parser("blind")
    first.add_argument("--input", type=Path, required=True)
    first.add_argument("--out", type=Path, required=True)
    first.add_argument("--count", type=int, default=300)
    second = command.add_parser("compare")
    second.add_argument("--review", type=Path, required=True)
    second.add_argument("--labels", type=Path, required=True)
    second.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    (blind if options.command == "blind" else compare)(options)


if __name__ == "__main__":
    main()
