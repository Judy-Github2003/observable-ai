"""Codex, 2026-12-02. Lift observed SCVC02 lexical and predicate spans into proofs."""
from collections import defaultdict

from scvc02.engine import canonical


class ObservedWitnesses:
    """Index authenticated trace operations shared by one solver call.

    An inherited trace has no unambiguous edge from a root candidate to a
    particular occurrence when several operations build the same subtree. In
    that case leave the node candidate-wide. This adapter does not infer spans
    from text search, operator names, or source training examples.
    """

    def __init__(self, text, branches):
        self.text = text
        self.nominals = defaultdict(list)
        self.predicates = defaultdict(list)
        for branch in branches:
            for record in branch.get("trace", ()):
                if record["stage"] == "nominal":
                    for node, evidence in zip(record["forms"], record["evidence"]):
                        self.nominals[canonical(node)].append((tuple(record["span"]), frozenset(evidence)))
                elif record["stage"] == "bound":
                    key = (record["rule"], canonical(record["bindings"]))
                    self.predicates[key].append((tuple(record["anchor"]), frozenset(record["evidence"])))

    def for_graph(self, graph, candidate_evidence, frame_contract):
        result = {}
        candidate_evidence = frozenset(candidate_evidence)

        def visit(node, path):
            if node["kind"] in {"entity", "variable"}:
                record = self.nominals.get(canonical(node), ())
                nominated = self.unique(record, candidate_evidence)
                if nominated:
                    result[path] = nominated
            elif node["kind"] == "event":
                frame = frame_contract(node["predicate"])
                if frame:
                    key = (frame.key, canonical(node["roles"]))
                    form_set = frozenset(frame.forms)
                    authorized = candidate_evidence.intersection(frame.evidence)
                    records = ((span, evidence & authorized) for span, evidence in self.predicates.get(key, ())
                               if self.text[span[0]:span[1]] in form_set)
                    nominated = self.unique(records, authorized)
                    if nominated:
                        result[path] = nominated
            for name, role in sorted(node.get("roles", {}).items()):
                visit(role, (*path, "roles", name))
            for index, child in enumerate(node.get("args", ())):
                visit(child, (*path, "args", index))

        visit(graph, ())
        return result

    def unique(self, observed, evidence):
        by_span = defaultdict(set)
        for span, refs in observed:
            if related := refs & evidence:
                by_span[span].update(related)
        if len(by_span) != 1:
            return None
        (span, refs), = by_span.items()
        return {"refs": sorted(refs), "span": span, "surface": self.text[span[0]:span[1]]}
