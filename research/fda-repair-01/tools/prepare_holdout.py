"""Codex, 2026-12-02. Verify independent author custody and remove direct/near historical overlap."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import re
import unicodedata

from common import checksum, read, rows, save, write_line


AUTHOR_HASHES = {
    "t1-input.jsonl": "020f3aa34a144c636f275643d0221c3d7b250b9764fce6f287f41e92c884a304",
    "t1-reference.jsonl": "97794cd7e2e7a31992395ff37be8a07c4fe088aefc2ee9afc8738f6d218aecb2",
    "t2-input.jsonl": "591c584436063a2029883a66c62fd348140a33e427325e64f5c6d01c737536d9",
    "t2-reference.jsonl": "b8eed660783f6da6127716e4c1e78880b21c20caeb01c72724082b01c2ae1fe1",
    "seal.json": "29aa5ce5a662713e728f4b255442adb1d96dd04bdc8570bfb1abc6746db062e8",
}
NEAR_THRESHOLD = .85


def compact(text):
    return "".join(ch.casefold() for ch in unicodedata.normalize("NFKC", text)
                   if unicodedata.category(ch)[0] in "LNS")


def rough_shape(text):
    return re.sub(r"\d+", "0", text)


def grams(s):
    return {s[i:i+3] for i in range(len(s)-2)}


def prompts(path):
    for item in rows(path):
        text = item.get("text", item.get("transcript", item.get("sentence")))
        turns = item.get("turns", ())
        if not isinstance(text, str) and not turns:
            raise ValueError("No prompt field in " + path.name)
        if isinstance(text, str):
            yield text
        else:
            yield from turns
            yield "".join(turns)


def bank(build, private):
    sl = build / "semantic-learning-02/private"
    yield "frozen_development", sl / "corpus-expanded/prompts.jsonl"
    yield "frozen_independent650", sl / "release-E3/predict-only/inputs.jsonl"
    for path in sorted((sl / "historical-prompts").glob("*.jsonl")):
        yield "historical_runtimes", path
    yield "t1_development", private / "t1/DEV_PROMPTS.private.jsonl"
    yield "t2_development", private / "t2/DEV_PROMPTS.private.jsonl"
    for path in sorted((build / "semantic-resource-02/private/downloads/AS-SRL").rglob("aishell_srl_*_data_audio.json")):
        yield "full_official_AS_SRL", path


def run(build, private, out):
    source = private / "sealed-author"
    for name, pin in AUTHOR_HASHES.items():
        if checksum(source / name) != pin:
            raise ValueError("Sealed author input SHA mismatch")
    known, shapes = {}, {}
    hits = defaultdict(set)
    sets = {}
    counts = Counter()
    sources = []
    for category, path in bank(build, private):
        n = 0
        for text in prompts(path):
            item = compact(text)
            if not item:
                continue
            n += 1
            known.setdefault(item, category)
            shapes.setdefault(rough_shape(item), category)
        counts[category] += n
        sources.append({"category": category, "sha256": checksum(path), "compared_texts": n})
    for item in known:
        if len(item) < 10:
            continue
        sets[item] = grams(item)
        for part in sets[item]:
            hits[part].add(item)
    if counts["full_official_AS_SRL"] != 9000:
        raise ValueError("All official raw input splits must be checked")

    positives = Counter()
    exclusions, high = [], []
    peak = 0.
    out.mkdir(parents=True, exist_ok=False)
    all_selected = set()
    with (out / "sealed.prompts.jsonl").open("x", encoding="utf8", newline="\n") as ip, (
        out / "sealed.references.jsonl"
    ).open("x", encoding="utf8", newline="\n") as ref:
        for task in ("t1","t2"):
            gold = {row["id"]: row for row in rows(source / (task + "-reference.jsonl"))}
            all_case_ids = set()
            for row in rows(source / (task + "-input.jsonl")):
                case, raw_text = row["id"], row["text"]
                if case in all_case_ids or case not in gold or set(row) != {"id", "text"}:
                    raise ValueError("Sealed prompt identity or shape mismatch")
                all_case_ids.add(case)
                text = compact(raw_text)
                if text in all_selected:
                    raise ValueError("Duplicate sealed text")
                all_selected.add(text)
                label = gold[case]
                if label["task"].casefold() != task:
                    raise ValueError("Sealed task mismatch")
                if text in known or rough_shape(text) in shapes:
                    exclusions.append({"id":case,"category": known.get(text) or shapes[rough_shape(text)],"reason":"exact_or_digit_masked"})
                    continue
                trigrams = grams(text)
                overlap = set()
                for part in trigrams:
                    overlap.update(hits[part])
                best = max(((len(trigrams & sets[candidate]) / len(trigrams | sets[candidate]), candidate)
                            for candidate in overlap), default=(0., ""))
                peak = max(peak, best[0])
                if best[0] >= NEAR_THRESHOLD:
                    exclusions.append({"id":case,"category": known[best[1]],"reason":"near_duplicate","score":best[0]})
                    continue
                if best[0] >= .5:
                    high.append({"id": case, "nearest_category": known[best[1]], "score": best[0]})
                for spec in (*label.get("alternatives", ()), *label.get("forbidden", ())):
                    for value in spec.get("roles", {}).values():
                        a,b = value["span"]
                        if raw_text[a:b] != value["text"]:
                            raise ValueError("Role text and gold raw span mismatch")
                write_line(ip, row)
                write_line(ref, label)
                positives[(task, "positive" if label["positive"] else "negative")] += 1
            if all_case_ids != gold.keys():
                raise ValueError("Unmatched sealed author reference")
    summary = {"author_files": AUTHOR_HASHES, "sources": sources, "corpus_counts": counts,
               "distinct_historical_compact_texts": len(known),
               "selection": {task: {mode: positives[task,mode] for mode in ("positive","negative")}
                             for task in ("t1","t2")},
               "normalized_dedup": "NFKC letters, numbers and symbols; digit-masked equality and char trigram Jaccard",
               "near_threshold": NEAR_THRESHOLD, "max_trigram_similarity": peak,
               "excluded": len(exclusions), "similarity_review_ge_0_5": len(high),
               "human_review": False, "independently_model_authored": True,
               "prompts_sha256": checksum(out / "sealed.prompts.jsonl"),
               "references_sha256": checksum(out / "sealed.references.jsonl")}
    save(out / "SANITIZED_REFERENCE_CUSTODY.json", summary)
    save(out / "OVERLAP_REVIEW.private.json", {"excluded":exclusions,"higher_nearest_matches":high})
    if any(sum(summary["selection"][target].values()) < threshold for target, threshold in (("t1",60),("t2",100))):
        raise ValueError("Sealed panel minimum was not met after overlap rejection")
    print(summary["selection"], "historical", len(known), "max", peak, "excluded", len(exclusions))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for flag in ("build", "private", "out"):
        p.add_argument("--" + flag, type=Path, required=True)
    a=p.parse_args()
    run(a.build, a.private, a.out)
