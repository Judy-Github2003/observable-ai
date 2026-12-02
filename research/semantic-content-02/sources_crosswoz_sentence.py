"""Codex, 2026-12-02. CrossWOZ utterance intent frames on a disjoint student split."""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from unicodedata import category, normalize
from zipfile import ZipFile

from sources_annotation import (
    CONTACT,
    NEVER_DIALOGUE_SLOTS,
    PinnedSource,
    _fingerprint,
    _hash,
    _safe_dialogue_value,
)


NAME_OR_PLACE_SLOTS = {"名称", "出发地", "目的地", "出发地附近地铁站", "目的地附近地铁站",
                       "周边景点", "周边餐馆", "周边酒店"}
NONCONTACT_VALUES = {"推荐菜", "酒店设施"}
ACTIVE_DIALOGUE_TARGET = 55_000
ACTS = {"Inform", "Request", "Recommend", "NoOffer", "Select", "General"}
DOMAINS = {"景点", "餐馆", "酒店", "地铁", "出租"}


def _folded_key(text, normalization="NFC"):
    normalized = normalize(normalization, text)
    return _hash("".join(char for char in normalized
                         if not char.isspace() and not category(char).startswith("P")))


def _dialogues(source, split):
    archive_member = split + ".json"
    archive_path, digest = source.file(archive_member + ".zip")
    with ZipFile(archive_path) as archive:
        if [row.filename for row in archive.infolist() if not row.is_dir()] != [archive_member]:
            raise ValueError("Unexpected CrossWOZ private archive structure")
        with archive.open(archive_member) as raw:
            return json.load(raw), digest


def _snapshot_path(project_root):
    return Path(project_root).resolve() / "build/semantic-content-02/private/crosswoz-active-turns.json"


