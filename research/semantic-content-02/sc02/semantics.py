"""Typed semantics over active SC02 source assertions. Codex, 2026-12-02."""
def directed(record, source_node, target_node, namespace):
    data = record["semantic_payload"]
    if data.get("namespace") != namespace or data.get("direction") != "from_to":
        return {"status": "UNKNOWN", "reason": "relation_scope_mismatch"}
    a, b = data.get("from_id"), data.get("to_id")
    if (a, b) != (source_node, target_node):
        return {"status": "QUARANTINED" if (a, b) == (target_node, source_node) else "UNKNOWN",
                "reason": "direction_not_attested"}
    return {"status": "MATCH", "relation": data["relation"], "from_id": a, "to_id": b,
            "namespace": namespace, "evidence_ids": record["evidence_ids"]}


def context_sense(records, form, text):
    matches, observed, rejected = [], [], 0
    for record in records:
        data = record["semantic_payload"]
        if data.get("form") != form or data.get("context") != text:
            continue
        spans = data["target_spans"]
        if not spans or any(text[a:b] != form for a, b in spans):
            continue
        observed.append(record["record_id"])
        for candidate in data["candidate_definitions"]:
            if candidate["licensed_match"]:
                matches.append({"definition": candidate["definition"], "spans": spans,
                                "evidence_ids": record["evidence_ids"]})
            else:
                rejected += 1
    return {"status": "RESOLVED" if len(matches) == 1 else "AMBIGUOUS" if matches else "UNKNOWN",
            "candidates": matches, "records": observed, "rejected_candidates": rejected,
            "scope": "MiCLS exact existing annotated text"}


def project(record):
    """Run the source contract associated with the activated semantic object."""
    data = record["semantic_payload"]
    kind = record["record_kind"]
    source = record["source_lineage"][0]["source_id"]
    if source == "RISAWOZ-NLU":
        from sources_extra_sentence import interpret_risawoz
        value = interpret_risawoz(data)
    elif data.get("view") == "crosswoz-utterance-intent-frame":
        from sources_crosswoz_sentence import interpret_crosswoz_sentence
        value = interpret_crosswoz_sentence(data)
    elif source in {"AS-SRL", "DOCFEE", "GCDT", "CROSSWOZ", "HKCANCOR"}:
        from sources_annotation import interpret_annotation
        value = interpret_annotation(kind, data)
    elif kind in {"GRAMMAR_APPLICATION", "GRAMMAR_ABSTRACTION", "SENTENCE_SEMANTIC_VIEW"}:
        from sources_grammar import interpret_ud_record
        value = interpret_ud_record(kind, data)
    elif kind in {"VALENCY_FRAME", "SELECTION_CONSTRAINT"}:
        value = {"kind": "ATTESTED_PREDICATE_CONTRACT", "features": data,
                 "authority": "positive_attestation"}
    elif all(key in data for key in ("from_id", "to_id", "namespace")):
        value = directed(record, data["from_id"], data["to_id"], data["namespace"])
    else:
        value = {"kind": kind, "semantic_value": data}
    return {"record_id": record["record_id"], "batch": record["batch_id"],
            "source": source, "evidence_ids": record["evidence_ids"], "projected": value}


def use_grammar(record, graph):
    if record["record_kind"] != "GRAMMAR_ABSTRACTION":
        return {"matched": False, "reason": "wrong_grammar_kind"}
    from sources_grammar import match_observed_construction
    decision = match_observed_construction(record["semantic_payload"], graph)
    return {**decision, "grammar_id": record["record_id"], "evidence_ids": record["evidence_ids"]}


def observed_slots(record, predicate, offered):
    if record["record_kind"] not in {"VALENCY_FRAME", "SELECTION_CONSTRAINT"}:
        return {"status": "UNKNOWN", "reason": "wrong_predicate_kind"}
    from sources_grammar import evaluate_kyoto_slots
    decision = evaluate_kyoto_slots(record["semantic_payload"], predicate, offered)
    return {**decision, "class_id": record["record_id"], "evidence_ids": record["evidence_ids"]}


def compare_offsets(candidate, original, spans):
    """Only accept typed positions that actually denote the candidate text."""
    matching = []
    for pair in spans:
        if len(pair) != 2:
            continue
        start, end = pair
        if type(start) is int and type(end) is int and 0 <= start < end <= len(original):
            if original[start:end] == candidate:
                matching.append([start, end])
    return {"status": "RESOLVED" if len(matching) == 1 else "AMBIGUOUS" if matching else "UNKNOWN",
            "matches": matching}


def same_scope(left, right):
    """Allow composition only inside a single release source and annotated scope."""
    a, b = left["source_lineage"][0], right["source_lineage"][0]
    anchors = ("source_id", "source_version", "source_split", "document_or_dialogue_id")
    if not a["document_or_dialogue_id"] or any(a[k] != b[k] for k in anchors):
        return {"status": "UNKNOWN", "reason": "no_shared_annotated_scope"}
    return {"status": "SHARED_SCOPE", "source": {key: a[key] for key in anchors},
            "observations": [left["record_id"], right["record_id"]],
            "evidence_ids": sorted(set(left["evidence_ids"]) | set(right["evidence_ids"]))}


def linked_evidence(parent, child):
    """Resolve an explicit native parent condition, without inferring from text overlap."""
    scope = same_scope(parent, child)
    if scope["status"] != "SHARED_SCOPE":
        return scope
    if parent["record_id"] not in child["dependencies"]:
        return {"status": "UNKNOWN", "reason": "parent_reference_not_attested"}
    return {**scope, "status": "COMPOSED", "parent": project(parent), "dependent": project(child)}
