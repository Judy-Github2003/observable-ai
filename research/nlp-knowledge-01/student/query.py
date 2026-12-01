"""Shared typed query evaluator for the four arms. Codex, 2026-12-01."""

from collections import defaultdict
from dataclasses import dataclass, field

from .contracts import has_text, text_list


@dataclass
class ReadContext:
    engine: object
    evidence: set = field(default_factory=set)
    trace: list = field(default_factory=list)

    def get(self, identity):
        result = self.engine.rows.get(identity)
        if result is not None:
            if self.engine.invoke is not None:
                result, steps = self.engine.invoke(identity)
                self.trace.extend(steps)
            self.evidence.update(result["evidence_ids"])
        return result

    def observe(self, observation):
        self.evidence.update(observation["evidence_ids"])


class QueryEngine:
    """D supplies frozen EM01 invocation. A/B/C supply their own fact views."""

    def __init__(self, items, invoke=None, observations=()):
        self.invoke = invoke
        self.rows = {}
        self.obs = defaultdict(list)
        self.senses = defaultdict(list)
        self.members = defaultdict(list)
        self.links = defaultdict(list)
        self.crosswalks = defaultdict(list)
        self.last_trace = []
        if isinstance(items, dict):
            items = items.values()
        unresolved = list(observations.values() if isinstance(observations, dict) else observations)
        for row in items:
            if row["status"] in {"REJECTED", "REVOKED"}:
                continue
            crosswalk = row["kind"] == "CROSSWALK_CANDIDATE"
            if row["status"] in {"UNKNOWN", "AMBIGUOUS"} or (crosswalk and
                    row.get("attributes", {}).get("match_method") != "EXACT_UNIQUE_ILI"):
                unresolved.append(row)
                continue
            identity = row["knowledge_id"]
            if identity in self.rows:
                raise ValueError(f"duplicate_query_view_identity: {identity}")
            self.rows[identity] = row
            self._index(row)
        for row in unresolved:
            if row["kind"] == "CROSSWALK_CANDIDATE" and len(row.get("target_ids", ())) == 2:
                self.obs[tuple(sorted(row["target_ids"]))].append(row)

    @classmethod
    def from_release(cls, release):
        return cls((release.rows[key] for key in release.active), release.invoke, release.observations)

    def _index(self, row):
        identity, kind = row["knowledge_id"], row["kind"]
        targets = row.get("target_ids", ())
        if kind == "SENSE":
            source = row["source_identity"]["source_id"]
            for form in set(row.get("surface_forms", ())):
                self.senses[(form, source)].append(identity)
            for target in targets:
                self.members[target].append(identity)
        elif kind == "RELATION" and len(targets) == 2:
            self.links[targets[0]].append(identity)
        elif kind == "CROSSWALK_CANDIDATE" and len(targets) == 2:
            self.crosswalks[tuple(sorted(targets))].append(identity)

    def answer(self, case):
        ctx = ReadContext(self)
        case_id = case.get("case_id") if isinstance(case, dict) else None
        try:
            query = case["query"]
            handler = self.HANDLERS.get(query["type"])
            if handler is None:
                status, result = "ERROR", None
            else:
                status, result = handler(self, ctx, query)
        except (AttributeError, KeyError, TypeError, ValueError):
            status, result = "ERROR", None
        self.last_trace = ctx.trace
        return {"case_id": case_id, "status": status, "result": result,
                "evidence_ids": sorted(ctx.evidence)}

    @staticmethod
    def _argument(query, key):
        value = query[key]
        if not has_text(value):
            raise ValueError(f"{key} requires a nonempty string")
        return value

    def _list_senses(self, ctx, query):
        form = self._argument(query, "surface_form")
        source = self._argument(query, "source_id")
        candidates = sorted(self.senses[(form, source)])
        if not candidates:
            return "UNKNOWN", None
        for candidate in candidates:
            ctx.get(candidate)
        # Arbitrary context strings do not establish a sense. Keep the complete set.
        status = "ACCEPTED" if len(candidates) == 1 else "AMBIGUOUS"
        return status, {"candidate_senses": candidates,
                        "selected_sense": candidates[0] if len(candidates) == 1 else None}

    def _synset_members(self, ctx, query):
        identity = self._argument(query, "synset_id")
        synset = ctx.get(identity)
        if not synset or synset["kind"] != "SYNSET":
            return "UNKNOWN", None
        if query.get("source_id") and query["source_id"] != synset["source_identity"]["source_id"]:
            return "UNKNOWN", None
        found = sorted(self.members[identity])
        if not found:
            return "UNKNOWN", None
        for member in found:
            ctx.get(member)
        return "ACCEPTED", found

    def _outgoing(self, ctx, source, label):
        for identity in sorted(self.links.get(source, ())):
            row = self.rows[identity]
            target = row["target_ids"][1]
            if row["native_relation"] == label and target in self.rows:
                observed = ctx.get(identity)
                ctx.get(target)
                yield identity, observed["target_ids"][1]

    def _relations(self, ctx, query):
        start = self._argument(query, "start_id")
        relation = self._argument(query, "relation")
        if ctx.get(start) is None:
            return "UNKNOWN", None
        found = [{"relation_id": identity, "target_id": target}
                 for identity, target in self._outgoing(ctx, start, relation)]
        return ("ACCEPTED", found) if found else ("UNKNOWN", None)

    def _relation_path(self, ctx, query):
        start, sequence = self._argument(query, "start_id"), query["relation_sequence"]
        if not (text_list(sequence) and 1 <= len(sequence) <= 32):
            raise ValueError("invalid_relation_sequence")
        if ctx.get(start) is None:
            return "UNKNOWN", None
        paths = {(start,)}
        for label in sequence:
            paths = {path + (target,) for path in sorted(paths)
                     for _, target in self._outgoing(ctx, path[-1], label)}
            if not paths:
                return "UNKNOWN", None
        return "ACCEPTED", [list(path) for path in sorted(paths)]

    def _tree_data(self, ctx, query):
        row = ctx.get(self._argument(query, "sense_id"))
        if not row or row["kind"] != "SENSE":
            return None
        return row.get("attributes", {}).get("sememe_tree")

    def _sememe_tree(self, ctx, query):
        tree = self._tree_data(ctx, query)
        return ("ACCEPTED", tree) if tree else ("UNKNOWN", None)

    def _sememe_path(self, ctx, query):
        tree, roles = self._tree_data(ctx, query), query["edge_roles"]
        if not (text_list(roles) and 1 <= len(roles) <= 32):
            raise ValueError("invalid_sememe_edge_roles")
        if not tree:
            return "UNKNOWN", None
        pending = [(root, (root["name"],)) for group in tree for root in group]
        for role in roles:
            pending = [(child, (*path, child["name"])) for node, path in pending
                       for child in node["children"] if child["role"] == role]
            if not pending:
                return "UNKNOWN", None
        return "ACCEPTED", [list(path) for path in sorted({path for _, path in pending})]

    def _walk(self, ctx, query):
        left = self._argument(query, "source_identity_a")
        right = self._argument(query, "source_identity_b")
        if left not in self.rows or right not in self.rows:
            return "UNKNOWN", None
        ctx.get(left)
        ctx.get(right)
        if left == right:
            return "ACCEPTED", {"mapping_id": left, "method": "SAME_SOURCE_ID"}
        pair = tuple(sorted((left, right)))
        mappings = sorted(self.crosswalks[pair])
        if len(mappings) == 1:
            mapping = ctx.get(mappings[0])
            return "ACCEPTED", {"mapping_id": mappings[0], "method": mapping["attributes"]["match_method"]}
        if len(mappings) > 1:
            for mapping in mappings:
                ctx.get(mapping)
            return "AMBIGUOUS", None
        candidates = [row for row in self.obs[pair]
                      if all(dep in self.rows for dep in row.get("dependencies", ())) or
                      not row.get("dependencies")]
        for row in candidates:
            ctx.observe(row)
        ambiguous = any(row["status"] == "AMBIGUOUS" for row in candidates)
        return ("AMBIGUOUS" if ambiguous else "UNKNOWN"), None

    def _identity_supported(self, ctx, query):
        status, _ = self._walk(ctx, query)
        return status, True if status == "ACCEPTED" else None

    HANDLERS = {
        "LIST_SENSES": _list_senses,
        "GET_SYNSET_MEMBERS": _synset_members,
        "GET_RELATIONS": _relations,
        "TRACE_RELATION_PATH": _relation_path,
        "GET_SEMEME_TREE": _sememe_tree,
        "GET_SEMEME_PATH": _sememe_path,
        "CROSSWALK": _walk,
        "IS_IDENTITY_SUPPORTED": _identity_supported,
    }
