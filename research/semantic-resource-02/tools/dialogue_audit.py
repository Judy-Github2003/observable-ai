"""Codex, 2026-12-01. Audit local dialogue releases and build private overlap inputs."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

from dialogue_acquire import digest


CONTACT_FORM = re.compile(r"\b[\w.%+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\d)1[3-9]\d{9}(?!\d)")
PERSON_TAGS = {"nr", "xnr"}


def add_row(output, counts, text, split=None, document_id=None):
    if not isinstance(text, str) or not text.strip():
        counts["empty_text_records"] += 1
        return
    if CONTACT_FORM.search(text):
        counts["contact_pattern_suppressed"] += 1
        return
    row = {"text": text}
    if split:
        row["split"] = split
    if document_id:
        row["document_id"] = document_id
    output.write(json.dumps(row, ensure_ascii=False) + "\n")
    counts["private_overlap_rows"] += 1


def zip_member(inventory, archive, info):
    # The private member manifest intentionally retains original identifiers but
    # only its digest and aggregate size leave the private area.
    with archive.open(info) as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    inventory.append({"path": info.filename, "bytes": info.file_size, "sha256": sha256})


def crosswoz(directory, output, manifest):
    totals = Counter()
    splits = {}
    native_ids = set()
    dialog_types = Counter()
    for source_split, split in (("train", "train"), ("val", "dev"), ("test", "test")):
        scope = Counter()
        with ZipFile(directory / f"{source_split}.json.zip") as archive:
            members = [info for info in archive.infolist() if not info.is_dir()]
            if len(members) != 1:
                raise ValueError("Expected one CrossWOZ dialogue JSON per split")
            zip_member(manifest, archive, members[0])
            with archive.open(members[0]) as stream:
                dialogues = json.load(stream)
        for index, (native_id, dialogue) in enumerate(dialogues.items(), 1):
            scope["dialogues"] += 1
            dialog_types[dialogue.get("type", "unspecified")] += 1
            if native_id in native_ids:
                scope["native_ids_reused_across_splits"] += 1
            native_ids.add(native_id)
            turns = dialogue["messages"]
            scope["breaks_in_role_alternation"] += sum(
                left["role"] == right["role"] for left, right in zip(turns, turns[1:])
            )
            for message in turns:
                scope["turns"] += 1
                scope["turns_with_act_field"] += "dialog_act" in message
                scope["turns_with_nonempty_acts"] += bool(message.get("dialog_act"))
                scope["acts"] += len(message.get("dialog_act", []))
                role = {"sys": "system", "usr": "user"}.get(message["role"], "unexpected")
                scope[f"{role}_turns"] += 1
                scope["user_state_field"] += "user_state" in message
                scope["system_state_field"] += "sys_state" in message
                add_row(output, scope, message.get("content"), split, f"{split}:{index:05}")
        splits[split] = dict(scope)
        totals.update(scope)
    return {**totals, "splits": splits, "source_dialogue_type_counts": dict(dialog_types)}


def hkcancor(directory, output, manifest):
    totals = Counter()
    tags = Counter()
    with ZipFile(directory / "hkcancor-utf8.zip") as archive:
        members = [info for info in archive.infolist() if not info.is_dir()]
        for ordinal, info in enumerate(members, 1):
            zip_member(manifest, archive, info)
            if not info.filename.startswith("utf8/"):
                totals["archive_documentation_members"] += 1
                continue
            totals["transcript_members"] += 1
            inside = False
            tokens = []
            identified_person = False
            for row in archive.read(info).decode("utf-8-sig").splitlines():
                marker = row.strip()
                if marker == "<sent>":
                    if inside:
                        raise ValueError("Nested HKCanCor utterance start")
                    inside = True
                    tokens = []
                    identified_person = False
                elif marker == "</sent>":
                    if not inside:
                        raise ValueError("Unbalanced HKCanCor utterance close")
                    inside = False
                    totals["marked_utterance_segments"] += 1
                    if identified_person:
                        totals["person_tag_utterances_suppressed"] += 1
                    else:
                        add_row(output, totals, "".join(tokens), document_id=f"transcript:{ordinal:03}")
                elif inside:
                    token = marker.split("/")
                    if len(token) == 4 and token[-1] == "":
                        word, tag, romanization, _ = token
                        tokens.append(word)
                        tags[tag] += 1
                        totals["slash_delimited_token_rows"] += 1
                        totals["token_rows_with_pos"] += bool(tag)
                        totals["token_rows_with_romanization"] += bool(romanization)
                        identified_person |= tag.lower() in PERSON_TAGS
                    elif marker:
                        totals["other_nonblank_rows_inside_utterances"] += 1
            if inside:
                raise ValueError("Unbalanced HKCanCor utterance end at end of file")
    return {**totals, "native_pos_tags": len(tags)}


def matches_span(text, span, value):
    if not isinstance(span, list) or len(span) != 2 or not all(type(x) is int for x in span):
        return False
    start, stop = span
    # AS-SRL counts Unicode codepoints from one with inclusive ends.
    return 1 <= start <= stop <= len(text) and text[start - 1:stop] == value


def assrl(directory, output, manifest):
    totals = Counter()
    splits = {}
    ids = set()
    roles = Counter()
    for split in ("train", "dev", "test"):
        scope = Counter()
        path = directory / f"aishell_srl_{split}_data_audio.json"
        manifest.append({"path": path.name, "bytes": path.stat().st_size, "sha256": digest(path)})
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                item = json.loads(line)
                scope["annotated_transcript_rows"] += 1
                scope["repeated_native_ids_so_far"] += item["id"] in ids
                ids.add(item["id"])
                for frame in item["srl"]:
                    scope["predicate_frames"] += 1
                    scope["predicate_span_mismatches"] += not matches_span(
                        item["sentence"], frame["position"], frame["pred"]
                    )
                    for argument in frame["arguments"]:
                        scope["argument_roles"] += 1
                        roles[argument["role"]] += 1
                        scope["argument_span_mismatches"] += not matches_span(
                            item["sentence"], argument["position"], argument["value"]
                        )
                add_row(output, scope, item["sentence"], split)
        splits[split] = dict(scope)
        totals.update(scope)
    return {**totals, "splits": splits, "role_label_counts": dict(sorted(roles.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_root", type=Path)
    args = parser.parse_args()
    overlap = args.private_root / "overlap"
    overlap.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for resource, audit in (("CROSSWOZ", crosswoz), ("HKCANCOR", hkcancor), ("AS-SRL", assrl)):
        manifest = []
        with (overlap / f"{resource}.jsonl").open("w", encoding="utf-8", newline="\n") as output:
            summaries[resource] = audit(args.private_root / "downloads" / resource, output, manifest)
        manifest_path = args.private_root / "downloads" / resource / "member-manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        summaries[resource]["private_manifest_files"] = len(manifest)
        summaries[resource]["private_manifest_members_bytes"] = sum(row["bytes"] for row in manifest)
        summaries[resource]["private_manifest_path"] = manifest_path.relative_to(args.private_root.parent).as_posix()
        summaries[resource]["private_manifest_bytes"] = manifest_path.stat().st_size
        summaries[resource]["private_manifest_sha256"] = digest(manifest_path)
    print(json.dumps(summaries, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
