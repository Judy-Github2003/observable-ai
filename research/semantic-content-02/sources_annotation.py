"""Codex, 2026-12-02. Convert four SR02 resources to explicit, source-locked SC02 records."""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from random import Random
from unicodedata import normalize
from xml.etree import ElementTree
from zipfile import ZipFile


LEDGER = "build/semantic-resource-02/worktree/research/semantic-resource-02"
MANDARIN = "zh-Hans-Mandarin-Modern"
SOURCE_PREFIX = "build/semantic-resource-02/private/downloads"
# Use only native, conversation-local semantics from the acquired dialogue
# annotation. The separate venue database has not been acquired or licensed.
CONTACT = re.compile(
    r"\b[\w.%+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|(?<!\d)0\d{2,3}[- ]?\d{7,8}(?!\d)|[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][A-Z0-9]{5,6}"
)
SAFE_DIALOGUE_VALUE_SLOTS = {
    "人均消费", "评分", "门票", "游玩时间", "价格", "酒店类型", "营业时间", "车型", "源领域",
}
NEVER_DIALOGUE_SLOTS = {"电话", "地址", "车牌", "selectedResults"}


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _fingerprint(value):
    return _hash(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _semantic_text(text):
    # NFC preserves orthographic distinctions; no semantic alias assumptions.
    return normalize("NFC", text)


class PinnedSource:
    """Connect each used file to the prior SR02 verification ledger."""

    def __init__(self, project_root, name):
        self.project_root = Path(project_root).resolve()
        ledger = self.project_root / LEDGER
        reviewed_resources = json.loads((ledger / "metadata/resource_records.json").read_bytes())
        resource = next(row for row in reviewed_resources if row["resource_id"] == name)
        self.name = name
        self.version = resource["version"]
        receipts = json.loads((ledger / "DOWNLOAD_MANIFEST.json").read_bytes())["receipts"]
        receipt = next(row for row in receipts if row["resource_id"] == name)
        if receipt["result"] != "DOWNLOADED":
            raise ValueError(f"{name}: no reviewed local data cover this adapter")
        self.files = {row["path"]: row for row in receipt["files"]}

    def verify(self, relative):
        pin = self.files[relative]
        path = (self.project_root / relative).resolve()
        root = self.project_root / SOURCE_PREFIX / self.name
        if not path.is_relative_to(root.resolve()):
            raise ValueError(f"{self.name}: ledger path escapes source directory")
        if path.stat().st_size != pin["bytes"]:
            raise ValueError(f"{self.name}: size drift for {path.name}")
        with path.open("rb") as stream:
            actual = file_digest(stream, "sha256").hexdigest()
        if actual != pin["sha256"]:
            raise ValueError(f"{self.name}: SHA-256 drift for {path.name}")
        return path, actual

    def file(self, suffix):
        return self.verify(f"{SOURCE_PREFIX}/{self.name}/{suffix}")

    def row(self, kind, key, *, digest, split, group, payload, query, signature,
            span=None, dependencies=()):
        return {
            "kind": kind,
            "key": key,
            "source": self.name,
            "version": self.version,
            "file_sha": digest,
            "language": MANDARIN,
            "payload": payload,
            "query": query,
            "origin": "SOURCE_NORMALIZED",
            "split": split,
            "group": group,
            "span": span,
            "semantic_key": self.name + ":" + kind + ":" + _fingerprint(signature),
            "dependencies": list(dependencies),
            "rights_state": "LOCAL_ONLY",
        }


def _source_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        for ordinal, line in enumerate(stream, 1):
            yield ordinal, json.loads(line)


def _srl_span(text, position, expected):
    if not isinstance(position, list) or len(position) != 2 or not all(type(x) is int for x in position):
        raise ValueError("Malformed AS-SRL source position")
    left, right = position
    if not 1 <= left <= right <= len(text) or text[left - 1:right] != expected:
        raise ValueError("AS-SRL source position does not align to the transcript")
    return {"start": left - 1, "end": right, "basis": "unicode-codepoint-0-half-open",
            "native_start": left, "native_end": right}


def assrl(project_root, splits=("train", "dev", "test")):
    """Read-speech role frames and actual bound arguments, using native labels."""
    source = PinnedSource(project_root, "AS-SRL")
    for split in splits:
        path, digest = source.file(f"aishell_srl_{split}_data_audio.json")
        for ordinal, item in _source_rows(path):
            sentence = item["sentence"]
            native = str(item["id"]).strip()
            exact_text_sha = _hash(sentence)
            transcript_signature = _hash(_semantic_text(sentence))
            group = f"{split}:{native or ordinal}:{exact_text_sha}"
            predicate_rows = []
            seen_frames = set()
            emitted_arguments = set()
            for frame in item["srl"]:
                predicate = frame["pred"]
                pred_span = _srl_span(sentence, frame["position"], predicate)
                frame_key = group + ":p:" + str(pred_span["start"]) + ":" + str(pred_span["end"])
                args = [
                    {"native_role": arg["role"], "value": arg["value"],
                     "span": _srl_span(sentence, arg["position"], arg["value"])}
                    for arg in frame["arguments"]
                ]
                frame_sig = _fingerprint([predicate, pred_span, sorted(_fingerprint(arg) for arg in args)])
                if frame_sig in seen_frames:
                    continue
                seen_frames.add(frame_sig)
                frame_key += ":" + frame_sig
                payload = {
                    "predicate": predicate, "transcript_id": native or None,
                    "text_sha256": exact_text_sha, "predicate_span": pred_span,
                    "roles": args, "annotation_scheme": "AS-SRL/Chinese PropBank 1.0",
                    "genre": "read speech transcript",
                }
                yield source.row("PREDICATE_OCCURRENCE", frame_key, digest=digest, split=split, group=group,
                                 payload=payload, query=predicate,
                                 signature=[transcript_signature, frame_sig], span=pred_span)
                reference = ["PREDICATE_OCCURRENCE", source.name, frame_key]
                predicate_rows.append((reference, frame_sig, payload))
                for arg in args:
                    # The same native frame can repeat a role at genuinely distinct
                    # spans. Repetition of the same label and span is one binding.
                    arg_sig = _fingerprint(arg)
                    binding_key = [transcript_signature, predicate, pred_span, arg_sig]
                    binding_sig = _fingerprint(binding_key)
                    if binding_sig in emitted_arguments:
                        continue
                    emitted_arguments.add(binding_sig)
                    yield source.row(
                        "ARGUMENT_BINDING", f"{frame_key}:role:{arg_sig}", digest=digest, split=split, group=group,
                        payload={"predicate": predicate, "frame": frame_key, "predicate_span": pred_span,
                                 "text_sha256": exact_text_sha, **arg,
                                 "annotation_scheme": "AS-SRL/Chinese PropBank 1.0"},
                        query=predicate, signature=binding_key,
                        span=arg["span"], dependencies=[reference],
                    )
            # Only multi-predicate layouts convey a distinct sentence-level view.
            # No causal, temporal or co-reference relation is added by co-occurrence.
            if len(predicate_rows) > 1:
                yield source.row(
                    "SENTENCE_SEMANTIC_VIEW", group + ":predicate-layout",
                    digest=digest, split=split, group=group,
                    query=sentence, signature=[transcript_signature, sorted(row[1] for row in predicate_rows)],
                    payload={"view": "joint-native-predicate-layout", "text_sha256": exact_text_sha,
                             "source_text": sentence, "interpretation": "observed_predicates_only",
                             "predicates": [r[2] for r in predicate_rows]},
                    dependencies=[r[0] for r in predicate_rows],
                )


def _event_role(event, name, text):
    value = event[name]
    if not isinstance(value, str):
        raise ValueError("Unexpected DocFEE native event role type")
    if not value.strip():
        return None
    matches = [{"start": match.start(), "end": match.start() + len(value)}
               for match in re.finditer(r"(?=" + re.escape(value) + ")", text)]
    return {"native_role": name, "value": value, "candidate_spans": matches,
            "span_basis": "unicode-codepoint-0-half-open", "span_source": "exact-string-search",
            "span_status": "UNALIGNED" if not matches else "UNIQUE" if len(matches) == 1 else "AMBIGUOUS"}


def docfee(project_root, splits=("train", "test")):
    """Locally scoped financial document events and distinct role assertions."""
    source = PinnedSource(project_root, "DOCFEE")
    seen = set()
    for split in splits:
        path, digest = source.file(f"corpus/{split}.jsonl")
        for ordinal, item in _source_rows(path):
            text = item["content"]
            native = item.get("doc_id")
            exact_text_sha = _hash(text)
            text_sig = _hash(_semantic_text(text))
            group = f"{split}:{native or ('line-' + str(ordinal))}:{exact_text_sha}"
            for event in item["events"]:
                event_type = event["event_type"]
                roles = [role for name in sorted(set(event) - {"event_type", "event_id"})
                         if (role := _event_role(event, name, text)) is not None]
                if not isinstance(event_type, str) or not event_type.strip() or not roles:
                    continue
                signature = [text_sig, event_type, [(r["native_role"], r["value"]) for r in roles]]
                event_hash = _fingerprint(signature)
                if event_hash in seen:
                    continue
                seen.add(event_hash)
                key = f"{group}:event:{event_hash}"
                yield source.row(
                    "EVENT_INSTANCE", key, digest=digest, split=split, group=group,
                    query=event_type, signature=signature,
                    payload={"domain": "financial-disclosure", "event_type": event_type,
                             "annotation_scheme": "DocFEE/DFREE",
                             "native_event_id": event.get("event_id"), "native_document_id": native,
                             "document_text_sha256": exact_text_sha, "roles": roles,
                             "claim_authority": "native-annotation-in-financial-document"},
                )
                ref = ["EVENT_INSTANCE", source.name, key]
                for role in roles:
                    name = role["native_role"]
                    yield source.row(
                        "EVENT_ARGUMENT", f"{key}:role:{name}",
                        digest=digest, split=split, group=group, query=event_type,
                        signature=[event_hash, name, role["value"]],
                        payload={"domain": "financial-disclosure", "event": key, "event_type": event_type,
                                 "document_text_sha256": exact_text_sha, **role},
                        span=role["candidate_spans"][0] if role["span_status"] == "UNIQUE" else None,
                        dependencies=[ref],
                    )


def _rst_nodes(document):
    header = document.find("./header/relations")
    body = document.find("./body")
    if header is None or body is None:
        raise ValueError("Missing GCDT RS3 header or body")
    relation_types = defaultdict(set)
    for item in header:
        relation_types[item.attrib["name"]].add(item.attrib["type"])
    nodes = {}
    children = defaultdict(list)
    for node in body:
        native_id = node.attrib["id"]
        if native_id in nodes or node.tag not in {"segment", "group"}:
            raise ValueError("Invalid or duplicate GCDT native node ID")
        nodes[native_id] = node
        if parent := node.get("parent"):
            children[parent].append(native_id)
    if not children.keys() <= nodes.keys():
        raise ValueError("Dangling parent in GCDT source")
    # Determine reachability once to detect source cycles and ambiguous roots.
    visited, pending = set(), [k for k, node in nodes.items() if node.get("parent") is None]
    if len(pending) != 1:
        raise ValueError("GCDT document does not have one source root")
    while pending:
        node = pending.pop()
        if node in visited:
            raise ValueError("Cycle in GCDT source")
        visited.add(node)
        pending.extend(children[node])
    if visited != nodes.keys():
        raise ValueError("Unreachable node in GCDT source")
    return nodes, children, relation_types


def gcdt(project_root, splits=("train", "dev", "test")):
    """Primary GCDT RS3 discourse units and structural/nuclearity relations."""
    source = PinnedSource(project_root, "GCDT")
    for split in splits:
        inputs = sorted(path for path in source.files if f"/data/rs3/{split}/" in path and path.endswith(".rs3"))
        for relative in inputs:
            path, digest = source.verify(relative)
            native_document = path.stem
            group = f"{split}:{native_document}"
            nodes, children, relation_types = _rst_nodes(ElementTree.parse(path).getroot())
            edu_ids = sorted((key for key, node in nodes.items() if node.tag == "segment"), key=int)

            def edu_key(node_id):
                return f"{group}:edu:{node_id}"

            def leaves(node_id):
                if nodes[node_id].tag == "segment":
                    return [node_id]
                return [leaf for child in children[node_id] for leaf in leaves(child)]

            for edu_id in edu_ids:
                edu = nodes[edu_id]
                text = "".join(edu.itertext())
                if not text.strip():
                    raise ValueError("Empty GCDT EDU")
                relation = edu.get("relname")
                parent = edu.get("parent")
                yield source.row(
                    "DISCOURSE_EDU", edu_key(edu_id), digest=digest, split=split, group=group,
                    query=relation or "ROOT", signature=[native_document, edu_id, _hash(text), relation, parent],
                    payload={"native_document_id": native_document, "native_edu_id": edu_id,
                             "annotation_scheme": "GCDT/RS3", "text": text, "text_sha256": _hash(text),
                             "parent_node_id": parent, "attachment_label": relation},
                )
            emitted_multinuclear = set()
            for node_id, node in nodes.items():
                label, parent = node.get("relname"), node.get("parent")
                if label in {None, "span"}:
                    continue
                types = relation_types[label]
                if not types:
                    raise ValueError("GCDT relation absent from native header")
                siblings = sorted(children[parent], key=int)
                peers = [other for other in siblings if nodes[other].get("relname") == label]
                relation_kind = next(iter(types)) if len(types) == 1 else (
                    "multinuc" if nodes[parent].get("type") == "multinuc" and len(peers) > 1 else "rst"
                )
                payload = {"native_document_id": native_document, "annotation_scheme": "GCDT/RS3",
                           "native_label": label, "relation_kind": relation_kind,
                           "native_parent_node_id": parent}
                if relation_kind == "multinuc" and len(peers) > 1:
                    # RS3 encodes each member of one multinuclear relation with
                    # a separate attachment. Preserve those arcs in one assertion.
                    membership = (parent, label)
                    if membership in emitted_multinuclear:
                        continue
                    emitted_multinuclear.add(membership)
                    participant_edus = [leaves(peer) for peer in peers]
                    arguments = [edu for participant in participant_edus for edu in participant]
                    payload.update(native_child_node_ids=peers, participant_edu_lists=participant_edus,
                                   encoding_direction="members-to-group")
                    anchor = parent
                else:
                    dependent = leaves(node_id)
                    # Preserve the whole carrier scope. Neighbors within this
                    # scope are not asserted to be the rhetorical nucleus.
                    partner = [x for x in leaves(parent) if x not in dependent]
                    if not partner:
                        continue
                    arguments = dependent + partner
                    payload.update(native_child_node_id=node_id, encoding_direction="dependent-to-parent",
                                   child_edu_ids=dependent, parent_scope_other_edu_ids=partner,
                                   native_sibling_node_ids=[key for key in siblings if key != node_id])
                    anchor = node_id
                relation_key = f"{group}:attachment:{anchor}:{parent}:{label}:{payload['encoding_direction']}"
                yield source.row(
                    "DISCOURSE_RELATION", relation_key, digest=digest, split=split, group=group,
                    query=label, signature=[native_document, anchor, parent, label, relation_kind],
                    payload=payload,
                    dependencies=[["DISCOURSE_EDU", source.name, edu_key(edu)]
                                  for edu in sorted(set(arguments), key=int)],
                )


def _safe_dialogue_value(slot, value):
    if slot not in SAFE_DIALOGUE_VALUE_SLOTS and not slot.startswith("酒店设施-"):
        return None
    if isinstance(value, str) and len(value) <= 64 and not CONTACT.search(value):
        # Prices, ratings and times permit only their domain units and syntax.
        # Closed-class types are checked explicitly rather than trusting raw values.
        if slot == "酒店类型":
            return value if value in {"经济型", "舒适型", "高档型", "豪华型", "民宿", "无要求"} else None
        if slot == "车型":
            return value if value in {"快车", "专车", "出租车", "顺风车"} else None
        if slot == "源领域":
            return value if value in {"景点", "餐馆", "酒店", "地铁", "出租"} else None
        if slot.startswith("酒店设施-"):
            return value if value in {"有", "没有", "无", "是", "否", "免费", "收费", "yes", "no"} else None
        return value if re.fullmatch(r"[0-9０-９约大概不低于高左右超过小价以下元块钱人均小时分钟天点半午上下至个晚早中秒以上分全年周一二三四五六日每天开放闭免费无：:./%—～+￥≤≥~ <>=\-]+", value) else None
    return None


def crosswoz(project_root, splits=("train", "dev", "test")):
    """Native Wizard-of-Oz acts and safe dialogue-state deltas with source IDs."""
    source = PinnedSource(project_root, "CROSSWOZ")
    for split in splits:
        native_split = "val" if split == "dev" else split
        member = f"{native_split}.json"
        path, digest = source.file(member + ".zip")
        with ZipFile(path) as archive:
            if [x.filename for x in archive.infolist() if not x.is_dir()] != [member]:
                raise ValueError("CrossWOZ split archive member structure changed")
            with archive.open(member) as stream:
                dialogues = json.load(stream)
        for native_id, dialogue in dialogues.items():
            group = f"{split}:{native_id}"
            previous_user = {}
            for turn_index, turn in enumerate(dialogue["messages"]):
                role = turn["role"]
                text = turn["content"]
                if role not in {"usr", "sys"} or not isinstance(text, str):
                    raise ValueError("Unexpected native CrossWOZ turn")
                text_hash = _hash(text)
                key = f"{group}:turn-{turn_index}:{text_hash}"
                if role == "usr":
                    current_user = {(index, domain, field): (value, filled)
                                    for index, domain, field, value, filled in turn["user_state"]
                                    if field not in NEVER_DIALOGUE_SLOTS}
                if CONTACT.search(text):
                    # The suppressed utterance still contributes its actual
                    # predecessor state to later transitions in this dialogue.
                    if role == "usr":
                        previous_user = current_user
                    continue
                emitted_acts = set()
                for verb, domain, field, value in turn["dialog_act"]:
                    if field in NEVER_DIALOGUE_SLOTS or any(CONTACT.search(str(v)) for v in (domain, field, value)):
                        continue
                    if not all(isinstance(value, str) for value in (verb, domain, field)):
                        raise ValueError("Unexpected native CrossWOZ dialogue act structure")
                    payload = {"act": verb, "domain": domain, "slot": field, "speaker_role": role,
                               "native_dialogue_id": str(native_id), "native_turn_index": turn_index,
                               "source_member": member, "utterance_sha256": text_hash,
                               "context": "tourism-task-dialogue", "authority": "dialogue-act"}
                    if safe_value := _safe_dialogue_value(field, value):
                        payload["value"] = safe_value
                    elif field != "none" and isinstance(value, str) and value.strip() not in {"", "?", "none", "None"}:
                        # Preserve whether a native slot is filled without importing
                        # contact data, venue names, prices lacking safe shape or POI facts.
                        payload["has_unspecified_native_value"] = True
                    act_sig = [verb, domain, field, payload.get("value"), payload.get("has_unspecified_native_value")]
                    act_fingerprint = _fingerprint(act_sig)
                    if act_fingerprint in emitted_acts:
                        continue
                    emitted_acts.add(act_fingerprint)
                    yield source.row(
                        "DIALOGUE_ACT", f"{key}:act:{act_fingerprint}",
                        digest=digest, split=split, group=group, query=f"{verb}:{domain}:{field}",
                        payload=payload,
                        signature=[text_hash, role, act_sig],
                    )
                if role == "usr":
                    for (index, domain, field), (value, filled) in current_user.items():
                        old_value, was_filled = previous_user.get((index, domain, field), (None, False))
                        if filled is was_filled and value == old_value:
                            continue
                        if filled is was_filled is False:
                            continue
                        if CONTACT.search(str(value)) or CONTACT.search(str(old_value)):
                            continue
                        transition = {"speaker_role": role, "domain": domain, "slot": field, "native_goal_item": index,
                                      "before_filled": was_filled, "after_filled": filled,
                                      "native_dialogue_id": str(native_id), "native_turn_index": turn_index,
                                      "context": "goal-item-progress", "source_member": member,
                                      "utterance_sha256": text_hash}
                        before = _safe_dialogue_value(field, old_value)
                        after = _safe_dialogue_value(field, value)
                        if filled is was_filled and before == after:
                            continue
                        if before is not None:
                            transition["before_value"] = before
                        if after is not None:
                            transition["after_value"] = after
                        update_sig = [role, domain, field, was_filled, filled, before, after]
                        yield source.row(
                            "DIALOGUE_STATE_UPDATE", f"{key}:usr-state:{index}:{_fingerprint(update_sig)}",
                            digest=digest, split=split, group=group, query=f"{domain}:{field}",
                            payload=transition, signature=[str(native_id), split, turn_index, index, update_sig],
                        )
                    previous_user = current_user
                else:
                    before_state, after_state = turn["sys_state_init"], turn["sys_state"]
                    for domain, upcoming in after_state.items():
                        for field, value in upcoming.items():
                            previous = before_state.get(domain, {}).get(field)
                            if value == previous or field in NEVER_DIALOGUE_SLOTS:
                                continue
                            before = _safe_dialogue_value(field, previous)
                            after = _safe_dialogue_value(field, value)
                            if before == after:
                                continue
                            before_status = "BOUND" if before is not None else "EMPTY" if previous == "" else "UNRESOLVED"
                            after_status = "BOUND" if after is not None else "EMPTY" if value == "" else "UNRESOLVED"
                            update_sig = [role, domain, field, before, after, before_status, after_status]
                            transition = {"speaker_role": role, "domain": domain, "slot": field,
                                          "before_value": before, "after_value": after, "source_member": member,
                                          "before_status": before_status, "after_status": after_status,
                                          "native_dialogue_id": str(native_id), "native_turn_index": turn_index,
                                          "context": "system-query-constraint", "utterance_sha256": text_hash}
                            yield source.row(
                                "DIALOGUE_STATE_UPDATE", f"{key}:sys-state:{_fingerprint(update_sig)}",
                                digest=digest, split=split, group=group, query=f"{domain}:{field}",
                                payload=transition, signature=[str(native_id), split, turn_index, update_sig],
                            )


def assrl_train(project_root):
    return assrl(project_root, ("train",))


def docfee_train(project_root):
    return docfee(project_root, ("train",))


def gcdt_train(project_root):
    return gcdt(project_root, ("train",))


def crosswoz_train(project_root):
    return crosswoz(project_root, ("train",))


def _interpret_role(role, namespace, span_key):
    """Use the published role labels without mapping them across resources."""
    binding = {"namespace": namespace, "label": role["native_role"], "source_value": role["value"]}
    if span_key == "span":
        span = role[span_key]
        if not 0 <= span["start"] < span["end"] or span["end"] - span["start"] != len(role["value"]):
            raise ValueError("Invalid typed role span")
        binding.update(candidate_spans=[span], selected_span=span, source_status="NATIVE_EXACT")
    else:
        spans = role[span_key]
        status = role["span_status"]
        expected = "UNALIGNED" if not spans else "UNIQUE" if len(spans) == 1 else "AMBIGUOUS"
        if status != expected:
            raise ValueError("Role ambiguity inconsistent with candidate spans")
        if any(not 0 <= span["start"] < span["end"] or span["end"] - span["start"] != len(role["value"])
               for span in spans):
            raise ValueError("Invalid event candidate span")
        binding.update(candidate_spans=spans, source_status=status)
        if status == "UNIQUE":
            binding["selected_span"] = spans[0]
    return binding


def _interpret_predicate(payload):
    span = payload["predicate_span"]
    predicate = payload["predicate"]
    if not 0 <= span["start"] < span["end"] or span["end"] - span["start"] != len(predicate):
        raise ValueError("Invalid predicate head span")
    return {"type": "PredicateFrame", "namespace": "AS-SRL/Chinese PropBank 1.0",
            "head": {"surface": predicate, "span": span},
            "text_scope": payload["text_sha256"], "transcript_id": payload["transcript_id"],
            "bindings": [_interpret_role(role, "AS-SRL/Chinese PropBank 1.0", "span")
                         for role in payload["roles"]]}


def interpret_annotation(kind, payload):
    """Build scoped semantic IR for locally acquired annotations.

    The typed results preserve source labels and explicitly compare candidate
    spans. Reading a corpus never promotes its statements to world facts.
    """
    if kind == "PREDICATE_OCCURRENCE":
        return _interpret_predicate(payload)
    if kind == "ARGUMENT_BINDING":
        return {"type": "PredicateArgument", "target_frame": payload["frame"],
                "head": {"surface": payload["predicate"], "span": payload["predicate_span"]},
                "text_scope": payload["text_sha256"],
                "binding": _interpret_role(payload, "AS-SRL/Chinese PropBank 1.0", "span")}
    if kind == "SENTENCE_SEMANTIC_VIEW" and payload.get("view") == "joint-native-predicate-layout":
        frames = sorted((_interpret_predicate(frame) for frame in payload["predicates"]),
                        key=lambda frame: (frame["head"]["span"]["start"], frame["head"]["span"]["end"]))
        if len(frames) < 2 or any(frame["text_scope"] != payload["text_sha256"] for frame in frames):
            raise ValueError("Sentence predicate layout requires multiple frames from one transcript")
        return {"type": "SentencePredicateLayout", "text_scope": payload["text_sha256"],
                "ordering": "surface-order", "frames": frames,
                "cross_frame_causal_or_temporal_links": []}
    if kind == "SENTENCE_SEMANTIC_VIEW" and payload.get("view") == "native-utterance-final-particle-evidence":
        linked = payload["markers"]
        terminal = payload["terminal_punctuation"]
        boundary = {"。": "full-stop", "？": "question-mark", "?": "question-mark",
                    "！": "exclamation-mark", "!": "exclamation-mark"}[terminal]
        cursor = payload["scope"]["end"]
        for marker in linked:
            span = marker["span"]
            if marker["native_pos"] != "y" or span["start"] != cursor or span["end"] - cursor != len(marker["surface"]):
                raise ValueError("Invalid ordered Cantonese utterance-final marker chain")
            cursor = span["end"]
        if not linked or not 0 < payload["scope"]["end"]:
            raise ValueError("Cantonese marker evidence lacks scope")
        return {"type": "UtteranceFinalParticleEvidence", "namespace": "HKCanCor",
                "language_profile": "yue-Hant-HK", "marker_chain": linked, "text_scope": payload["scope"],
                "punctuation_role": boundary, "text_evidence": payload["text_sha256"],
                "utterance_force": "not-determined-by-marker-observation"}
    if kind in {"EVENT_INSTANCE", "EVENT_ARGUMENT"}:
        position_basis = "unicode-codepoint-0-half-open"
        context = {"namespace": "DocFEE/DFREE", "domain": "financial-disclosure",
                   "document_scope": payload["document_text_sha256"], "native_type": payload["event_type"],
                   "position_basis": position_basis, "assertion_scope": "annotation-in-source-document"}
        if kind == "EVENT_INSTANCE":
            actors = [_interpret_role(role, context["namespace"], "candidate_spans") for role in payload["roles"]]
            return {"type": "AnnotatedEvent", **context, "native_event_id": payload["native_event_id"],
                    "roles": actors}
        return {"type": "EventArgument", **context, "target_event": payload["event"],
                "binding": _interpret_role(payload, context["namespace"], "candidate_spans")}
    if kind == "DISCOURSE_EDU":
        return {"type": "DiscourseSegment", "namespace": "GCDT/RS3",
                "document": payload["native_document_id"], "edu": payload["native_edu_id"],
                "text_evidence": payload["text_sha256"],
                "link_on_carrier": {"label": payload["attachment_label"], "carrier": payload["parent_node_id"]}}
    if kind == "DISCOURSE_RELATION":
        common = {"type": "RhetoricalRelation", "namespace": "GCDT/RS3",
                  "document": payload["native_document_id"], "native_label": payload["native_label"],
                  "encoding": payload["encoding_direction"], "carrier": payload["native_parent_node_id"],
                  "relation_kind": payload["relation_kind"]}
        if common["encoding"] == "members-to-group":
            members = payload["participant_edu_lists"]
            if len(members) < 2 or any(not branch for branch in members):
                raise ValueError("Incomplete multinuclear participant spans")
            return {**common, "members": [{"node": node, "edu_scope": group} for node, group in
                                          zip(payload["native_child_node_ids"], members, strict=True)]}
        if common["encoding"] == "dependent-to-parent":
            child = payload["child_edu_ids"]
            scope = payload["parent_scope_other_edu_ids"]
            if not child or not scope or set(child) & set(scope):
                raise ValueError("Ambiguous or overlapping RS3 carrier scope")
            return {**common, "dependent": {"node": payload["native_child_node_id"], "edu_scope": child},
                    "carrier_other_scope": scope}
        raise ValueError("Unknown discourse edge encoding")
    if kind in {"DIALOGUE_ACT", "DIALOGUE_STATE_UPDATE"}:
        if payload["speaker_role"] not in {"usr", "sys"} or payload["slot"] in NEVER_DIALOGUE_SLOTS:
            raise ValueError("Invalid dialogue scope or unsafe slot")
        scope = {"namespace": "CrossWOZ", "speaker_role": payload["speaker_role"],
                 "dialogue_id": payload["native_dialogue_id"], "turn": payload["native_turn_index"],
                 "domain": payload["domain"], "slot": payload["slot"],
                 "text_evidence": payload["utterance_sha256"]}
        if kind == "DIALOGUE_ACT":
            action = payload["act"]
            if action not in {"General", "Inform", "NoOffer", "Recommend", "Request", "Select"}:
                raise ValueError("Unknown CrossWOZ dialogue act")
            if "value" in payload:
                value = {"status": "BOUND", "value": payload["value"]}
            elif payload.get("has_unspecified_native_value"):
                value = {"status": "UNSPECIFIED"}
            else:
                value = {"status": "UNBOUND"}
            return {"type": "DialogueAct", **scope, "native_act": action, "value_binding": value}
        before, after = payload.get("before_value"), payload.get("after_value")
        if payload["speaker_role"] == "usr":
            return {"type": "GoalItemTransition", **scope, "goal_item": payload["native_goal_item"],
                    "before": {"filled": payload["before_filled"], "value": before},
                    "after": {"filled": payload["after_filled"], "value": after}}
        if before == after:
            raise ValueError("Unchanged native system state")
        after_status = payload["after_status"]
        operation = {"EMPTY": "clear", "BOUND": "set", "UNRESOLVED": "defer"}[after_status]
        return {"type": "SystemQueryConstraintTransition", **scope, "operation": operation,
                "before": {"value": before, "status": payload["before_status"]},
                "after": {"value": after, "status": after_status}}
    raise ValueError(f"Unsupported native semantic annotation kind {kind}")


def _sample_native(project_root, per_stratum, eligible):
    """Reproducible full-stream reservoir, deduplicated before sampling."""
    random = Random(20261202)
    seen = set()
    samples = defaultdict(list)
    population = Counter()
    for converter in (assrl, docfee, gcdt, crosswoz):
        for row in converter(project_root):
            if eligible is not None and not eligible(row):
                continue
            identity = row["semantic_key"]
            if identity in seen:
                continue
            seen.add(identity)
            slot = (row["source"], row["split"], row["kind"])
            population[slot] += 1
            bucket = samples[slot]
            if len(bucket) < per_stratum:
                bucket.append(row)
            else:
                index = random.randrange(population[slot])
                if index < per_stratum:
                    bucket[index] = row
    return population, samples


def _required(condition):
    if not condition:
        raise ValueError("Sampled annotation disagrees with source evidence")


def _audit_assrl(row, upstream):
    payload = row["payload"]
    sentence = upstream["sentence"]
    _required(_hash(sentence) == payload["text_sha256"])

    def native(frame):
        return (frame["pred"], tuple(frame["position"]),
                [(role["role"], role["value"], tuple(role["position"])) for role in frame["arguments"]])

    def restored(frame):
        span = frame["predicate_span"]
        bindings = [(role["native_role"], role["value"],
                     (role["span"]["start"] + 1, role["span"]["end"])) for role in frame["roles"]]
        return frame["predicate"], (span["start"] + 1, span["end"]), bindings

    truth = [native(frame) for frame in upstream["srl"]]
    if row["kind"] == "PREDICATE_OCCURRENCE":
        _required(restored(payload) in truth)
    elif row["kind"] == "ARGUMENT_BINDING":
        head = (payload["predicate_span"]["start"] + 1, payload["predicate_span"]["end"])
        role = (payload["native_role"], payload["value"], (payload["span"]["start"] + 1, payload["span"]["end"]))
        _required(any(verb == payload["predicate"] and bounds == head and role in roles for verb, bounds, roles in truth))
    else:
        actual = [restored(frame) for frame in payload["predicates"]]
        _required(len(actual) > 1 and payload["source_text"] == sentence
                  and all(frame in truth for frame in actual) and all(frame in actual for frame in truth))


def _audit_docfee(row, upstream):
    payload = row["payload"]
    text = upstream["content"]
    _required(_hash(text) == payload["document_text_sha256"])
    possible = [e for e in upstream["events"] if e["event_type"] == payload["event_type"]]
    roles = payload["roles"] if row["kind"] == "EVENT_INSTANCE" else [payload]
    typed_roles = {r["native_role"]: r["value"] for r in roles}
    if row["kind"] == "EVENT_INSTANCE":
        _required(any(e.get("event_id") == payload["native_event_id"] and
                      {k: v for k, v in e.items() if k not in {"event_id", "event_type"} and v.strip()} == typed_roles
                      for e in possible))
    else:
        _required(any(any(event.get(k) == v for k, v in typed_roles.items()) for event in possible))
    for role in roles:
        value = role["value"]
        actual = [(r["start"], r["end"]) for r in role["candidate_spans"]]
        expected = [(i, i + len(value)) for i in range(len(text)) if text.startswith(value, i)]
        _required(actual == expected)


def _audit_gcdt(row, path):
    payload = row["payload"]
    native = {node.attrib["id"]: node for node in ElementTree.parse(path).findall("./body/*")}
    if row["kind"] == "DISCOURSE_EDU":
        edu = native[payload["native_edu_id"]]
        _required(edu.tag == "segment" and _hash("".join(edu.itertext())) == payload["text_sha256"]
                  and edu.get("parent") == payload["parent_node_id"] and edu.get("relname") == payload["attachment_label"])
        return

    def within(ancestor):
        if native[ancestor].tag == "segment":
            return {ancestor}
        result = set()
        for key, edu in native.items():
            if edu.tag != "segment":
                continue
            carrier = edu.get("parent")
            while carrier is not None:
                if carrier == ancestor:
                    result.add(key)
                    break
                # Satellite children of an EDU are attached next to its span.
                if native[carrier].tag == "segment":
                    break
                carrier = native[carrier].get("parent")
        return result

    parent, label = payload["native_parent_node_id"], payload["native_label"]
    if payload["encoding_direction"] == "members-to-group":
        children = payload["native_child_node_ids"]
        expected = {key for key, node in native.items() if node.get("parent") == parent and node.get("relname") == label}
        _required(set(children) == expected and len(expected) >= 2)
        for key, edus in zip(children, payload["participant_edu_lists"], strict=True):
            _required(set(edus) == within(key))
    else:
        child = payload["native_child_node_id"]
        dependent = within(child)
        _required(native[child].get("parent") == parent and native[child].get("relname") == label
                  and set(payload["child_edu_ids"]) == dependent
                  and set(payload["parent_scope_other_edu_ids"]) == within(parent) - dependent)


def _audit_crosswoz(row, dialogue):
    payload = row["payload"]
    turn_number = payload["native_turn_index"]
    turns = dialogue["messages"]
    turn = turns[turn_number]
    _required(_hash(turn["content"]) == payload["utterance_sha256"] and turn["role"] == payload["speaker_role"])
    domain, field = payload["domain"], payload["slot"]
    if row["kind"] == "DIALOGUE_ACT":
        matches = [value for verb, area, slot, value in turn["dialog_act"]
                   if (verb, area, slot) == (payload["act"], domain, field)]
        _required(bool(matches) and ("value" not in payload or payload["value"] in matches))
    elif turn["role"] == "sys":
        before = turn["sys_state_init"].get(domain, {}).get(field)
        after = turn["sys_state"].get(domain, {}).get(field)
        _required(before != after and (payload["before_value"] is None or payload["before_value"] == before)
                  and (payload["after_value"] is None or payload["after_value"] == after)
                  and (payload["after_status"] != "EMPTY" or after == ""))
    else:
        reference = (payload["native_goal_item"], domain, field)
        previous = next((other for other in reversed(turns[:turn_number]) if other["role"] == "usr"), {})
        before, before_filled = next(((archived, filled) for i, area, slot, archived, filled in previous.get("user_state", ())
                                      if (i, area, slot) == reference), (None, False))
        after, after_filled = next((current, filled) for i, area, slot, current, filled in turn["user_state"]
                                   if (i, area, slot) == reference)
        _required((before_filled, after_filled) == (payload["before_filled"], payload["after_filled"])
                  and (payload.get("before_value") is None or payload["before_value"] == before)
                  and (payload.get("after_value") is None or payload["after_value"] == after))


def audit_native_annotations(project_root, per_stratum=120, *, eligible=None, minimum=2500):
    """Check stratified records against a separate raw lookup and return aggregates only."""
    if min(per_stratum, minimum) <= 0:
        raise ValueError("Annotation audit needs a nonzero sample target")
    population, samples = _sample_native(project_root, per_stratum, eligible)
    by_source_file = defaultdict(list)
    slices = []
    for (name, split, kind), records in sorted(samples.items()):
        slices.append({"source": name, "split": split, "kind": kind,
                       "audited": len(records), "eligible_population": population[(name, split, kind)]})
        for row in records:
            by_source_file[name, row["file_sha"]].append(row)
    checked = 0
    for (name, checksum), candidates in by_source_file.items():
        source = PinnedSource(project_root, name)
        actual_file, _ = source.verify(next(key for key, entry in source.files.items() if entry["sha256"] == checksum))
        groups = defaultdict(list)
        for row in candidates:
            groups[row["group"]].append(row)
            interpret_annotation(row["kind"], row["payload"])
        if name == "GCDT":
            for row in candidates:
                _audit_gcdt(row, actual_file)
                checked += 1
        elif name == "CROSSWOZ":
            with ZipFile(actual_file) as archive, archive.open(actual_file.stem) as handle:
                raw_dialogues = json.load(handle)
            for row in candidates:
                _audit_crosswoz(row, raw_dialogues[row["payload"]["native_dialogue_id"]])
                checked += 1
        else:
            split = candidates[0]["split"]
            for ordinal, item in _source_rows(actual_file):
                if name == "AS-SRL":
                    fingerprint = _hash(item["sentence"])
                    identity = str(item["id"]).strip() or ordinal
                else:
                    fingerprint = _hash(item["content"])
                    identity = item.get("doc_id") or f"line-{ordinal}"
                for row in groups.get(f"{split}:{identity}:{fingerprint}", ()):
                    (_audit_assrl if name == "AS-SRL" else _audit_docfee)(row, item)
                    checked += 1
    expected = sum(len(rows) for rows in samples.values())
    _required(checked == expected and checked >= minimum)
    return {"verified": checked, "sample_per_stratum": per_stratum, "strata": slices,
            "method": "deduplicated deterministic reservoir by source, split, and kind; independent raw semantic checks",
            "typed_ir_interpretations_verified": checked, "issues": 0,
            "sample_scope": "predicate-filtered source records" if eligible else "all eligible native-source records"}


def _hkcancor_utterances(archive, member):
    """Read utterance boundaries and native POS rows, excluding header and translation."""
    tokens = None
    ordinal = 0
    in_tag_block = False
    malformed = False
    for raw in archive.read(member).decode("utf-8-sig").splitlines():
        line = raw.strip()
        if line == "<sent>":
            if tokens is not None:
                raise ValueError("Nested Cantonese source utterance")
            tokens = []
            malformed = False
        elif line == "<sent_tag>":
            if tokens is None or in_tag_block:
                raise ValueError("Unexpected Cantonese tagged-block open")
            in_tag_block = True
        elif line == "</sent_tag>":
            if not in_tag_block:
                raise ValueError("Unexpected Cantonese tagged-block close")
            in_tag_block = False
        elif line == "</sent>":
            if tokens is None or in_tag_block:
                raise ValueError("Unexpected Cantonese source utterance close")
            ordinal += 1
            if not malformed and tokens:
                yield ordinal, tokens
            tokens = None
        elif in_tag_block and line:
            native = line.split("/")
            if len(native) == 4 and native[-1] == "":
                tokens.append(tuple(native[:3]))
            else:
                malformed = True
    if tokens is not None:
        raise ValueError("Open Cantonese source utterance at end of primary member")


def hkcancor(project_root, partition="train"):
    """Project ordered final-particle and boundary evidence from Cantonese conversation.

    Files have no upstream train/test division. The project separates audit
    holdout by whole transcript before looking at utterance content.
    """
    if partition not in {"train", "holdout"}:
        raise ValueError("Unknown HKCanCor project partition")
    source = PinnedSource(project_root, "HKCANCOR")
    path, digest = source.file("hkcancor-utf8.zip")
    with ZipFile(path) as archive:
        members = sorted(name for name in archive.namelist() if name.startswith("utf8/") and not name.endswith("/"))
        if len(members) != 58:
            raise ValueError("HKCanCor audited release member count differs")
        for member in members:
            group_partition = "holdout" if int(_hash(member)[:8], 16) % 5 == 0 else "train"
            if partition != group_partition:
                continue
            for ordinal, tokens in _hkcancor_utterances(archive, member):
                if any(tag.lower() in {"nr", "xnr"} for _, tag, _ in tokens):
                    continue
                terminal, terminal_tag, _ = tokens[-1]
                if terminal_tag != "w" or terminal not in {"。", "？", "?", "！", "!"}:
                    continue
                first_marker = len(tokens) - 1
                for _, tag, _ in reversed(tokens[:-1]):
                    if tag != "y":
                        break
                    first_marker -= 1
                if not 0 < first_marker < len(tokens) - 1:
                    continue
                transcript = "".join(word for word, _, _ in tokens)
                if CONTACT.search(transcript):
                    continue
                marker_tokens = tokens[first_marker:-1]
                if any(not re.fullmatch(r"(?:[a-z]+[1-6]\s*)+", romanization) for _, _, romanization in marker_tokens):
                    continue
                # Keep the surrounding source by hash. The knowledge row does
                # not carry other dialogue text, speaker names or metadata.
                cursor = sum(len(word) for word, _, _ in tokens[:first_marker])
                first_offset = cursor
                markers = []
                for word, tag, romanization in marker_tokens:
                    next_offset = cursor + len(word)
                    markers.append({"surface": word, "native_pos": tag, "jyutping": romanization,
                                    "span": {"start": cursor, "end": next_offset}})
                    cursor = next_offset
                key = f"{member}#{ordinal}:{_hash(transcript)}:utterance-final"
                result = source.row(
                    "SENTENCE_SEMANTIC_VIEW", key, digest=digest, split=None, group=member,
                    query=markers[-1]["surface"],
                    signature=[_hash(_semantic_text(transcript)), markers, terminal],
                    span={"start": first_offset, "end": cursor, "basis": "concatenated-native-token-codepoints"},
                    payload={"view": "native-utterance-final-particle-evidence",
                             "source_member": member, "native_utterance_ordinal": ordinal,
                             "project_partition": partition, "text_sha256": _hash(transcript),
                             "markers": markers, "terminal_punctuation": terminal,
                             "scope": {"start": 0, "end": first_offset},
                             "scope_status": "utterance-prefix-evidence"},
                )
                result["language"] = "yue-Hant-HK"
                yield result
