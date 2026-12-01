"""Independent answers over frozen cohort projections. Codex, 2026-12-01."""

from collections import defaultdict
import json


UNKNOWN = ("UNKNOWN", None)


def stable(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
                      allow_nan=False).encode("utf-8")


def tree_roots(tree):
    if isinstance(tree, dict):
        return [tree]
    return [root for alternative in tree
            for root in (alternative if isinstance(alternative, list) else [alternative])]


def sememe_paths(tree):
    """Enumerate root-to-node role sequences and the observed source names."""
    pending = [(node, (), ()) for node in tree_roots(tree)]
    while pending:
        node, roles, prefix = pending.pop()
        names = prefix + (node["name"],)
        if roles and all(isinstance(role, str) and role for role in roles):
            yield roles, names
        pending.extend((child, roles + (child.get("role"),), names)
                       for child in node.get("children", []))


class Reference:
    def __init__(self, rows):
        self.items = {row["knowledge_id"]: row for row in rows}
        if len(self.items) != len(rows):
            raise ValueError("duplicate evaluator knowledge ID")
        self.senses = defaultdict(set)
        self.members = defaultdict(set)
        self.outgoing = defaultdict(list)
        self.trees = {}
        self.mappings = defaultdict(list)
        for identifier, row in self.items.items():
            kind = row["kind"]
            targets = row.get("target_ids", [])
            data = row.get("attributes", {})
            if kind == "SENSE":
                source = row["source_identity"]["source_id"]
                for spelling in row.get("surface_forms", []):
                    self.senses[source, spelling].add(identifier)
                for target in targets:
                    if target in self.items and self.items[target]["kind"] == "SYNSET":
                        self.members[target].add(identifier)
                if data.get("sememe_tree"):
                    self.trees[identifier] = data["sememe_tree"]
            elif kind == "RELATION" and len(targets) == 2 and all(t in self.items for t in targets):
                self.outgoing[targets[0], row["native_relation"]].append((identifier, targets[1]))
            elif kind in {"CROSSWALK_CANDIDATE", "ACCEPTED_CROSSWALK"} and len(targets) == 2:
                if all(t in self.items for t in targets):
                    self.mappings[tuple(targets)].append(row)

    def verified_ili(self, row, pair):
        rule = row.get("attributes", {})
        if rule.get("match_method") != "EXACT_UNIQUE_ILI":
            return False
        left, right = [self.items[endpoint] for endpoint in pair]
        source_ids = [record["source_identity"]["source_id"] for record in (left, right)]
        ili = rule.get("ili")
        return (
            source_ids == ["COW-1.1", "OMW-EN-2.0"]
            and isinstance(ili, str) and ili.startswith("i") and ili[1:].isdigit()
            and all(record["attributes"].get("ili") == ili for record in (left, right))
        )

    def path(self, start, sequence):
        walks = {(start,)}
        for relation in sequence:
            walks = {path + (target,) for path in walks
                     for _, target in self.outgoing.get((path[-1], relation), [])}
        return [list(path) for path in sorted(walks)]

    def answer(self, q):
        op = q["type"]
        if op == "LIST_SENSES":
            senses = sorted(self.senses.get((q["source_id"], q["surface_form"]), ()))
            if senses:
                return ("AMBIGUOUS" if len(senses) > 1 else "ACCEPTED",
                        {"candidate_senses": senses, "selected_sense": senses[0] if len(senses) == 1 else None})
        if op == "GET_SYNSET_MEMBERS":
            members = sorted(self.members.get(q["synset_id"], ()))
            if members:
                return "ACCEPTED", members
        if op == "GET_RELATIONS":
            links = sorted(self.outgoing.get((q["start_id"], q["relation"]), ()))
            if links:
                return "ACCEPTED", [{"relation_id": identifier, "target_id": target}
                                    for identifier, target in links]
        if op == "TRACE_RELATION_PATH":
            if q["relation_sequence"] and q["start_id"] in self.items:
                paths = self.path(q["start_id"], q["relation_sequence"])
                if paths:
                    return "ACCEPTED", paths
        if op in {"GET_SEMEME_TREE", "GET_SEMEME_PATH"} and q["sense_id"] in self.trees:
            tree = self.trees[q["sense_id"]]
            if op == "GET_SEMEME_TREE":
                return "ACCEPTED", tree
            roles = tuple(q["edge_roles"])
            names = sorted({names for observed, names in sememe_paths(tree) if observed == roles})
            if names:
                return "ACCEPTED", [list(path) for path in names]
        if op in {"CROSSWALK", "IS_IDENTITY_SUPPORTED"}:
            pair = (q["source_identity_a"], q["source_identity_b"])
            if op == "IS_IDENTITY_SUPPORTED" and pair[0] == pair[1] and pair[0] in self.items:
                return "ACCEPTED", True
            candidates = self.mappings.get(pair, ())
            exact = [row for row in candidates if self.verified_ili(row, pair)]
            if len(exact) == 1:
                if op == "IS_IDENTITY_SUPPORTED":
                    return "ACCEPTED", True
                return "ACCEPTED", {"mapping_id": exact[0]["knowledge_id"], "method": "EXACT_UNIQUE_ILI"}
            if len(exact) > 1 or any(row["status"] == "AMBIGUOUS" for row in candidates):
                return "AMBIGUOUS", None
        return UNKNOWN
