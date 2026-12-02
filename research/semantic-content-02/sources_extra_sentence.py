"""RiSAWOZ author-native NLU frames, licensed for local noncommercial use.

Codex, 2026-12-02. The derived NLU release supplies codepoint spans in its
token-concatenated text. Conversation groups are split-local boundaries from
native empty history, with no assumed equality to original transcript IDs.
"""

from collections import Counter, defaultdict
from hashlib import file_digest, sha1, sha256
import json
from pathlib import Path
import re
import unicodedata
import zipfile


SOURCE = "RISAWOZ-NLU"
VERSION = "EMNLP2020-1e2d3be"
SCHEME = "RiSAWOZ-2020-original-NLU"
COMMIT = "1e2d3be2b25a0540519db1664a172d85ddd62b29"
DATA_SHA256 = "d632acf91cdd91e14e3c5da7ea6874557cb527d4ccc73037660243b1b0614d46"
GIT_BLOB = "a7bc0587d1055b707932235b368724601fd1bcc0"
REPO = "https://github.com/terryqj0107/RiSAWOZ"
OFFICIAL = "https://raw.githubusercontent.com/terryqj0107/RiSAWOZ/" + COMMIT + "/RiSAWOZ-data/task1-data-NLU.zip"
DATA_TERMS = REPO + "/blob/" + COMMIT + "/README.md#data-license"
CODE_TERMS = REPO + "/blob/" + COMMIT + "/LICENSE"
ATTRIBUTION = "Quan, Zhang, Cao, Li and Xiong. RiSAWOZ, EMNLP 2020. https://aclanthology.org/2020.emnlp-main.67/"
MEMBERS = {"train": "train_data.json", "val": "val_data.json", "test": "test_data.json_all"}
CONTACT = re.compile(r"\d{7,}|(?:\d{3,4}[-－]\d{5,})|[A-Za-z0-9_.+-]+@[A-Za-z0-9_.-]+\.[a-zA-Z]{2,}")
CONTACT_SLOTS = ("电话", "邮箱", "邮编", "手机号", "email")


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")).hexdigest()


def text_identity(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text)
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def verified_archive(root):
    directory = Path(root).resolve() / "build/semantic-content-02/private/extra-sources/RISAWOZ"
    path = directory / "task1-data-NLU.zip"
    if path.stat().st_size != 10295447:
        raise ValueError("RiSAWOZ author archive size changed")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != DATA_SHA256:
            raise ValueError("RiSAWOZ author archive SHA-256 changed")
    data = path.read_bytes()
    if sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest() != GIT_BLOB:
        raise ValueError("RiSAWOZ author git object mismatch")
    return zipfile.ZipFile(path)


def row_text(row):
    if not isinstance(row, list) or len(row) != 5 or not isinstance(row[0], list):
        raise ValueError("RiSAWOZ native row shape")
    return "".join(row[0])


def slot_spans(tokens, labels, diagnostics):
    if len(tokens) != len(labels) or not all(isinstance(word, str) and word for word in tokens):
        raise ValueError("RiSAWOZ source tag and token length mismatch")
    active = None
    span = None
    cursor = 0
    extracted = defaultdict(list)
    for token, label in zip(tokens, labels, strict=True):
        boundary = None
        if label == "O":
            new = None
        else:
            fields = label.split("+", 3)
            if len(fields) != 4 or fields[0] not in {"B", "I"} or not all(fields[1:]):
                diagnostics["unsupported_bio_tag"] += 1
                return None
            boundary, intent, domain, slot = fields
            new = (intent.strip(), domain.strip(), slot.strip())
        terminal = cursor + len(token)
        if new is None or new != active or boundary == "B":
            if active is not None:
                extracted[active].append(span)
            if new is not None and boundary == "I":
                diagnostics["orphan_bio_tag"] += 1
                return None
            span = [cursor, terminal] if new is not None else None
        else:
            span[1] = terminal
        active = new
        cursor = terminal
    if active is not None:
        extracted[active].append(span)
    return dict(extracted)


def build_frames(text, tuples, spans, diagnostics):
    native = defaultdict(set)
    for item in tuples:
        if len(item) != 4 or not all(isinstance(part, str) for part in item):
            raise ValueError("RiSAWOZ native frame tuple malformed")
        intent, domain, slot, value = [part.strip() for part in item]
        if not intent or not domain:
            diagnostics["frame_without_intent_or_domain"] += 1
            continue
        if not slot and value:
            diagnostics["slotless_opaque_value"] += 1
            continue
        if CONTACT.search(value) or any(name in slot for name in CONTACT_SLOTS):
            diagnostics["contact_slot_withheld"] += 1
            return None
        native[intent, domain].add((slot, value))
    if not native:
        diagnostics["empty_frames"] += 1
        return None

    frames = []
    for (intent, domain), slots in sorted(native.items()):
        readings = []
        for slot, value in sorted(slots):
            if not slot:
                continue
            category_spans = spans.get((intent, domain, slot), [])
            literal = [site for site in category_spans if value and text[slice(*site)] == value]
            folded_value = text_identity(value)
            normalized = [site for site in category_spans if folded_value and
                          text_identity(text[slice(*site)]) == folded_value]
            if literal:
                grounding = "NATIVE_BIO_ALIGNED_VALUE"
            elif normalized:
                grounding = "NATIVE_BIO_FOLDED_VALUE"
            elif category_spans:
                grounding = "NATIVE_BIO_CATEGORY_ONLY"
            elif not value:
                grounding = "NATIVE_SLOT_WITHOUT_VALUE"
            else:
                grounding = "NATIVE_TUPLE_VALUE_UNALIGNED"
            readings.append({"slot": slot, "value": value, "grounding": grounding,
                             "native_category_spans": category_spans, "exact_value_spans": literal,
                             "folded_value_spans": normalized})
        frames.append({"intent": intent, "domain": domain, "slots": readings})
    return frames


