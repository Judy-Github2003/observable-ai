"""Versioned research learning on the frozen EM01 release engine. Codex, 2026-12-01."""

from dataclasses import dataclass
import json
from pathlib import Path

from .contracts import (digest, encode, has_text, knowledge_dependencies, projected_key, require,
                        source_key, valid_hash, validate_binding, validate_item, validate_lessons)
from .native import load_native, text_hash


def clone(value):
    return json.loads(encode(value))


@dataclass(frozen=True)
class StudentRelease:
    identity: str
    native: object
    rows: dict
    observations: dict
    audit: dict
    versions: dict
    invocation_type: object

    @property
    def active(self):
        return self.native.active

    @property
    def inactive(self):
        return self.native.inactive

    def invoke(self, knowledge_id):
        ctx = self.invocation_type(self.native)
        return ctx.call(knowledge_id, "read"), ctx.trace


class StudentStore:
    def __init__(self, location, native_root):
        self.location = Path(location)
        self.objects = self.location / "releases"
        self.pointer = self.location / "CURRENT"
        self.lock = self.location / "publish.lock"
        self.journal = self.location / "journal.jsonl"
        self.memory, self.native_store, native = load_native(native_root)
        directory = Path(__file__).parent
        # Bind persisted releases to both native and bridge semantics, independent of path or CRLF.
        self.runtime = {"native_commit": native["commit"], "native": native["files"],
                        "bridge": {name: text_hash(directory / name)
                                   for name in ("native.py", "contracts.py", "query.py", "state.py")}}
        asset = self.memory.Asset

        class KnowledgeAsset(asset):
            @classmethod
            def fingerprint(cls):
                return digest({"record": cls.RECORD, "version": cls.VERSION, "type": cls.KIND})

            @classmethod
            def read(cls, ctx):
                return json.loads(cls.RECORD)

        self.asset_type = KnowledgeAsset

    def current(self):
        return self.pointer.read_text(encoding="utf-8").strip() if self.pointer.is_file() else None

    def _compile(self, payload):
        require(payload["runtime"] == self.runtime, "student_runtime_pin_drift")
        rows, versions, requirements = payload["items"], payload["versions"], payload["requirements"]
        require(set(rows) == set(versions) == set(requirements), "installed_versions_mismatch")
        catalogue = {}
        for identity, row in rows.items():
            pins = requirements[identity]
            require(sorted(pins) == knowledge_dependencies(row), "dependency_pin_mismatch")
            dependencies = tuple(self.memory.Requirement(dep, expected)
                                 for dep, expected in sorted(pins.items()))
            version = versions[identity]
            attributes = dict(ID=identity, VERSION=version, KIND=row["kind"],
                              SOURCES=tuple(row["evidence_ids"]), REQUIRES=dependencies, RECORD=encode(row))
            contract = type("Learned_" + digest(identity)[:20], (self.asset_type,), attributes)
            catalogue[(identity, version)] = contract
        native = self.memory.Release.compile(self.memory.Manifest.of(versions.items()), catalogue, self.runtime)
        identity = digest({"payload": payload, "native_release": native.identity})
        return StudentRelease(identity, native, rows, payload["observations"], payload["audit"], versions,
                              self.memory.Invocation)

    def _snapshot_path(self, identity):
        require(valid_hash(identity), "invalid_student_release_reference")
        return self.objects / (identity + ".json")

    def _read_snapshot(self, identity):
        body = json.loads(self._snapshot_path(identity).read_bytes())
        result = self._compile(body["payload"])
        require(result.identity == identity and body["native_release"] == result.native.identity,
                "student_release_fingerprint_mismatch")
        return result, body["payload"]

    def load(self, identity=None):
        return self._read_snapshot(identity or self.current())[0]

    def _record_event(self, event):
        # Separate operations from snapshot identity so a restoration replays the exact earlier release.
        with self.journal.open("a", encoding="utf-8", newline="\n") as output:
            output.write(encode(event) + "\n")

    def _publish(self, payload, *, prior, operation, metadata=None):
        result = self._compile(payload)
        self.objects.mkdir(parents=True, exist_ok=True)
        with self.native_store.local_lock(self.lock):
            require(self.current() == prior, "concurrent_student_release_update")
            event = {"operation": operation, "before": prior, "after": result.identity,
                     "active_count": len(result.active), "inactive_count": len(result.inactive),
                     "native_release": result.native.identity, "details": metadata or {}}
            self._record_event({"stage": "START", **event})
            destination = self._snapshot_path(result.identity)
            if destination.is_file():
                self._read_snapshot(result.identity)
            else:
                self.native_store.atomic_text(destination, encode({
                    "payload": payload, "native_release": result.native.identity}))
            self.native_store.atomic_text(self.pointer, result.identity)
            self._record_event({"stage": "COMMITTED", **event})
        return result

    def teach(self, items, lessons):
        """Offer external observations to the native release admission boundary."""
        prior = self.current()
        require(prior is None, "initial_teaching_requires_fresh_store")
        items = clone(list(items))
        lessons = clone(lessons)
        ids = [item.get("knowledge_id") for item in items if isinstance(item, dict)]
        require(all(has_text(identity) for identity in ids) and len(set(ids)) == len(items),
                "invalid_or_duplicate_knowledge_id")
        validate_lessons(lessons, set(ids))
        valid = {}
        observations = {}
        disposition = {}
        original_ids = {}
        for item in items:
            identity = item["knowledge_id"]
            try:
                validate_item(item)
                owner = projected_key(item)
                require(owner not in original_ids, "duplicate_source_native_projection")
                original_ids[owner] = identity
            except (KeyError, TypeError, ValueError) as err:
                disposition[identity] = {"status": "REJECTED", "transitions": ["CANDIDATE", "REJECTED"],
                                         "reason": str(err)}
                continue
            valid[identity] = item

        accepted = {}
        for identity, item in valid.items():
            try:
                if item["status"] in {"UNKNOWN", "AMBIGUOUS"}:
                    observations[identity] = item
                    disposition[identity] = {"status": item["status"],
                                             "transitions": ["CANDIDATE", item["status"]],
                                             "reason": item.get("reason") or "unresolved_source_evidence"}
                    continue
                require(item["status"] == "CANDIDATE", "teacher_may_only_offer_candidate_or_observation")
                validate_binding(item, valid)
                if (item["kind"] == "CROSSWALK_CANDIDATE"
                        and item["attributes"].get("match_method") != "EXACT_UNIQUE_ILI"):
                    observations[identity] = {**item, "status": "UNKNOWN"}
                    disposition[identity] = {"status": "UNKNOWN", "transitions": ["CANDIDATE", "UNKNOWN"],
                                             "reason": "candidate_mapping_has_no_exact_ili_evidence"}
                    continue
                accepted[identity] = {**item, "status": "ACCEPTED"}
                disposition[identity] = {"status": "ACCEPTED",
                                         "transitions": ["CANDIDATE", "VALIDATED", "ACCEPTED"],
                                         "reason": "typed_source_and_evidence_contract"}
            except (KeyError, ValueError) as err:
                disposition[identity] = {"status": "REJECTED", "transitions": ["CANDIDATE", "REJECTED"],
                                         "reason": str(err)}

        audit = {"kind": "RESEARCH_ELU_ACTIVATION", "received": len(items), "dispositions": disposition,
                 "lessons": [{"identity": lesson["research_elu_id"], "version": lesson["version"],
                              "offer_count": len(lesson["knowledge_item_ids"]), "content_sha256": digest(lesson),
                              "declared_checks": len(lesson["checks"]),
                              "mastery": "EXTERNAL_EVALUATION_REQUIRED"}
                             for lesson in lessons],
                 "unused_source_item_count": 0}
        payload = {"items": accepted, "versions": {identity: 1 for identity in accepted},
                   "requirements": {identity: {dep: 1 for dep in knowledge_dependencies(item)}
                                    for identity, item in accepted.items()},
                   "observations": observations, "audit": audit, "runtime": self.runtime}
        # Candidate-level validation can succeed even if a dependency is not admitted.
        # The native closure is the final authority about activation.
        provisional = self._compile(payload)
        for identity, unresolved in provisional.inactive.items():
            disposition[identity] = {"status": "UNKNOWN",
                                     "transitions": ["CANDIDATE", "VALIDATED", "UNKNOWN"],
                                     "reason": "native_dependency_inactive", "dependencies": unresolved}
            payload["observations"][identity] = {**payload["items"].pop(identity), "status": "UNKNOWN"}
            payload["versions"].pop(identity)
            payload["requirements"].pop(identity)
        checked_release = self._compile(payload)
        for log, lesson in zip(audit["lessons"], lessons, strict=True):
            active = sorted(set(lesson["knowledge_item_ids"]) & checked_release.active.keys())
            if not active:
                log["admission_exercise"] = {"status": "NO_ACTIVE_ITEM"}
                continue
            sample = active[0]
            readback, trace = checked_release.invoke(sample)
            require(readback == payload["items"][sample], "lesson_native_readback_mismatch")
            log["admission_exercise"] = {"status": "NATIVE_READBACK_PASSED",
                                          "knowledge_id": sample, "steps": len(trace)}
        return self._publish(payload, prior=prior, operation="TEACH_AND_ACTIVATE",
                             metadata={"lessons": len(lessons), "offered_items": len(items)})

    def revoke_knowledge(self, identity):
        prior = self.current()
        previous, payload = self._read_snapshot(prior)
        require(identity in previous.active, "knowledge_not_active")
        revoked = payload["items"].pop(identity)
        payload["versions"].pop(identity)
        payload["requirements"].pop(identity)
        payload["audit"] = {"kind": "REVOKE", "parent": prior, "knowledge_id": identity,
                            "withdrawn_item_sha256": digest(revoked)}
        return self._publish(payload, prior=prior, operation="REVOKE", metadata={"knowledge_id": identity})

    def ablate_all(self):
        prior = self.current()
        previous, _ = self._read_snapshot(prior)
        empty = {"items": {}, "versions": {}, "requirements": {}, "observations": {},
                 "audit": {"kind": "ABLATE_ALL", "parent": prior, "withdrawn_active": len(previous.active)},
                 "runtime": self.runtime}
        return self._publish(empty, prior=prior, operation="ABLATE_ALL")

    def restore(self, release_id):
        prior = self.current()
        _, payload = self._read_snapshot(release_id)
        return self._publish(payload, prior=prior, operation="RESTORE")

    def correct(self, item):
        """Revalidate a proposed replacement under the existing source/native identity."""
        prior = self.current()
        active, payload = self._read_snapshot(prior)
        item = clone(item)
        validate_item(item)
        identity = item["knowledge_id"]
        require(identity in active.active and item["status"] == "CANDIDATE", "unrecognized_correction")
        previous = payload["items"][identity]
        require(item["content_origin"] in {"derived_from_external_source", "teacher_curated_from_external_source",
                                          "synthetic_original"}
                and source_key(item) == source_key(previous), "correction_must_preserve_source_native_id")
        require(item["source_identity"] == previous["source_identity"]
                and item["source_lineage"] == previous["source_lineage"]
                and set(item["evidence_ids"]) > set(previous["evidence_ids"]),
                "correction_needs_additional_evidence_on_same_source")
        require(knowledge_dependencies(item) == knowledge_dependencies(previous),
                "correction_may_not_replace_dependencies")
        require(item["kind"] != "CROSSWALK_CANDIDATE", "crosswalk_correction_requires_new_evidence_review")
        validate_binding(item, payload["items"])
        payload["items"][identity] = {**item, "status": "ACCEPTED"}
        payload["versions"][identity] += 1
        payload["audit"] = {"kind": "CORRECT", "parent": prior, "knowledge_id": identity,
                            "version": payload["versions"][identity],
                            "previous_item_sha256": digest(previous), "accepted_item_sha256": digest(item)}
        return self._publish(payload, prior=prior, operation="CORRECT", metadata={"knowledge_id": identity})
