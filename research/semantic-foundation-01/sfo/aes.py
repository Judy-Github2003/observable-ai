"""Codex, 2026-12-01: preserve source scope and auditable evidence decisions."""

from copy import deepcopy
from hashlib import sha256
import json
import re


KINDS = frozenset({
    "SOURCE_ANNOTATION", "SOURCE_GUIDELINE", "PUBLISHED_CLAIM",
    "INDEPENDENT_ADJUDICATION", "INDEPENDENT_TOOL_OUTPUT", "MULTI_SOURCE_SUPPORT",
    "MODEL_PROPOSAL", "TEACHER_CURATED", "SYNTHETIC", "DETERMINISTIC_DERIVATION",
    "STUDENT_EXECUTION", "FORMAL_VALIDATION",
})
INITIAL_STATUS = {
    "SOURCE_ANNOTATION": "SOURCE_GOLD",
    "SOURCE_GUIDELINE": "HYPOTHESIS",
    "PUBLISHED_CLAIM": "HYPOTHESIS",
    "INDEPENDENT_ADJUDICATION": "HYPOTHESIS",
    "INDEPENDENT_TOOL_OUTPUT": "HYPOTHESIS",
    "MULTI_SOURCE_SUPPORT": "HYPOTHESIS",
    "MODEL_PROPOSAL": "MODEL_PROPOSED",
    "TEACHER_CURATED": "TEACHER_CURATED",
    "SYNTHETIC": "SYNTHETIC",
    "DETERMINISTIC_DERIVATION": "HYPOTHESIS",
    "STUDENT_EXECUTION": "HYPOTHESIS",
    "FORMAL_VALIDATION": "HYPOTHESIS",
}
REVIEW_STATUSES = frozenset({
    "TEACHER_CURATED", "INDEPENDENTLY_VERIFIED", "MULTI_SOURCE_SUPPORTED", "CONTESTED",
    "REJECTED", "UNKNOWN", "REVOKED",
})
CORROBORATION_KINDS = frozenset({
    "SOURCE_ANNOTATION", "SOURCE_GUIDELINE", "PUBLISHED_CLAIM", "INDEPENDENT_ADJUDICATION",
})
TERMINAL = frozenset({"REJECTED", "REVOKED"})
QUALITY_DIMENSIONS = frozenset({
    "provenance", "authority", "guideline_clarity", "annotator_independence", "agreement",
    "adjudication", "coverage", "reproducibility", "source_independence",
    "representativeness", "version_stability", "license_certainty",
})
RIGHTS_FIELDS = frozenset({
    "code_license", "raw_data_license", "annotation_license", "model_license",
    "access_agreement", "redistribution_raw", "redistribution_derived",
})
HASH = re.compile(r"[a-f0-9]{64}\Z")
VERSION = "oa-aes/1.0.0"


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return sha256(canonical_bytes(value)).hexdigest()


def file_digest(path):
    with open(path, "rb") as handle:
        return sha256_file(handle)


def sha256_file(handle):
    value = sha256()
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        value.update(block)
    return value.hexdigest()


