"""Reviewed CLD word-form profiles and quarantined MCL-WiC benchmarks.

Codex, 2026-12-02. Student payloads remain local; benchmark gold never enters a Release.
"""
from collections import Counter
from csv import DictReader, QUOTE_NONE
from io import TextIOWrapper
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from sources_lexical import SR02, ZH, _context_fold, _digest, _form, _is_chinese, _known_file, _source_version


CLD = "CLD-2.1"
CLD_MEMBER = "chineselexicaldatabase2.1.csv"
LAYOUTS = {
    "LR": "left_right", "LRB": "left_right_bottom", "UD": "up_down",
    "CIR": "circle", "HCI": "half_circle", "SG": "single",
}
CHARACTER_TYPES = {
    "Picto": "pictographic", "PicLog": "pictologic",
    "PicSyn": "pictosynthetic", "PicPho": "pictophonetic", "Other": "other",
}
CLD_REFERENCE = "https://doi.org/10.3758/s13428-018-1038-3"


def known_field(row, name):
    value = _form(row.get(name))
    return value if value and value != "NA" else None


def writing_profile(row):
    word = known_field(row, "Word")
    if not word or not 2 <= len(word) <= 4 or row["Length"] != str(len(word)):
        return None
    slots = []
    for index, character in enumerate(word):
        prefix = f"C{index + 1}"
        layout = known_field(row, prefix + "Structure")
        construction = known_field(row, prefix + "Type")
        tone = known_field(row, prefix + "Tone")
        romanized = known_field(row, prefix + "Pinyin")
        semantic_radical = known_field(row, prefix + "SR")
        phonetic_radical = known_field(row, prefix + "PR")
        regularity = known_field(row, prefix + "PRRegularity")
        if (not _is_chinese(character) or known_field(row, prefix) != character or
                layout not in LAYOUTS or construction not in CHARACTER_TYPES or
                tone not in ("1", "2", "3", "4", "5") or not romanized or regularity not in (None, "0", "1")):
            return None
        slots.append({"written_character": character, "start": index, "end": index + 1,
                      "layout": LAYOUTS[layout], "native_layout_code": layout,
                      "construction": CHARACTER_TYPES[construction], "native_construction_code": construction,
                      "in_word_pinyin": romanized, "in_word_tone": int(tone),
                      "semantic_radical": semantic_radical, "phonetic_radical": phonetic_radical,
                      "phonetic_radical_matches_reading": bool(int(regularity)) if regularity is not None else None})
    if not any(slot["construction"] == "pictophonetic" and slot["semantic_radical"] and slot["phonetic_radical"]
               for slot in slots):
        return None
    return {"form": word, "attribute": "CHARACTER_CONSTRUCTION_AND_IN_WORD_READING",
            "character_count": len(slots), "aligned_character_slots": slots,
            "word_pinyin": known_field(row, "Pinyin"),
            "scope": "source orthographic and reading profile of a spelled word",
            "author_definition_reference": CLD_REFERENCE}


def cld_wordform_attributes(root):
    """一词一组带跨度类型化属性。保留形声部件和词内字音，原统计列不参与计数。"""
    root = Path(root)
    path = root / SR02 / "private/downloads/CLD-2.1/CLD2.1.csv.zip"
    checksum = _known_file(root, path)
    version = _source_version(root, CLD)
    seen = set()
    with ZipFile(path) as archive, archive.open(CLD_MEMBER) as source, TextIOWrapper(
            source, encoding="utf-8-sig", newline="") as stream:
        rows = DictReader(stream)
        for line_number, row in enumerate(rows, 2):
            profile = writing_profile(row)
            if profile is None:
                continue
            word = profile["form"]
            if word in seen:
                raise ValueError("duplicate CLD word-form assertion in the trusted input")
            seen.add(word)
            profile["source_locator"] = {"archive_member": CLD_MEMBER, "csv_record": line_number}
            yield {"kind": "LEXICAL_ATTRIBUTE", "key": _digest(CLD, word), "source": CLD, "version": version,
                   "file_sha": checksum, "language": ZH, "payload": profile, "query": word,
                   "origin": "SOURCE_NORMALIZED", "rights_state": "LOCAL_ONLY",
                   "semantic_key": _digest("cld-positional-orthographic-and-reading", word),
                   "span": {"start": 0, "end": len(word)}}


def mcl_wic_scope(root):
    """Aggregate Chinese benchmark coverage without emitting any gold examples for activation."""
    root = Path(root)
    resource = "MCL-WIC"
    base = root / SR02 / "private/downloads" / resource
    target = {"dev.zh-zh", "test.zh-zh", "test.en-zh"}
    input_hashes = {}
    contexts, verdicts = {}, {}
    for filename in ("SemEval-2021_MCL-WiC_all-datasets.zip", "SemEval-2021_MCL-WiC_test-gold-data.zip"):
        path = base / filename
        input_hashes[filename] = _known_file(root, path)
        with ZipFile(path) as archive:
            for member in archive.namelist():
                native = PurePosixPath(member)
                if native.stem not in target:
                    continue
                if native.suffix == ".data":
                    contexts[native.stem] = json.loads(archive.read(member))
                if native.suffix == ".gold":
                    verdicts[native.stem] = {row["id"]: row["tag"] for row in json.loads(archive.read(member))}
    if set(contexts) != target or set(verdicts) != target:
        raise ValueError("MCL-WiC Chinese subsets drifted")
    wanted = set()
    stats = {}
    for split, rows in sorted(contexts.items()):
        counts = Counter()
        for row in rows:
            tag = verdicts[split][row["id"]]
            counts[f"gold_{tag}"] += 1
            for side in (2,) if ".en-zh" in split else (1, 2):
                sentence = row[f"sentence{side}"]
                counts["chinese_context_occurrences"] += 1
                if ".en-zh" in split:
                    ranges = [tuple(map(int, span.split("-"))) for span in row[f"ranges{side}"].split(",")]
                    counts["discontiguous_target"] += len(ranges) > 1
                else:
                    start, end = int(row[f"start{side}"]), int(row[f"end{side}"])
                    ranges = [(start, end)]
                    counts["exact_target_equals_token"] += sentence[start:end] == row.get("lemma")
                counts["all_native_spans_in_bounds"] += all(0 <= start < end <= len(sentence) for start, end in ranges)
                wanted.add(_context_fold(_form(sentence)))
        stats[split] = {"pairs": len(rows), **counts}
    micls = root / SR02 / "private/downloads/MICLS/train.tsv"
    _known_file(root, micls)
    train_intersection = set()
    with micls.open(encoding="utf-8-sig", newline="") as stream:
        for row in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE):
            token = _context_fold(_form(row["context"]))
            if token in wanted:
                train_intersection.add(token)
    return {"native_splits": stats, "input_hashes": input_hashes,
            "unique_folded_chinese_contexts": len(wanted),
            "conservative_folded_text_overlap_with_micls_train": len(train_intersection),
            "license": "CC BY-NC 4.0 official archive; underlying text rights tracked separately",
            "evaluation_scope": "local held-out source cases, no publication of raw text/labels or student activation",
            "pipeline_exam_score": None}
