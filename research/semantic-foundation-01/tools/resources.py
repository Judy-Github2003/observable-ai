"""Read immutable local resources and produce the private OA-Treebank. Codex, 2026-12-01."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
from zipfile import ZipFile

from resources_catalog import AUDIT_DATE, UD, MANIFEST_FOUNDATION_SHA, official_sources

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from sfo.treebank import (VERSION, VIEWS, file_record, frame_observation, json_line, load_syntax,
                          split_collisions, ud_records, validate_sentence)


def write_text(path, text):
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", newline="\n") as file:
        file.write(text)
        name = file.name
    Path(name).replace(path)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def read_registry(path):
    return {row["source_id"]: row for row in json.loads(path.read_text(encoding="utf-8"))["sources"]}


def syntax_bundle(identifier, raw_dir, expected=None):
    repository, sha, _, prefix, *_ = UD[identifier]
    path = raw_dir / identifier / "repository.zip"
    if not path.is_file():
        raise FileNotFoundError(f"Missing pinned official ZIP {path}")
    receipt = file_record(path, f"{identifier}/repository.zip")
    if expected is not None and receipt != expected:
        raise ValueError(f"Official ZIP hash or byte length drift for {identifier}")
    root = f"UD_{repository}-{sha}"
    with ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC failure in {identifier}: {bad}")
        names = sorted(info.filename for info in archive.infolist() if not info.is_dir())
        selected = [name for name in names if name in {f"{root}/README.md", f"{root}/LICENSE.txt", f"{root}/stats.xml"}
                    or name.startswith(f"{root}/{prefix}-ud-") and name.count("/") == 1 and name.endswith(".conllu")]
        if len(selected) < 4 or f"{root}/LICENSE.txt" not in selected:
            raise ValueError(f"Missing expected UTF-8 release files for {identifier}")
        # Read only allowlisted released files. In particular, CFL contains a directory labeled not-to-release.
        for name in selected:
            output = raw_dir / identifier / name
            output.parent.mkdir(parents=True, exist_ok=True)
            data = archive.read(name)
            if output.exists() and output.read_bytes() != data:
                raise ValueError(f"Local extracted file differs from verified archive: {name}")
            if not output.exists():
                output.write_bytes(data)
    return receipt, [raw_dir / identifier / name for name in selected]


def fetch(raw_dir, registry, source_ids):
    for identifier in source_ids:
        repo, sha, *_ = UD[identifier]
        path = raw_dir / identifier / "repository.zip"
        path.parent.mkdir(parents=True, exist_ok=True)
        expected = registry[identifier]["files"][0]
        if not path.exists():
            url = f"https://codeload.github.com/UniversalDependencies/UD_{repo}/zip/{sha}"
            request = Request(url, headers={"User-Agent": "OA-Treebank-research/1.0"})
            with NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
                staged = Path(stream.name)
                with urlopen(request, timeout=40) as response:
                    while chunk := response.read(1 << 20):
                        stream.write(chunk)
                        if stream.tell() > expected["bytes"]:
                            raise ValueError(f"Official response exceeds verified byte length: {identifier}")
            if file_record(staged, expected["path"]) != expected:
                raise ValueError(f"Official ZIP fingerprint mismatch for {identifier}; preserved {staged.name}")
            staged.replace(path)
        syntax_bundle(identifier, raw_dir, expected)


def foundation_inventory(found_root, registry):
    frozen = PROJECT.parent / "nlp-foundation-01" / "resource_manifest.json"
    manifest = json.loads(frozen.read_text(encoding="utf-8"))
    original = {row["source_id"]: row for row in manifest}
    replay_root = found_root / "normalized-replay"
    replay = json.loads((replay_root / "conversion_manifest.json").read_text(encoding="utf-8"))
    replay_entries = {row["source_id"]: row for row in replay["sources"]}
    for identifier in ("COW-1.1", "OMW-EN-2.0", "HOWNET-OPEN", "CFN-1.0-DOC-SAMPLES", "CPB-1.0-PREVIEW"):
        rec = registry[identifier]
        locked = original[identifier]
        rec["version"] = locked["version"]
        rec["retrieved_at"] = locked["retrieved_at"]
        rec["quality_profile"]["upstream_ref"] = locked["upstream_ref"]
        rec["files"] = []
        for source_file in locked["files"]:
            rel = source_file["path"]
            actual = file_record(found_root / "raw" / rel, rel)
            if actual["sha256"] != source_file["sha256"]:
                raise ValueError(f"Frozen source fingerprint mismatch: {rel}")
            rec["files"].append(actual | {"storage": "prior Foundation raw"})
        local = replay_entries[identifier]
        output = replay_root / f"{identifier}.jsonl"
        actual = file_record(output, f"{identifier}.jsonl")
        if actual["sha256"] != local["output"]["sha256"]:
            raise ValueError(f"Frozen replay fingerprint mismatch: {identifier}")
        rec["files"].append(actual | {"storage": "prior Foundation normalized replay"})
        rec["local_counts"] = {"frozen_normalized_records": local["records"]}
        rec["quality_profile"]["reproducibility"] = f"FROZEN_NLP_FOUNDATION_01_{MANIFEST_FOUNDATION_SHA}"
    return original


def project_ud(source, files, adapter, sentences, quarantine):
    for file in files:
        recorded = file_record(file)
        split = file.stem.rsplit("-", 1)[-1].upper()
        if split not in {"TRAIN", "DEV", "TEST"}:
            raise ValueError(f"Unrecognized source split: {file.name}")
        for row, issue in ud_records(file, source, recorded, split, adapter):
            if issue is not None:
                quarantine.append(issue)
            else:
                sentences.append(row)


def aggregate(sentences):
    profiles, sources, views, issues = Counter(), Counter(), Counter(), Counter()
    per_source = {}
    for row in sentences:
        source = row["source_refs"][0]["source_id"]
        profiles[row["language_profile"]] += 1
        sources[source] += 1
        views.update(key for key in VIEWS if row["views"][key] is not None)
        issues.update(item["code"] for item in row["views"]["alignment_diagnostics"])
        counts = per_source.setdefault(source, Counter())
        counts.update([row["split"], row["source_refs"][0]["document_basis"]])
        for token in row["views"]["tokens"] or []:
            counts["tokens_total"] += 1
            counts["word_tokens"] += token.get("node_kind", "word") == "word"
            counts["unresolved_token_spans"] += token.get("alignment") == "UNALIGNED"
        counts["dependencies"] += len(row["views"]["dependencies"] or [])
    return {"language_profiles": dict(profiles), "source_sentence_counts": dict(sources), "source_details": per_source,
            "nonempty_view_sentences": dict(views), "alignment_diagnostics": dict(issues)}


def convert(raw_dir, found_root, private, public, replay_registry):
    registry = {row["source_id"]: row for row in official_sources()}
    prior = foundation_inventory(found_root, registry)
    adapter = load_syntax()
    sentences, quarantine = [], []
    old = registry["UD-GSDSIMP-R2.17"]
    prior_ud = prior["UD-ZH-GSDSIMP"]
    old_paths = {}
    for source_file in prior_ud["files"]:
        rel = source_file["path"]
        path = found_root / "raw" / rel
        actual = file_record(path, rel)
        if actual["sha256"] != source_file["sha256"]:
            raise ValueError(f"Frozen CoNLL-U hash mismatch: {rel}")
        old["files"].append(actual | {"storage": "prior Foundation raw"})
        if path.suffix == ".conllu":
            old_paths[path.name] = (path, actual["sha256"])
    release_diff = []
    for identifier in UD:
        source = registry[identifier]
        expected = replay_registry[identifier]["files"][0] if replay_registry else None
        receipt, acquired = syntax_bundle(identifier, raw_dir, expected)
        source["files"] = [receipt] + [file_record(path, path.relative_to(raw_dir).as_posix()) for path in acquired]
        source["quality_profile"]["reproducibility"] = "IMMUTABLE_OFFICIAL_GITHUB_ARCHIVE_SHA256_VERIFIED"
        source["retrieved_at"] = AUDIT_DATE
        files = [path for path in acquired if path.suffix == ".conllu"]
        project_ud(source, files, adapter, sentences, quarantine)
        if identifier == "UD-GSDSIMP":
            for path in files:
                old_sha = old_paths[path.name][1]
                new_sha = file_record(path)["sha256"]
                release_diff.append({"path": path.name, "r2.17_sha256": old_sha, "r2.19_sha256": new_sha,
                                     "byte_identical": old_sha == new_sha})
    historical_sentences, historical_quarantine = [], []
    project_ud(old, [pair[0] for pair in old_paths.values()], adapter, historical_sentences, historical_quarantine)
    old["quality_profile"]["reproducibility"] = "FROZEN_FINGERPRINT_VERIFIED_EXCLUDED_FROM_NEW_CORPUS"
    old["local_counts"] = aggregate(historical_sentences)["source_details"][old["source_id"]]
    cfn = registry["CFN-1.0-DOC-SAMPLES"]
    with (found_root / "normalized-replay" / "CFN-1.0-DOC-SAMPLES.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = frame_observation(json.loads(line), cfn)
            if row is not None:
                sentences.append(row)
    quality = split_collisions(sentences)
    metrics = aggregate(sentences)
    for identifier, counts in metrics["source_details"].items():
        registry[identifier]["local_counts"].update(counts)
        registry[identifier]["local_counts"]["treebank_sentences"] = metrics["source_sentence_counts"][identifier]
    private.mkdir(parents=True, exist_ok=True)
    public.mkdir(parents=True, exist_ok=True)
    output = private / "sentences.jsonl"
    rejected = private / "quarantine.jsonl"
    with NamedTemporaryFile(dir=private, delete=False, mode="w", encoding="utf-8", newline="\n") as stream:
        for row in sentences:
            validate_sentence(row)
            stream.write(json_line(row) + "\n")
        name = stream.name
    Path(name).replace(output)
    write_text(rejected, "".join(json_line(issue) + "\n" for issue in quarantine))
    manifest = metrics | {"version": VERSION, "rights_boundary": "PRIVATE_LOCAL_ONLY",
                          "total_treebank_sentences": len(sentences), "published_documentation_examples": int(cfn["local_counts"].get("treebank_sentences", 0)),
                          "quarantined": len(quarantine), "historical_gsdsimp_r2.17_quarantined": len(historical_quarantine),
                          "historical_release_diff": release_diff, "deduplication": quality,
                          "private_files": [file_record(output), file_record(rejected)],
                          "validated_sentence_contract": len(sentences),
                          "split_policy": "SOURCE_SPLITS_PRESERVED; NO_POOLED_TRAIN_TEST_SET; HK_PARALLEL_PROFILES_SEPARATE",
                          "canonical_offset_contract": "unicode_codepoint zero-based half-open; unavailable spans remain null",
                          "frozen_adapter": file_record(PROJECT.parent / "nlp-foundation-01" / "adapters" / "syntax.py")}
    write_json(public / "resource_registry.json", {"version": "1.0.0", "official_metadata_checked_at": AUDIT_DATE,
                                                   "sources": list(registry.values())})
    write_json(public / "treebank_manifest.json", manifest)
    return manifest


def validate(private, registry_file):
    """Replay typed checks and the optional already installed Draft 2020-12 validator."""
    import jsonschema_rs

    schema_base = PROJECT / "schemas"
    source_validator = jsonschema_rs.Draft202012Validator(
        json.loads((schema_base / "source_record.schema.json").read_text(encoding="utf-8")))
    sentence_validator = jsonschema_rs.Draft202012Validator(
        json.loads((schema_base / "treebank_sentence.schema.json").read_text(encoding="utf-8")))
    registry = read_registry(registry_file)
    for source in registry.values():
        source_validator.validate(source)
    ids = set()
    counts = Counter()
    with (private / "sentences.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            sentence_validator.validate(row)
            validate_sentence(row)
            if row["sentence_id"] in ids:
                raise ValueError("duplicate global sentence identity")
            ids.add(row["sentence_id"])
            for ref in row["source_refs"]:
                source = registry[ref["source_id"]]
                if source["version"] != ref["source_release"]:
                    raise ValueError("source version mismatch")
                if ref["source_file_sha256"] not in {file["sha256"] for file in source["files"]}:
                    raise ValueError("unknown source file fingerprint")
                counts[source["source_id"]] += 1
    print(json_line({"schema": "Draft2020-12", "registry_records": len(registry),
                     "sentence_records": len(ids), "source_refs_verified": counts}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "convert", "validate"))
    parser.add_argument("--raw-dir", type=Path)
    parser.add_argument("--foundation-root", type=Path)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--public", type=Path, default=PROJECT)
    parser.add_argument("--registry", type=Path, default=PROJECT / "resource_registry.json")
    parser.add_argument("--bootstrap-receipts", action="store_true",
                        help="Only on first acquisition after independently verifying official pins and archive CRC.")
    args = parser.parse_args()
    if args.action == "fetch":
        if args.raw_dir is None:
            parser.error("fetch requires --raw-dir")
        fetch(args.raw_dir, read_registry(args.registry), UD)
    elif args.action == "validate":
        if args.private is None:
            parser.error("validate requires --private")
        validate(args.private, args.registry)
    else:
        if args.raw_dir is None or args.private is None or args.foundation_root is None:
            parser.error("convert requires --raw-dir, --private and --foundation-root")
        if args.private.resolve().is_relative_to(PROJECT.resolve()):
            parser.error("--private must be outside the shareable research module")
        registry = None if args.bootstrap_receipts else read_registry(args.registry)
        print(json_line(convert(args.raw_dir, args.foundation_root, args.private, args.public, registry)))


if __name__ == "__main__":
    main()
