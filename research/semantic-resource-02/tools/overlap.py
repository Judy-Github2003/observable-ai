"""Compare verified linguistic resources while keeping native views distinct.

Codex, 2026-12-01. Only aggregate statistics leave the private data area.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import re
from itertools import combinations
from pathlib import Path
import json
import unicodedata

from inventory import fileinfo, read, write

TRAIN = {"TRAIN", "TRAINING"}
TEST = {"TEST", "DEV", "VALIDATION", "EVAL", "PROJECT_TEST", "DEVELOPMENT"}


def rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path.name}:{number} expected an object")
                yield row


def exact(text):
    return unicodedata.normalize("NFC", text)


def folded(text):
    return "".join(char for char in exact(text)
                   if not char.isspace() and unicodedata.category(char)[0] != "P")


def surfaces(root):
    folder = root / "build/nlp-foundation-01/normalized"
    cow, hownet = set(), set()
    for row in rows(folder / "COW-1.1.jsonl"):
        if row["record_kind"] != "lexical_entry":
            continue
        data = row["knowledge"]
        for form in [data["lemma"], *data.get("forms", ())]:
            if isinstance(form, dict):
                form = form.get("writtenForm", form.get("form"))
            if isinstance(form, str) and form.strip():
                cow.add(exact(form.strip()))
    for row in rows(folder / "HOWNET-OPEN.jsonl"):
        if row["record_kind"] == "sememe_sense":
            form = row["knowledge"]["forms"].get("zh")
            if isinstance(form, str) and form.strip():
                hownet.add(exact(form.strip()))
    return cow, hownet


def collect(source):
    formset, textset, compact = set(), set(), set()
    documents, parallels = set(), set()
    splits = defaultdict(set)
    count, text_count, supplied_forms = 0, 0, 0
    for row in source:
        count += 1
        text = row.get("text", row.get("raw_text"))
        if isinstance(text, str) and text:
            text_count += 1
            textset.add(exact(text))
            token = folded(text)
            if token:
                compact.add(token)
                splits[token].add(str(row.get("split") or "UNASSIGNED").upper())
        for key in ("form", "forms", "lemmas", "token_forms"):
            offered = row.get(key, [])
            if isinstance(offered, str):
                offered = [offered]
            if not isinstance(offered, (list, tuple)):
                continue
            for item in offered:
                if isinstance(item, str) and item.strip():
                    formset.add(exact(item.strip()))
                    supplied_forms += 1
        name = row.get("document_id")
        if isinstance(name, str) and name:
            documents.add(name)
        pair = row.get("parallel_id")
        if isinstance(pair, str) and pair:
            parallels.add(pair)
    return {"rows": count, "text_rows": text_count, "forms_seen": supplied_forms,
            "exact": textset, "folded": compact, "forms": formset,
            "documents": documents, "parallels": parallels, "splits": splits}


def verified_jsonl(project, file, pin):
    checked = fileinfo(file, project, pin)
    if checked["status"] != "SHA_MATCH":
        raise ValueError(f"baseline drift or missing: {file.name}")
    return collect(rows(file)), checked


def raw_parallel(project):
    folder = project / "build/semantic-foundation-01/private/raw/UD-GSDSIMP"
    out = defaultdict(Counter)
    for file in folder.rglob("*.conllu"):
        with file.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if line.startswith("# parallel_id = "):
                    out[file.name][line.split("=", 1)[1].strip()] += 1
    return {key for rows_for_file in out.values() for key in rows_for_file}


def overlap_report(project, private, output):
    local = read(private / "LOCAL_FILE_HASHES.json")
    baselines = {}
    for key, name in (("sc01_authentic_corpus", "SC01-98457"), ("sf01_treebank", "SF01-UD-PROJECTION")):
        pin = local["historical_experiment_assets"][key]
        data, _ = verified_jsonl(project, project / pin["path"], pin["sha256"])
        baselines[name] = data
    if baselines["SC01-98457"]["rows"] != 98457:
        raise ValueError("unexpected comparison denominator")
    # HowNet authors invite dataset use in research with citation. This audit
    # reads already-present words to calculate aggregates; publishes no entries,
    # glosses, sememes or reproducible membership lists.
    for key in ("COW-1.1", "HOWNET-OPEN"):
        pin = local["foundation_normalized"][key]
        if fileinfo(project / pin["path"], project, pin["sha256"])["status"] != "SHA_MATCH":
            raise ValueError("dictionary audit files drifted")
    cow, hownet = surfaces(project)
    gsd_keys = raw_parallel(project)
    scans, metrics = {}, {}
    for path in sorted((private / "overlap").glob("*.jsonl")):
        source = collect(rows(path))
        scans[path.stem] = source
        metrics[path.stem] = {
            "projection_sha256": fileinfo(path, project)["sha256"], "projection_rows": source["rows"],
            "eligible_text_rows": source["text_rows"], "unique_exact_texts": len(source["exact"]),
            "unique_folded_texts": len(source["folded"]),
            "row_exact_duplicates": source["text_rows"] - len(source["exact"]),
            "extra_unique_collisions_after_fold": len(source["exact"]) - len(source["folded"]),
            "projection_document_or_group_ids": len(source["documents"]),
            "native_parallel_ids": len(source["parallels"]),
            "shared_native_gsdsimp_parallel_ids": len(source["parallels"] & gsd_keys),
            "unique_wordforms_compared": len(source["forms"]),
            "cow_surface_intersection": len(source["forms"] & cow) if source["forms"] else None,
            "hownet_surface_intersection": len(source["forms"] & hownet) if source["forms"] else None,
            "both_dictionary_surface_intersection": len(source["forms"] & cow & hownet) if source["forms"] else None,
            "internal_cross_split_folded_keys": sum(bool(tags & TRAIN and tags & TEST)
                                                        for tags in source["splits"].values()),
            "baseline_intersections": {
                key: {"exact": len(source["exact"] & base["exact"]),
                      "folded": len(source["folded"] & base["folded"]),
                      "source_holdout_vs_existing_explicit_train": sum(
                        bool(source["splits"][text] & TEST and base["splits"][text] & TRAIN)
                        for text in source["folded"] & base["folded"])
                      } for key, base in baselines.items()
            },
        }
    pairwise = [{"left": name, "right": other, "exact": len(a["exact"] & b["exact"]),
                 "folded": len(a["folded"] & b["folded"])}
                for (name, a), (other, b) in combinations(scans.items(), 2) if a["text_rows"] and b["text_rows"]]
    docfee_sentences = None
    if "DOCFEE" in scans:
        corpus = private / "overlap/DOCFEE.jsonl"
        # Keep sentence segmentation separate from the publisher's labeled documents.
        def segments():
            for entry in rows(corpus):
                for segment in re.split(r'(?<=[。！？!?])|[\r\n]+', entry["text"]):
                    if segment.strip():
                        yield {"text": segment.strip(), "split": entry["split"]}

        segmented = collect(segments())
        docfee_sentences = {"split_rule": "break after Chinese full stop, exclamation/question marks or newlines",
                            "segment_rows": segmented["rows"], "distinct_nfc_segments": len(segmented["exact"]),
                            "baseline_intersections": {
                                key: {"exact": len(segmented["exact"] & base["exact"]),
                                      "folded": len(segmented["folded"] & base["folded"]),
                                      "holdout_vs_train": sum(bool(segmented["splits"][t] & TEST
                                                                   and base["splits"][t] & TRAIN)
                                                              for t in segmented["folded"] & base["folded"])}
                                for key, base in baselines.items()}}
    report = {"docfee_sentence_comparison": docfee_sentences, "rule": "NFC exact text; folded text deletes punctuation and whitespace; no simplified/traditional "
                      "conversion, no translations inferred, no sense identity from equal strings",
              "records": metrics, "pairwise_source_text": pairwise,
              "baseline_comparison": {name: {"rows": data["rows"], "exact_texts": len(data["exact"]),
                                              "folded_texts": len(data["folded"])}
                                      for name, data in baselines.items()},
              "baseline_gsdsimp_native_parallel_ids": len(gsd_keys),
              "dictionaries": {"cow_native_wordforms": len(cow), "local_hownet_zh_wordforms": len(hownet),
                               "same_surface_only": len(cow & hownet), "sense_crosswalks_inferred": 0},
              "student_reference": local["read_only_student_summary"],
              "hownet_rights_reference": "https://github.com/thunlp/OpenHowNet#introduction-to-hownet",
              "uncovered": "Resources with withheld payloads, missing permitted projections or no native shared "
                           "document IDs have no quantitative cross-source document estimate."}
    write(output, report)
    print(json.dumps({"resources": len(metrics), "dictionary_surfaces": report["dictionaries"],
                      "gsd_parallel": metrics.get("UD-CHINESE-GSD", {}).get("shared_native_gsdsimp_parallel_ids")},
                     ensure_ascii=False))


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    project = args.root.resolve()
    overlap_report(project, project / "build/semantic-resource-02/private", args.out)


if __name__ == "__main__":
    main()
