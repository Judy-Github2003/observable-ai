"""Codex, 2026-12-02. Compile a source-attested marked disposal alternation."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256


SOURCE = "UD-CHINESE-GSD"
TRAIN_SHA256 = "e49c17c615b3492073825a5c2abcd68b5087d58686db0f314553ba103d3c65e9"
_WITNESS_PREFIX = f"OA:SCV2:EVIDENCE:{SOURCE}:{TRAIN_SHA256}:"
CONTRACT = "OA:SCVC02:CONSTRUCTION:UD:GSD-jiang-disposal"
_AFFECTED = frozenset({"theme", "patient", "asset", "object", "item"})
_ACTORS = frozenset({"agent", "actor", "authority", "experiencer", "buyer", "speaker", "owner"})


@dataclass(frozen=True, slots=True)
class DisposalLayout:
    marker: str
    evidence: tuple[str, ...]

    @property
    def identity(self):
        return CONTRACT

    def accepts(self, frame):
        # Neither an intransitive future construction nor a location-only
        # role can supply the affected role on this grammar path.
        return (len(frame.roles) >= 2 and frame.roles[0].name in _ACTORS
                and frame.roles[1].name in _AFFECTED)


def licensed_disposals(source_contracts, source_mode="proposal"):
    """Generate a new surface layout from the pinned train shape and teacher contract."""
    if source_mode != "proposal" or source_contracts is None:
        return ()
    proof = []
    for contract in source_contracts.contracts("construction", "disposal"):
        pattern = contract.get("pattern", {})
        if (contract.get("source") != SOURCE or pattern.get("namespace") != "UD/GSD"
            or pattern.get("cue") != "將" or pattern.get("native_features") != ["case"]
            or contract.get("observation_count", 0) < 10):
            continue
        proof.extend(item for item in contract.get("evidence", ()) if item.startswith(_WITNESS_PREFIX))
    if not proof:
        return ()
    evidence = (CONTRACT, *tuple(dict.fromkeys(proof))[:4])
    # The simplified alias is a reviewed orthographic variant, not a claim
    # that the pinned corpus separately attests both spellings.
    return tuple(DisposalLayout(marker, evidence) for marker in ("将", "將"))


def training_shapes(path):
    """Certify the patient/dependency shape from pinned source train, without publishing text."""
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != TRAIN_SHA256:
        raise ValueError("UD train source differs from the frozen input")
    docs = raw.decode("utf-8").split("\n\n")
    patient_pos = Counter()
    future, shape_docs, boundary_cases = 0, 0, 0
    for doc in docs:
        rows = {cells[0]: cells for row in doc.splitlines() if row and not row.startswith("#")
                for cells in [row.split("\t")] if cells[0].isdigit()}
        supported = False
        for token in rows.values():
            if token[1] not in {"将", "將"}:
                continue
            head = rows.get(token[6])
            if not head:
                continue
            if token[7] == "advmod" and head[3] == "VERB":
                future += 1
            governor = rows.get(head[6])
            if token[7] != "case":
                continue
            if head[7] == "obl:patient" and governor and governor[3] == "VERB":
                patient_pos[head[3]] += 1
                supported = True
            else:
                boundary_cases += 1
        shape_docs += supported
    return {"contract": CONTRACT, "source": SOURCE, "source_split": "train", "sha256": digest,
            "sentences": sum(bool(doc.strip()) for doc in docs), "patient_shape_documents": shape_docs,
            "patient_shape_tokens_by_UPOS": dict(patient_pos), "patient_shape_tokens": sum(patient_pos.values()),
            "future_adverb_to_verb_tokens": future, "case_without_patient_governor_shape": boundary_cases,
            "interpretation": "typed teacher alternation; native dependency labels alone do not entail role meaning",
            "teacher_scope": "overt marked theme/patient, explicit qualified transitive frame; both glyph variants"}