class EvidenceLedger:
    """Versioned registry and hash-linked evidence events. Authority pins are caller policy."""

    def __init__(self, sources, authorities, *, source_groups=None):
        self._sources = {}
        self._authorities = deepcopy(authorities)
        self._source_groups = deepcopy(source_groups or {})
        self._records, self._statuses, self._events = {}, {}, []
        for source in sources:
            key = source["source_id"], source["version"]
            if key in self._sources or not all(key):
                raise ValueError("invalid or duplicate source version")
            quality = source["quality_profile"]
            if not QUALITY_DIMENSIONS <= quality.keys() or any(
                not isinstance(value, str) or not value for value in quality.values()
            ) or {"score", "trust_score", "authority_score"}.intersection(quality):
                raise ValueError("a complete descriptive quality vector is required")
            if not RIGHTS_FIELDS <= source["rights"].keys():
                raise ValueError("source rights must cover code, data, annotations and models")
            files = source.get("files", [])
            if any(not HASH.fullmatch(item["sha256"]) for item in files):
                raise ValueError("source file checksum is not a SHA-256")
            if len({item["path"] for item in files}) != len(files):
                raise ValueError("duplicate source file path")
            self._sources[key] = deepcopy(source)

    def _principal(self, actor):
        if actor not in self._authorities:
            raise ValueError("unregistered actor")
        return self._authorities[actor]

    def _references(self, record):
        refs = record["source_refs"]
        if not refs and record["evidence_kind"] in CORROBORATION_KINDS:
            raise ValueError("corroboration requires versioned source references")
        for ref in refs:
            key = ref["source_id"], ref["version"]
            source = self._sources.get(key)
            if source is None or not ref["record_id"]:
                raise ValueError("source reference lacks a registered version or native ID")
            hashes = {item["sha256"] for item in source.get("files", [])}
            checksum = ref.get("file_sha256")
            if (checksum is None and hashes) or (checksum is not None and checksum not in hashes):
                raise ValueError("source checksum does not resolve to the pinned release")
        return refs

    def _validate_record(self, record, actor):
        required = {"evidence_id", "evidence_kind", "status", "claim_id", "source_refs",
                    "independence", "scope", "created_by", "created_at"}
        if not required <= record.keys() or not all(
            record[key] for key in ("evidence_id", "claim_id", "created_at")
        ) or actor != record["created_by"]:
            raise ValueError("invalid record identity or authorship")
        kind = record["evidence_kind"]
        principal = self._principal(actor)
        if kind not in KINDS or record["status"] != INITIAL_STATUS[kind]:
            raise ValueError("invalid initial status for evidence kind")
        if kind not in principal["record_kinds"]:
            raise ValueError("actor cannot create evidence of this kind")
        refs = self._references(record)
        scope = record["scope"]
        if not scope.get("language_profile") or not scope.get("domain"):
            raise ValueError("scope must identify language and domain")
        if not {"reviewer_type", "correlation_risks"} <= record["independence"].keys():
            raise ValueError("independence disclosure required")
        if kind == "INDEPENDENT_ADJUDICATION" and not principal.get("independent"):
            raise ValueError("only qualified independent reviewers may author adjudications")
        if kind == "SOURCE_ANNOTATION":
            if len(refs) != 1:
                raise ValueError("source gold has exactly one native authority")
            ref = refs[0]
            key = ref["source_id"], ref["version"]
            source = self._sources[key]
            if (list(key) not in principal.get("native_sources", [])
                or source["source_type"] not in {"TREEBANK", "CORPUS", "LEXICON"}
                or source["retrieval_status"] not in {"OPEN", "LOCAL_EXISTING", "OFFICIAL_ACCESS"}
                or not ref.get("file_sha256")
                or scope.get("annotation_scheme") != source.get("annotation_scheme")
                or scope["language_profile"] not in source["language_profiles"]):
                raise ValueError("source gold requires a pinned native source, scheme and importer")

    def _append(self, operation, evidence_id, previous, status, actor, reason, timestamp,
                code_version, evidence_ids, affected_items, **payload):
        if not all((reason, timestamp, code_version, affected_items)):
            raise ValueError("audit event is missing its reason, date, version or affected items")
        refs = list(self._records.get(evidence_id, payload.get("record", {})).get("source_refs", []))
        for support_id in evidence_ids:
            if support_id == evidence_id or support_id not in self._records:
                raise ValueError("support must identify a different, registered evidence record")
            refs.extend(self._records[support_id]["source_refs"])
        if "replacement_id" in payload:
            refs.extend(self._records[payload["replacement_id"]]["source_refs"])
        source_versions = sorted({(r["source_id"], r["version"]) for r in refs})
        event = {
            "sequence": len(self._events) + 1,
            "previous_event_sha256": self._events[-1]["event_sha256"] if self._events else None,
            "operation": operation, "evidence_id": evidence_id, "previous_status": previous,
            "new_status": status, "actor": actor, "reason": reason, "timestamp": timestamp,
            "code_version": code_version, "evidence_ids": list(evidence_ids),
            "source_versions": [{"source_id": s, "version": v} for s, v in source_versions],
            "affected_items": list(affected_items), **payload,
        }
        event["event_sha256"] = digest(event)
        self._events.append(deepcopy(event))
        self._statuses[evidence_id] = status
        return deepcopy(event)

    def register(self, record, *, actor, reason, affected_items, code_version=VERSION):
        self._validate_record(record, actor)
        evidence_id = record["evidence_id"]
        if evidence_id in self._records:
            raise ValueError("duplicate evidence identity")
        event = self._append("REGISTER", evidence_id, None, record["status"], actor, reason,
                             record["created_at"], code_version, (), affected_items, record=record)
        self._records[evidence_id] = deepcopy(record)
        return event

    def _independent_support(self, evidence_id, evidence_ids, reviewer):
        record = self._records[evidence_id]
        origin = self._principal(record["created_by"])
        if reviewer["group"] == origin["group"]:
            raise ValueError("author and reviewer have a shared independence group")
        groups, source_groups = set(), set()
        for support_id in set(evidence_ids):
            support = self._records.get(support_id)
            if (not support or support["claim_id"] != record["claim_id"]
                or support["evidence_kind"] not in CORROBORATION_KINDS
                or self._statuses[support_id] in TERMINAL | {"CONTESTED", "UNKNOWN"}
                or support["scope"] != record["scope"]
                or support["independence"]["correlation_risks"]):
                raise ValueError("support fails scope, claim, independence or status checks")
            principal = self._principal(support["created_by"])
            if principal["group"] == origin["group"] or not principal.get("independent"):
                raise ValueError("correlated support is ineligible")
            groups.add(principal["group"])
            source_groups.update(
                self._source_groups.get(ref["source_id"], ref["source_id"])
                for ref in support["source_refs"]
            )
        return groups, source_groups

    def review(self, evidence_id, new_status, *, actor, reason, timestamp, affected_items,
               evidence_ids=(), code_version=VERSION):
        record = self._records[evidence_id]
        reviewer = self._principal(actor)
        previous = self._statuses[evidence_id]
        if (not reviewer.get("may_review") or new_status not in REVIEW_STATUSES
            or previous in TERMINAL or previous == new_status):
            raise ValueError("invalid review transition")
        # Preserve the source publisher's record and status. A correction is a separate claim.
        if record["evidence_kind"] == "SOURCE_ANNOTATION":
            raise ValueError("upstream annotations are immutable")
        if new_status in {"INDEPENDENTLY_VERIFIED", "MULTI_SOURCE_SUPPORTED"}:
            if not reviewer.get("independent"):
                raise ValueError("verification requires a qualified independent reviewer")
            minimum = 1 if new_status == "INDEPENDENTLY_VERIFIED" else 2
            groups, source_groups = self._independent_support(evidence_id, evidence_ids, reviewer)
            if min(len(groups), len(source_groups)) < minimum:
                raise ValueError("insufficient independent support")
        return self._append("REVIEW", evidence_id, previous, new_status, actor, reason,
                            timestamp, code_version, evidence_ids, affected_items)

    def correct(self, evidence_id, replacement_id, *, actor, reason, timestamp, affected_items,
                code_version=VERSION):
        original, replacement = self._records[evidence_id], self._records[replacement_id]
        reviewer = self._principal(actor)
        if (not reviewer.get("may_review") or evidence_id == replacement_id
            or replacement["evidence_kind"] == "SOURCE_ANNOTATION"
            or self._statuses[replacement_id] in TERMINAL):
            raise ValueError("correction requires a live, separate project assertion")
        previous = self._statuses[evidence_id]
        status = previous if original["evidence_kind"] == "SOURCE_ANNOTATION" else "REVOKED"
        if previous in TERMINAL:
            raise ValueError("already retired")
        # A superseding assertion is separate from the source-native fact it revisits.
        return self._append("CORRECT", evidence_id, previous, status, actor, reason, timestamp,
                            code_version, (), affected_items, replacement_id=replacement_id)

    def revoke(self, evidence_id, **audit):
        return self.review(evidence_id, "REVOKED", **audit)

    def status(self, evidence_id):
        return self._statuses[evidence_id]

    def snapshot(self):
        """Include the trusted input policy so a frozen snapshot can be replayed offline."""
        policy = {"sources": list(self._sources.values()), "authorities": self._authorities,
                  "source_groups": self._source_groups}
        return deepcopy({
            "format": VERSION, "policy": policy, "policy_sha256": digest(policy),
            "head_sha256": self._events[-1]["event_sha256"] if self._events else None,
            "events": self._events, "records": list(self._records.values()),
            "effective_status": self._statuses,
        })

    @classmethod
    def replay(cls, snapshot, *, policy_sha256, head_sha256=None):
        policy = snapshot["policy"]
        if digest(policy) != policy_sha256 or snapshot["policy_sha256"] != policy_sha256:
            raise ValueError("trusted source and authority policy hash mismatch")
        if head_sha256 is not None and snapshot["head_sha256"] != head_sha256:
            raise ValueError("trusted evidence head hash mismatch")
        ledger = cls(policy["sources"], policy["authorities"], source_groups=policy["source_groups"])
        for event in snapshot["events"]:
            kwargs = {key: event[key] for key in ("actor", "reason", "affected_items", "code_version")}
            operation = event["operation"]
            if operation == "REGISTER":
                actual = ledger.register(event["record"], **kwargs)
            elif operation == "REVIEW":
                actual = ledger.review(event["evidence_id"], event["new_status"],
                                       timestamp=event["timestamp"],
                                       evidence_ids=event["evidence_ids"], **kwargs)
            elif operation == "CORRECT":
                actual = ledger.correct(event["evidence_id"], event["replacement_id"],
                                        timestamp=event["timestamp"], **kwargs)
            else:
                raise ValueError("unknown audit operation")
            if actual != event:
                raise ValueError("audit event hash or payload mismatch")
        if ledger.snapshot() != snapshot:
            raise ValueError("evidence snapshot projections do not match the audit log")
        return ledger
