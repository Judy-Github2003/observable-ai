"""Audit lexical downloads and emit local-only comparison projections. Codex, 2026-12-01."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager
from csv import DictReader, QUOTE_NONE, reader
from hashlib import file_digest
from io import TextIOWrapper
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from zipfile import ZipFile
import json


@contextmanager
def write_projection(folder, name):
    """Replace only this run's completed derived output, keeping errors out of comparison."""
    folder.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=folder, delete=False) as out:
            temporary = Path(out.name)
            yield lambda row: out.write(json.dumps(row, ensure_ascii=False) + "\n")
        temporary.replace(folder / (name + ".jsonl"))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def zip_inventory(archive):
    members = []
    for member in archive.infolist():
        if member.is_dir():
            continue
        with archive.open(member) as file:
            members.append({
                "member": member.filename,
                "bytes": member.file_size,
                "sha256": file_digest(file, "sha256").hexdigest(),
            })
    return members


def audit_thuocl(folder, emit):
    counts = {}
    forms = set()
    non_integer_second_field = Counter()
    invalid_lines = {}
    second_fields = {}
    with ZipFile(folder / "THUOCL.zip") as archive:
        for member in archive.namelist():
            name = PurePosixPath(member)
            if name.suffix != ".txt" or name.parent.name != "data":
                continue
            domain = name.stem.removeprefix("THUOCL_")
            with archive.open(member) as file, TextIOWrapper(file, encoding="utf-8-sig") as data:
                rows = 0
                frequencies = Counter()
                for row in data:
                    columns = row.rstrip("\r\n").split("\t")
                    if len(columns) != 2 or not columns[0].strip():
                        invalid_lines[domain] = invalid_lines.get(domain, 0) + 1
                        continue
                    form, raw_value = columns
                    value = raw_value.strip()
                    if value.isdecimal():
                        frequencies["integer"] += 1
                    else:
                        frequencies["not_integer"] += 1
                        non_integer_second_field[domain] += 1
                    emit({"form": form.strip(), "label": domain})
                    forms.add(form.strip())
                    rows += 1
                counts[domain] = rows
                second_fields[domain] = dict(frequencies)
        return {
            "members": zip_inventory(archive), "counts_by_domain": counts,
            "rows": sum(counts.values()), "unique_exact_forms": len(forms),
            "non_integer_second_fields": dict(non_integer_second_field),
            "invalid_or_blank_lines_by_domain": invalid_lines,
            "second_field_shape_by_domain": second_fields,
            "projection_rows": sum(counts.values()),
        }


def audit_cld(folder, emit):
    forms = set()
    mismatches = Counter()
    with ZipFile(folder / "CLD2.1.csv.zip") as archive:
        members = zip_inventory(archive)
        with archive.open("chineselexicaldatabase2.1.csv") as file, TextIOWrapper(file, encoding="utf-8-sig", newline="") as data:
            rows = reader(data)
            header = next(rows)
            word = header.index("Word")
            count = 0
            for row in rows:
                count += 1
                if len(row) != len(header) or not row[word]:
                    mismatches[len(row)] += 1
                    continue
                forms.add(row[word])
                emit({"form": row[word]})
    return {
        "members": members, "rows": count, "unique_exact_forms": len(forms),
        "column_count": len(header), "cells_in_rectangular_header_model": count * len(header),
        "malformed_row_lengths": dict(mismatches), "projection_rows": count - sum(mismatches.values()),
    }


def audit_micls(folder, emit):
    all_target_contexts = set()
    all_terms = set()
    prior_target_contexts = set()
    labels = Counter()
    splits = {}
    issues = Counter()
    projection_rows = 0
    for split in ("train", "val", "test", "OOV"):
        tc = set()
        label_counts = Counter()
        positive = set()
        terms = set()
        candidate_identities = set()
        count = 0
        with (folder / (split + ".tsv")).open(encoding="utf-8-sig", newline="") as file:
            for row in DictReader(file, delimiter="\t", quoting=QUOTE_NONE):
                count += 1
                if None in row or None in row.values() or not row["word"] or not row["context"]:
                    issues[split] += 1
                    continue
                key = (row["word"], row["context"])
                tc.add(key)
                terms.add(row["word"])
                label = row.get("label")
                candidate_identities.add((key, row.get("definition"), label))
                label_counts[label or "not_provided"] += 1
                if label == "1":
                    positive.add(key)
        for form, context in sorted(tc):
            emit({"form": form, "text": context, "split": split})
            projection_rows += 1
        splits[split] = {
            "rows": count, "distinct_target_context_pairs": len(tc), "distinct_exact_contexts": len({c for _, c in tc}),
            "distinct_targets": len(terms), "distinct_candidate_identities": len(candidate_identities),
            "distinct_positive_target_context_pairs": len(positive), "label_counts": dict(label_counts),
            "target_context_overlap_with_prior_splits": len(prior_target_contexts & tc),
        }
        labels.update(label_counts)
        all_target_contexts.update(tc)
        prior_target_contexts.update(tc)
        all_terms.update(terms)
    inventories = {}
    for name in ("MorInv.txt", "WrdInv.txt"):
        with (folder / name).open(encoding="utf-8-sig") as file:
            lines = [line.strip() for line in file if line.strip()]
        entries = {line.split(maxsplit=1)[0] for line in lines}
        forms = {entry.rsplit("_", 1)[0] for entry in entries}
        inventories[name] = {"rows": len(lines), "unique_entry_ids": len(entries), "unique_forms": len(forms)}
    return {
        "splits": splits, "inventories": inventories,
        "all_context_candidate_rows": sum(s["rows"] for s in splits.values()),
        "unique_targets": len(all_terms),
        "unique_target_context_pairs": len(all_target_contexts),
        "unique_exact_contexts": len({c for _, c in all_target_contexts}),
        "label_counts": dict(labels), "malformed_rows": dict(issues), "projection_rows": projection_rows,
    }