def freeze_active_dialogue_turns(project_root):
    """Snapshot the committed dialogue allocation in a separate process before production."""
    snapshot_path = _snapshot_path(project_root)
    db_path = snapshot_path.with_name("release.sqlite")
    if not db_path.is_file():
        raise ValueError("CrossWOZ sentence projection requires the committed DIALOGUE allocation")
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        db.execute("BEGIN")
        files = dict(db.execute("SELECT id,digest FROM batch WHERE json_extract(detail,'$.category')='DIALOGUE'"))
        rows = db.execute(
            "SELECT body FROM knowledge WHERE category='DIALOGUE' AND source='CROSSWOZ'"
        )
        turns = set()
        used_batches = set()
        count = 0
        for (body,) in rows:
            record = json.loads(body)
            raw = record["semantic_payload"]
            if record["status"] != "ACTIVE" or record["source_lineage"][0]["source_split"] != "train":
                raise ValueError("CrossWOZ dialogue snapshot includes an invalid or held-out record")
            turns.add((str(raw["native_dialogue_id"]), raw["native_turn_index"]))
            used_batches.add(record["batch_id"])
            count += 1
        if count != ACTIVE_DIALOGUE_TARGET or used_batches != files.keys():
            raise ValueError(f"CrossWOZ dialogue snapshot expected {ACTIVE_DIALOGUE_TARGET} committed assertions, observed {count}")
        snapshot = {"native_source": "CROSSWOZ", "source_split": "train", "active_dialogue_record_count": count,
                    "turns": [list(x) for x in sorted(turns)], "batch_fingerprints": files}
        snapshot["snapshot_sha256"] = _fingerprint(snapshot)
    if snapshot_path.exists():
        if json.loads(snapshot_path.read_bytes()) != snapshot:
            raise ValueError("Frozen CrossWOZ turn selection drifted; retain the old receipt")
    else:
        with snapshot_path.open("x", encoding="utf8", newline="\n") as handle:
            json.dump(snapshot, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
    return {"source_turns": len(turns), "active_records": count,
            "batch_fingerprints": files, "snapshot_sha256": snapshot["snapshot_sha256"]}


def active_dialogue_turns(project_root):
    """Read the small frozen guard without opening the active database."""
    snapshot = json.loads(_snapshot_path(project_root).read_bytes())
    declared = snapshot.pop("snapshot_sha256")
    if (_fingerprint(snapshot) != declared or snapshot["active_dialogue_record_count"] != ACTIVE_DIALOGUE_TARGET
            or snapshot["native_source"] != "CROSSWOZ" or snapshot["source_split"] != "train"
            or not snapshot["batch_fingerprints"]):
        raise ValueError("CrossWOZ residual sentence source guard is absent, incomplete, or changed")
    return {tuple(x) for x in snapshot["turns"]}


def _intent_role(text, action, domain, slot, value):
    if slot in NEVER_DIALOGUE_SLOTS or CONTACT.search(str(value)):
        return None
    if action not in ACTS or action != "General" and domain not in DOMAINS:
        raise ValueError("CrossWOZ source role taxonomy differs")
    if action == "General":
        return {"intent": action, "domain": domain, "slot": slot, "status": "CONVENTIONAL_ACT"}
    if action == "Request" and slot != "none":
        return {"intent": action, "domain": domain, "slot": slot, "status": "REQUESTED_SLOT"}
    if slot in NAME_OR_PLACE_SLOTS:
        return {"intent": action, "domain": domain, "slot": slot, "status": "REDACTED_ENTITY_VALUE"}
    role = {"intent": action, "domain": domain, "slot": slot, "status": "NATIVE_ROLE_WITHOUT_ALIGNED_VALUE"}
    if isinstance(value, str) and value and value not in {"?", "none", "None"}:
        accepted = _safe_dialogue_value(slot, value)
        if accepted is None and slot in NONCONTACT_VALUES and re.fullmatch(r"[\u3400-\u9fff、，·]{1,32}", value):
            accepted = value
        if accepted is not None:
            spans = [{"start": found.start(), "end": found.start() + len(accepted)}
                     for found in re.finditer(r"(?=" + re.escape(accepted) + ")", text)]
            if spans:
                role.update(status="GROUNDED_VALUE" if len(spans) == 1 else "GROUNDED_VALUE_AMBIGUOUS_SPAN",
                            value=accepted, source_candidates=spans)
    return role


def _qualified_risawoz_text_keys(project_root):
    # Compare only eligible RiSAWOZ frames that can enter the student. Fold
    # width, whitespace and punctuation without merging distinct lexical labels.
    from sources_extra_sentence import risawoz_sentence_views

    keys = {_folded_key(row["query"], "NFKC") for row in risawoz_sentence_views(project_root)}
    if not keys:
        raise ValueError("The paired RiSAWOZ comparison set is missing")
    return keys


def crosswoz_sentence_views(project_root, *, excluded_turns=None, excluded_text=None):
    """Complete native utterance frames over eligible residual TRAIN turns only."""
    excluded_turns = active_dialogue_turns(project_root) if excluded_turns is None else excluded_turns
    source = PinnedSource(project_root, "CROSSWOZ")
    excluded_digest = _fingerprint(sorted(excluded_turns))
    excluded_text = _qualified_risawoz_text_keys(project_root) if excluded_text is None else excluded_text
    comparison_digest = _fingerprint(sorted(excluded_text))
    heldout_text = set()
    for split in ("val", "test"):
        dialogues, _ = _dialogues(source, split)
        heldout_text.update(_folded_key(turn["content"]) for item in dialogues.values() for turn in item["messages"])
    dialogues, digest = _dialogues(source, "train")
    seen = set()
    for native_id, dialogue in dialogues.items():
        group = f"train:{native_id}"
        for turn_index, utterance in enumerate(dialogue["messages"]):
            if (native_id, turn_index) in excluded_turns:
                continue
            text, speaker = utterance["content"], utterance["role"]
            folded_hash = _folded_key(text, "NFKC")
            if CONTACT.search(text) or _folded_key(text) in heldout_text or folded_hash in excluded_text:
                continue
            ordered = {}
            omitted = 0
            for i, (action, domain, slot, value) in enumerate(utterance["dialog_act"]):
                role = _intent_role(text, action, domain, slot, value)
                if role is None:
                    omitted += 1
                else:
                    ordered.setdefault(_fingerprint(role), (i, role))
            grounded = [role for _, role in ordered.values() if role["status"] in {
                "REQUESTED_SLOT", "GROUNDED_VALUE", "GROUNDED_VALUE_AMBIGUOUS_SPAN"
            }]
            if not grounded:
                continue
            if speaker not in {"usr", "sys"}:
                raise ValueError("Unexpected native CrossWOZ speaker role")
            text_hash = _hash(text)
            signature = [_folded_key(text), speaker, sorted(ordered)]
            footprint = _fingerprint(signature)
            if footprint in seen:
                continue
            seen.add(footprint)
            salient = grounded[0]
            payload = {"view": "crosswoz-utterance-intent-frame", "annotation_scheme": "CrossWOZ",
                       "native_dialogue_id": native_id, "native_turn_index": turn_index,
                       "source_member": "train.json", "speaker_role": speaker, "text_sha256": text_hash,
                       "nfkc_folded_text_sha256": folded_hash,
                       "risawoz_comparison_scope_sha256": comparison_digest,
                       "intent_roles": [{"source_act_index": i, **role} for i, role in ordered.values()],
                       "privacy_filtered_act_count": omitted,
                       "exclusion_turn_snapshot_sha256": excluded_digest,
                       "text_character_count": len(text)}
            query = f"{salient['intent']}:{salient['domain']}:{salient['slot']}"
            key = f"{group}:turn-{turn_index}:{text_hash}:native-intent-frame"
            yield source.row("SENTENCE_SEMANTIC_VIEW", key, digest=digest, split="train", group=group,
                             query=query, payload=payload, signature=signature)


def interpret_crosswoz_sentence(payload):
    """Construct an utterance-level frame preserving binding uncertainty and local scope."""
    if payload["view"] != "crosswoz-utterance-intent-frame" or payload["speaker_role"] not in {"usr", "sys"}:
        raise ValueError("Incompatible native dialogue frame")
    spans_limit = payload["text_character_count"]
    clauses = []
    grounded = 0
    for role in payload["intent_roles"]:
        if role["slot"] in NEVER_DIALOGUE_SLOTS:
            raise ValueError("Disallowed native contact role")
        statement = {"intent": role["intent"], "domain": role["domain"], "role": role["slot"],
                     "kind": role["status"], "source_act_index": role["source_act_index"]}
        if role["status"] == "REQUESTED_SLOT":
            if role["intent"] != "Request":
                raise ValueError("Native request required for an unbound question role")
            statement["variable"] = {"domain": role["domain"], "slot": role["slot"]}
            grounded += 1
        if role["status"] in {"GROUNDED_VALUE", "GROUNDED_VALUE_AMBIGUOUS_SPAN"}:
            value, spans = role["value"], role["source_candidates"]
            unique = role["status"] == "GROUNDED_VALUE"
            if not spans or unique != (len(spans) == 1) or any(
                not 0 <= span["start"] < span["end"] <= spans_limit
                or span["end"] - span["start"] != len(value) for span in spans
            ):
                raise ValueError("Invalid source role offset candidates")
            binding = {"value": value, "candidates": spans}
            if unique:
                binding["selected"] = spans[0]
            statement["binding"] = binding
            grounded += 1
        clauses.append(statement)
    if grounded == 0:
        raise ValueError("Frame has no requested or aligned semantic role")
    return {"type": "DialogueUtteranceIntentFrame", "namespace": "CrossWOZ",
            "dialogue": payload["native_dialogue_id"], "turn": payload["native_turn_index"],
            "speaker": payload["speaker_role"], "scope": payload["text_sha256"],
            "clauses": clauses, "authority": "source-dialogue-only",
            "privacy_filtered_act_count": payload["privacy_filtered_act_count"]}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(freeze_active_dialogue_turns(args.root), ensure_ascii=False, sort_keys=True))