def interpret_risawoz(payload):
    """Interpret a released native utterance MR in the original WoZ namespace."""
    if payload.get("scheme") != SCHEME or not payload.get("frames"):
        raise ValueError("unsupported RiSAWOZ source frame")
    for frame in payload["frames"]:
        if not frame["intent"] or not frame["domain"] or not isinstance(frame["slots"], list):
            raise ValueError("incomplete native turn frame")
    return {"kind": "SOURCE_TASK_INTENT_VIEW", "frames": payload["frames"],
            "scope": "native task annotation, no executable actions or externally verified fact",
            "speaker_role": payload["speaker_role"]}


def risawoz_sentence_views(project_root, *, diagnostics=None):
    """Yield validated train utterance frames. Validation/test texts stay disjoint."""
    diagnostics = diagnostics if diagnostics is not None else Counter()
    with verified_archive(project_root) as archive:
        if archive.testzip() is not None:
            raise ValueError("RiSAWOZ archive CRC failure")
        excluded = set()
        for split in ("val", "test"):
            member = "task1-data-NLU/" + MEMBERS[split]
            heldout = json.loads(archive.read(member))
            diagnostics[split + "_native_rows"] = len(heldout)
            excluded.update(text_identity(row_text(row)) for row in heldout)
        member = "task1-data-NLU/" + MEMBERS["train"]
        payload = archive.read(member)
        member_sha = sha256(payload).hexdigest()
        train = json.loads(payload)
        del payload

    seen = set()
    group = None
    group_ord = 0
    turn = 0
    previous = []
    for index, row in enumerate(train):
        text = row_text(row)
        tokens, labels, native_flags, tuples, context = row
        if not isinstance(context, list) or not all(isinstance(item, str) for item in context):
            raise ValueError("RiSAWOZ history shape changed")
        diagnostics["train_native_rows"] += 1
        folded = text_identity(text)
        if not context:
            group_ord += 1
            turn = 0
            previous = []
            group = f"train:nlu-boundary-{group_ord}:{digest([index, text])[:16]}"
        elif group is None:
            raise ValueError("RiSAWOZ history begins without a dialogue boundary")
        context_matches = [text_identity(item) for item in context] == previous[-len(context):] if context else True
        previous.append(folded)
        turn += 1
        if not context_matches:
            diagnostics["history_not_aligned"] += 1
        if not folded or folded in excluded:
            diagnostics["empty_or_heldout_text_excluded"] += 1
            continue
        if CONTACT.search(text):
            diagnostics["contact_text_withheld"] += 1
            continue
        spans = slot_spans(tokens, labels, diagnostics)
        if spans is None:
            continue
        frames = build_frames(text, tuples, spans, diagnostics)
        if not frames:
            continue

        # The native NLU member does not carry original speaker metadata.
        # Slot binding/intent are scoped to the source annotation, and no
        # inference is made from an unmatched support history.
        claims = [(frame["intent"], frame["domain"],
                   [(slot["slot"], slot["value"]) for slot in frame["slots"]]) for frame in frames]
        canon = digest({"text": folded, "frames": claims})
        if canon in seen:
            diagnostics["duplicate_semantic_frame"] += 1
            continue
        seen.add(canon)
        data = {"scheme": SCHEME, "frames": frames, "speaker_role": "UNSPECIFIED_IN_NATIVE_NLU_MEMBER",
                "source_member": member, "source_member_sha256": member_sha,
                "source_turn": turn, "source_boundary": "NATIVE_EMPTY_HISTORY",
                "native_flags": native_flags, "exact_text_sha256": sha256(text.encode("utf-8")).hexdigest(),
                "history_alignment": "FOLDED_MATCH" if context_matches else "UNALIGNED_UNASSESSED",
                "offset_scope": "token-concatenated utterance, zero-based half-open codepoints",
                "terms": "CC BY-NC 4.0 author data; local-only", "attribution": ATTRIBUTION}
        interpret_risawoz(data)
        diagnostics["SENTENCE_SEMANTIC_VIEW"] += 1
        key = f"{group}:turn-{turn}:row-{index}:native-intent"
        yield {"kind": "SENTENCE_SEMANTIC_VIEW", "key": key, "source": SOURCE, "version": VERSION,
               "file_sha": DATA_SHA256, "language": "zh-Hans-Mandarin-Modern", "payload": data,
               "query": text, "origin": "SOURCE_NORMALIZED", "split": "train", "group": group,
               "span": {"start": 0, "end": len(text), "offset_unit": "unicode_codepoint", "end_exclusive": True},
               "semantic_key": canon}
    diagnostics["train_native_conversation_boundaries"] = group_ord


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    args = cli.parse_args()
    diagnostics = Counter()
    for _ in risawoz_sentence_views(args.project, diagnostics=diagnostics):
        pass
    print(json.dumps(diagnostics, ensure_ascii=False, sort_keys=True))
