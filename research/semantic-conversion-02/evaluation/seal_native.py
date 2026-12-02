"""Codex, 2026-12-02: source-pinned, host-only independent examination custody."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import ctypes
import csv
import json
import os
import re
import sqlite3
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from cohorts import write_jsonl
from run_candidate import digest, records

TREEBANKS = {
    "UD-HK": ("HK", "NATIVE_MANDARIN", "CC BY-SA 4.0", 1004),
    "UD-CFL": ("CFL", "HUMAN_LEARNER_MANDARIN", "CC BY-SA 4.0", 451),
    "UD-BEGINNER": ("BEGINNER", "SOURCE_PEDAGOGICAL_EXAMPLES", "CC BY-NC-SA 3.0", 2295),
}
PINNED = {
    "UD-HK": "a71ff348dd1e45c2cd525ed537a78d6c4b6c5edc15a19641bedc0a8465de820e",
    "UD-CFL": "5eb666265585bc1cd1a04ea5ca2d94f2ddc6f00b782ae7dfe815e08504879923",
    "UD-BEGINNER": "cf867de93fd211bf9de4b3bf059ff2734ae7b4c364f2849468a0f2b8b11b7489",
}


def key(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return "".join(c for c in text if not c.isspace() and unicodedata.category(c)[0] != "P")


def simplified_converter():
    if os.name != "nt":
        return key, "NFKC_CASE_PUNCT_SPACE (simplification not available)"
    api = ctypes.WinDLL("kernel32", use_last_error=True).LCMapStringEx
    api.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_wchar_p,
                    ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    api.restype = ctypes.c_int

    @lru_cache(maxsize=65536)
    def convert(text):
        if not text:
            return text
        length = api("zh-Hans", 0x02000000, text, -1, None, 0, None, None, 0)
        if length == 0:
            raise OSError("cannot normalize Traditional/Simplified string")
        buffer = ctypes.create_unicode_buffer(length)
        if api("zh-Hans", 0x02000000, text, -1, buffer, length, None, None, 0) == 0:
            raise OSError("character conversion failed")
        return key(buffer.value)

    return convert, "NFKC_CASE_PUNCT_SPACE + Windows LCMapStringEx SIMPLIFIED_CHINESE"


def stable(value):
    return sha256(value.encode()).hexdigest()


def treebank_rows(path, source, source_origin):
    doc = None
    metadata, words = {}, []
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            item = line.rstrip("\r\n")
            if not item:
                if "text" in metadata and "sent_id" in metadata and words:
                    yield make_record(source, source_origin, metadata, words, doc)
                metadata, words = {}, []
            elif item.startswith("# newdoc id = "):
                doc = item.removeprefix("# newdoc id = ")
            elif item.startswith("#") and " = " in item:
                field, value = item[2:].split(" = ", 1)
                metadata[field] = value
            elif not item.startswith("#"):
                token = item.split("\t")
                if len(token) == 10 and token[0].isdigit():
                    words.append([int(token[0]), token[1], token[3], int(token[6]), token[7]])
        if "text" in metadata and "sent_id" in metadata and words:
            yield make_record(source, source_origin, metadata, words, doc)


def make_record(source, origin, meta, tokens, document):
    native = meta["sent_id"]
    if source == "UD-CFL":
        # Parallel original and corrected fragments have a stable shared prefix.
        family = re.split(r"/(?:ori|crr)(?:$|[./])", native)[0]
        document = document or re.sub(r"[-_]\d+$", "", family)
    elif source == "UD-BEGINNER":
        metadata = list(meta.values())
        link = next((value for value in metadata if "chinese/grammar" in value), None)
        document = document or (link or re.sub(r"[-_:/]\d+$", "", native))
    else:
        # HK is assigned as an upstream split and never appears in new development.
        document = document or re.sub(r"[-_:/]\d+$", "", native)
    return {"id": "SCVC02-SOURCE:" + stable(source + "|" + native)[:24],
            "group": "syntax_construction", "source": source, "origin": origin,
            "native_id": native, "cluster": document, "turns": [meta["text"]],
            "reference": {"mode": "ud", "tokens": tokens}}


def load_treebanks(build):
    root = build / "semantic-foundation-01" / "private" / "raw"
    output, provenance = {}, {}
    for source, (suffix, origin, license_name, expected) in TREEBANKS.items():
        specimens = sorted((root / ("UD-CHINESE-" + suffix)).glob("**/*-test.conllu"))
        if len(specimens) != 1:
            raise ValueError("expected one pinned source edition: " + source)
        path, = specimens
        h = digest(path)
        if h != PINNED[source]:
            raise ValueError("official source file SHA-256 changed: " + source)
        rows = list(treebank_rows(path, source, origin))
        if len(rows) != expected:
            raise ValueError("official document count drift: " + source)
        provenance[source] = {"raw_split": "official test", "input_sha256": h, "source_rows": len(rows),
                              "local_path": str(path), "upstream": "https://universaldependencies.org/treebanks/zh_"
                              + suffix.lower() + "/index.html", "license": license_name,
                              "origin": origin, "reference_level": "UD tokens/UPOS/heads/relations"}
        output[source] = rows
    return output, provenance


def grams(value):
    return {value[position:position + 4] for position in range(len(value) - 3)}


def read_old_inputs(directory, normalize):
    observed = set()
    files = {}
    for kind in ("main_dev", "main_holdout", "extended_dev", "extended_holdout"):
        path = directory / (kind + ".input.jsonl")
        manifest = json.loads((directory / "split_manifest.json").read_text(encoding="utf-8-sig"))
        observed_hash = digest(path)
        if observed_hash != manifest["groups"][kind]["input_sha256"]:
            raise ValueError("old assessment path drift")
        files[kind] = observed_hash
        for row in records(path):
            observed.update(normalize(turn) for turn in row["turns"])
    historical = directory.parent / "historical.input.jsonl"
    files["historical_replay_inputs"] = digest(historical)
    for row in records(historical):
        observed.update(normalize(turn) for turn in row["turns"])
    return observed, files


def training_texts(path):
    """Read only known training source formats; do not publish any matched text."""
    if path.suffix == ".conllu":
        with path.open(encoding="utf-8-sig") as handle:
            yield from (line[9:].strip() for line in handle if line.startswith("# text = "))
    elif path.name == "train.tsv":
        with path.open(encoding="utf-8-sig") as handle:
            yield from (row[1].replace("#", "") for row in csv.reader(handle, delimiter="\t")
                        if len(row) == 7 and row[-1] in {"0", "1"})
    elif path.name == "train.json.zip":
        with ZipFile(path) as data:
            dialogues = json.loads(data.read("train.json"))
        yield from (message["content"] for row in dialogues.values() for message in row["messages"]
                    if isinstance(message.get("content"), str))
    elif path.suffix == ".rs3":
        yield from ("".join(node.itertext()) for node in ET.parse(path).getroot().findall("./body/segment"))
    elif path.name == "train.jsonl":
        yield from (row["content"] for row in records(path) if isinstance(row.get("content"), str))
    elif "_train_data_audio.json" in path.name:
        yield from (row["sentence"] for row in records(path) if isinstance(row.get("sentence"), str))


def train_collisions(old_directory, questions, normalize):
    collisions = set()
    covered = Counter()
    manifests = json.loads((old_directory / "split_manifest.json").read_bytes())["raw_files"]
    verified_files = 0
    for raw, expected in manifests.items():
        path = Path(raw)
        is_train = ("train" in path.parts or "train" in path.name)
        if not is_train:
            continue
        if digest(path) != expected:
            raise ValueError("source training asset changed")
        verified_files += 1
        try:
            for text in training_texts(path):
                value = normalize(text)
                covered[path.suffix] += 1
                if value in questions:
                    collisions.add(value)
        except ET.ParseError:
            covered["malformed_xml"] += 1
    return collisions, dict(covered), verified_files


def build_near_index(observed):
    lookup, values = defaultdict(list), {}
    for value in sorted(observed):
        if len(value) < 10:
            continue
        grams_value = grams(value)
        values[value] = grams_value
        for piece in grams_value:
            lookup[piece].append(value)
    return lookup, values


def near_match(normalized, ngram_index):
    if len(normalized) < 10:
        return False
    lookup, values = ngram_index
    grabbed = grams(normalized)
    counts = Counter(candidate for piece in grabbed for candidate in lookup.get(piece, ()))
    for value, shared in counts.items():
        if abs(len(value) - len(normalized)) > max(2, int(len(normalized) * 0.17)):
            continue
        # Explicit near-duplicate threshold; edits hidden by trivial punctuation and
        # Mandarin script conversion were already checked earlier.
        if shared * 100 >= 83 * (len(grabbed) + len(values[value]) - shared):
            return True
    return False


def scan_active(database, question_keys, question_sha, normalize):
    """Scan approved active observation fields. Do not inspect example keys for predicates."""
    conflicts = set()
    rows_scanned = 0
    target_keys = set(question_keys)
    kinds = ("WSD_CONTEXT_OBSERVATION", "PREDICATE_OCCURRENCE", "ARGUMENT_BINDING",
             "DISCOURSE_EDU", "DISCOURSE_RELATION", "DIALOGUE_ACT", "DIALOGUE_STATE_UPDATE",
             "DIALOGUE_REFERENCE_UPDATE", "DIALOGUE_REPAIR", "TOPIC_TRANSITION", "EVENT_INSTANCE",
             "EVENT_ARGUMENT", "EVENT_RELATION", "SENTENCE_SEMANTIC_VIEW", "GRAMMAR_APPLICATION",
             "SELECTION_CONSTRAINT", "VALENCY_FRAME", "CONSTRUCTION_INSTANCE")
    placeholder = ",".join("?" for _ in kinds)
    sql = ("SELECT query, json_extract(body,'$.semantic_payload'), kind FROM knowledge "
           + "WHERE kind IN (" + placeholder + ")")
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        for query, body, kind in db.execute(sql, kinds):
            rows_scanned += 1
            payload = json.loads(body)
            for k in ("text", "source_text", "sentence", "context", "original_text", "utterance",
                      "document", "content", "transcript", "document_text"):
                value = payload.get(k)
                if isinstance(value, str) and value:
                    norm = normalize(value)
                    if norm in target_keys:
                        conflicts.add(norm)
            for k in ("exact_text_sha256", "text_sha256", "context_sha256", "utterance_sha256",
                      "document_text_sha256", "folded_text_sha256", "nfkc_folded_text_sha256",
                      "source_text_sha256", "transcript_sha256"):
                checksum = payload.get(k)
                if isinstance(checksum, str) and checksum in question_sha:
                    conflicts.update(question_sha[checksum])
            if kind == "SENTENCE_SEMANTIC_VIEW" and isinstance(query, str) and query:
                norm = normalize(query)
                if norm in target_keys:
                    conflicts.add(norm)
    return conflicts, rows_scanned


def fold_case(record, normalize):
    return tuple(normalize(turn) for turn in record["turns"])


def clean_donors(donors, observed, active, trained, normalize):
    counts = defaultdict(Counter)
    clean = defaultdict(list)
    local = set()
    near = build_near_index(observed)
    for source, rows in donors.items():
        for row in rows:
            turns = fold_case(row, normalize)
            if not turns or not all(turns):
                reason = "blank"
            elif turns in local:
                reason = "same_turn_sequence"
            elif any(text in active for text in turns):
                reason = "active_sc02"
            elif any(text in trained for text in turns):
                reason = "source_train"
            elif any(text in observed for text in turns):
                reason = "old_inputs_or_public_probes"
            elif any(near_match(text, near) for text in turns):
                reason = "near_duplicate_old_inputs"
            else:
                local.add(turns)
                clean[source].append(row)
                reason = "admitted"
            counts[source][reason] += 1
    return clean, counts


def stable_document_selection(rows, n, excluded=None):
    excluded = excluded or set()
    groups = defaultdict(list)
    for row in rows:
        if row["cluster"] not in excluded:
            groups[row["cluster"]].append(row)
    selection, retained_docs = [], set()
    for doc, members in sorted(groups.items(), key=lambda x: stable("SCVC02-DOC|" + x[0])):
        if len(selection) >= n:
            break
        retained_docs.add(doc)
        selection.extend(sorted(members, key=lambda row: stable(row["id"])))
    return selection, retained_docs


def render_split(folder, dev_rows, hold_rows, public_manifest):
    for label, rows in (("new_dev", dev_rows), ("sealed", hold_rows)):
        question_path = folder / (label + ".input.jsonl")
        truth_path = folder / (label + ".reference.jsonl")
        write_jsonl(question_path, ({key: row[key] for key in ("id", "group", "turns")} for row in rows))
        write_jsonl(truth_path, ({key: value for key, value in row.items() if key != "turns"} | {"split": label}
                                for row in rows))
        public_manifest[label] = {
            "units": len(rows), "turns": sum(len(row["turns"]) for row in rows),
            "by_source": dict(Counter(row["source"] for row in rows)),
            "by_origin": dict(Counter(row["origin"] for row in rows)),
            "reference_levels": dict(Counter(row["reference"]["mode"] for row in rows)),
            "input_sha256": digest(question_path), "reference_sha256": digest(truth_path),
        }


def seal(options):
    data, source_pins = load_treebanks(options.project / "build")
    normalize, normalization = simplified_converter()
    observed, old_hashes = read_old_inputs(options.old, normalize)
    if options.extra_controls:
        data["TEACHER-EVALUATOR-ONLY"] = list(records(options.extra_controls))
    for item in records(options.public_probes):
        text = item["input"]
        observed.update(normalize(turn) for turn in ([text] if isinstance(text, str) else text))
    question_keys, question_sha = set(), defaultdict(set)
    for rows in data.values():
        for row in rows:
            for text in row["turns"]:
                normalized = normalize(text)
                question_keys.add(normalized)
                for variant in (text, key(text), normalized):
                    question_sha[stable(variant)].add(normalized)
    active, scanned = scan_active(options.source, question_keys, question_sha, normalize)
    trained, train_counts, train_files = train_collisions(options.old, question_keys, normalize)
    sources, rejected = clean_donors(data, observed, active, trained, normalize)
    dev_human = sources["UD-CFL"]
    dev_ped, reserved = stable_document_selection(sources["UD-BEGINNER"], max(0, 1500 - len(dev_human)))
    dev = dev_human + dev_ped
    hold = sources["UD-HK"] + [row for row in sources["UD-BEGINNER"] if row["cluster"] not in reserved]
    hold += sources.get("TEACHER-EVALUATOR-ONLY", [])
    if set(map(lambda row: fold_case(row, normalize), dev)) & set(map(lambda row: fold_case(row, normalize), hold)):
        raise ValueError("question split leak")
    report = {
        "version": "SCVC02-CUSTODY-1", "access": "inherited assessment questions scanned for overlap; new labels evaluator-only",
        "normalization": normalization, "excluded_by_reason": rejected, "source_pins": source_pins,
        "old_input_sha256": old_hashes, "public_dev_probes_sha256": digest(options.public_probes),
        "active_sc02_rows_scanned": scanned, "active_sc02_matched_normalized": len(active),
        "literal_source_training_check": {"pinned_files": train_files, "text_rows": train_counts,
                                          "exact_normalized_collisions": len(trained)},
        "old_normalized_turn_keys": len(observed),
        "near_duplicate_check": "old pinned questions only, character 4-gram Jaccard >=0.83, len>=10",
        "known_scope_gap": "No whole-session native target added; HK transcripts scored as individual UD sentences.",
        "primary_profiles": "HK Mandarin speech, CFL learner essays, Beginner curated grammar examples separately.",
        "teacher_controls_sha256": digest(options.extra_controls) if options.extra_controls else None,
        "private_folder": str(options.output),
    }
    options.output.mkdir(exist_ok=False, parents=True)
    render_split(options.output, dev, hold, report)
    with options.manifest.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({item: report[item] for item in ("new_dev", "sealed", "active_sc02_rows_scanned")},
                     ensure_ascii=False))


def main():
    parser = ArgumentParser(description=__doc__)
    for arg in ("project", "old", "source", "public-probes", "output", "manifest"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--extra-controls", type=Path)
    seal(parser.parse_args())


if __name__ == "__main__":
    main()