def audit_mcl(folder, emit):
    Chinese = ("dev.zh-zh", "test.zh-zh", "test.en-zh")
    archive_name = "SemEval-2021_MCL-WiC_all-datasets.zip"
    gold_name = "SemEval-2021_MCL-WiC_test-gold-data.zip"
    count_by_pair = {}
    gold_counts = {}
    chinese_data = {}
    chinese_gold = {}
    members = {}
    for filename in (archive_name, gold_name):
        with ZipFile(folder / filename) as archive:
            members[filename] = zip_inventory(archive)
            for member in archive.namelist():
                path = PurePosixPath(member)
                if path.suffix not in (".data", ".gold"):
                    continue
                rows = json.loads(archive.read(member))
                if path.suffix == ".gold":
                    gold_counts[path.stem] = len(rows)
                    if path.stem in Chinese:
                        chinese_gold[path.stem] = {row["id"]: row["tag"] for row in rows}
                else:
                    count_by_pair[path.stem] = len(rows)
                    if path.stem in Chinese:
                        chinese_data[path.stem] = rows
    projection_rows = 0
    chinese_tallies = {}
    split_contexts = {}
    all_chinese_forms = set()
    for split, rows in sorted(chinese_data.items()):
        label_counts = Counter()
        joined = set()
        contexts = set()
        offset_quality = Counter()
        for row in rows:
            tag = chinese_gold.get(split, {}).get(row["id"])
            if tag is not None:
                joined.add(row["id"])
            label_counts[tag or "not_provided"] += 1
            sides = (2,) if split.endswith(".en-zh") else (1, 2)
            for side in sides:
                context = row[f"sentence{side}"]
                output = {"text": context, "split": split, "label": tag}
                if split.endswith(".zh-zh"):
                    output["form"] = row["lemma"]
                    all_chinese_forms.add(row["lemma"])
                    start = int(row[f"start{side}"])
                    end = int(row[f"end{side}"])
                    if not 0 <= start < end <= len(context):
                        offset_quality["out_of_bounds"] += 1
                    elif context[start:end] == row["lemma"]:
                        offset_quality["exact_lemma"] += 1
                    else:
                        offset_quality["surface_differs"] += 1
                contexts.add(context)
                emit(output)
                projection_rows += 1
        split_contexts[split] = list(contexts)
        chinese_tallies[split] = {
            "pairs": len(rows), "unique_pair_ids": len({row["id"] for row in rows}),
            "gold_pairs_joined": len(joined), "tags": dict(label_counts),
            "distinct_chinese_contexts": len(contexts), "mono_offsets": dict(offset_quality),
        }
    return {
        "members_by_archive": members, "pairs_all_languages": sum(count_by_pair.values()),
        "pairs_by_split_and_language": count_by_pair,
        "gold_pairs_by_split_and_language": gold_counts, "chinese": chinese_tallies,
        "chinese_pairs": sum(item["pairs"] for item in chinese_tallies.values()),
        "unique_chinese_lemmas_for_zh_zh": len(all_chinese_forms),
        "unique_chinese_contexts": len({context for group in split_contexts.values() for context in group}),
        "projection_rows": projection_rows,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, required=True)
    parser.add_argument("--overlap", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    scopes = {}
    for name, audit in {
        "THUOCL": audit_thuocl, "CLD-2.1": audit_cld, "MICLS": audit_micls, "MCL-WIC": audit_mcl,
    }.items():
        with write_projection(args.overlap, name) as emit:
            scopes[name] = audit(args.downloads / name, emit)
        print(name, scopes[name]["projection_rows"])
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(scopes, file, indent=2, ensure_ascii=False)
        file.write("\n")


if __name__ == "__main__":
    main()
