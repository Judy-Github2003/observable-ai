"""Codex, 2026-12-02: explicit scoped graph definitions and evidence."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Derivation:
    rule: str
    relation: str
    subject: str
    value: str


class Presentation:
    """These effects only apply to asserted graph nodes in the current session."""
    protection = frozenset({"negation", "possible", "uncertain", "necessary", "conditional",
                            "or", "reported", "quote", "imperative", "question", "contrast"})

    @classmethod
    def asserted_events(cls, graph):
        if not graph:
            return ()
        if graph.get("kind") == "event" and not graph.get("missing_roles"):
            return (graph,)
        if graph.get("operator") in {"and", "sequence"}:
            return tuple(node for child in graph["args"] for node in cls.asserted_events(child))
        return ()


class Deriver:
    def __init__(self, frames):
        self.frames = {frame.key: frame for frame in frames}

    def direct(self, graph):
        results = []
        for event in Presentation.asserted_events(graph):
            frame = self.frames.get(event["predicate"])
            effect = frame.effect if frame else None
            refs = event.get("roles", {})
            if effect in {"transfer", "gift", "return", "possess", "belongs-to", "located", "place", "contains"}:
                subject = refs.get("theme") or refs.get("item")
                value = refs.get("recipient") or refs.get("holder") or refs.get("location") or refs.get("container")
                if subject and value and subject["kind"] == value["kind"] == "entity":
                    rel = "location" if effect in {"located", "place", "contains"} else "holding"
                    results.append(Derivation("T:asserted-frame-state:" + effect, rel, subject["name"], value["name"]))
        return tuple(results)

    @staticmethod
    def locate(relations, subject, depth=6):
        locations = {r.subject: r.value for r in relations if r.relation == "location"}
        seen = {subject}
        chain = []
        while depth and subject in locations:
            new = locations[subject]
            if new in seen:
                return (), "cycle"
            chain.append(new)
            seen.add(new)
            subject = new
            depth -= 1
        return tuple(chain), "budget" if subject in locations else "complete"

