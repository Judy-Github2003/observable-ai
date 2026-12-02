"""Offer bounded HowNet nominal candidates to the existing Chart parser.

Codex, 2026-12-02. Refuse cross-sense type conflicts and preserve prior candidates.
"""
from .store import digest

ROOT_TYPE = {
    "human|人": "person",
    "animal|动物": "animal",
    "fruit|水果": "fruit",
    "place|地方": "location",
    "InstitutePlace|场所": "location",
    "location|位置": "location",
    "institution|机构": "organization",
}


class SourceLattice:
    def __init__(self, prior, store, chart):
        self.prior = prior
        self.store = store
        self.chart = chart

    def __getattr__(self, name):
        return getattr(self.prior, name)

    def lattice(self, text):
        base = tuple(self.prior.lattice(text))
        yield from base
        occupied = {(edge.start, edge.end) for edge in base if edge.category == "NP"}
        if len(text) > 160:
            return
        seen = {}
        for start in range(len(text)):
            for stop in range(start + 2, min(len(text), start + 9) + 1):
                surface = text[start:stop]
                if (start, stop) in occupied or any(not "\u3400" <= char <= "\u9fff" for char in surface):
                    continue
                if surface not in seen:
                    seen[surface] = self.typed_nominal(surface)
                for sense, semantic_type in seen[surface]:
                    payload = sense["semantic_payload"]
                    value = {"kind": "nominal", "id": surface, "head": surface, "span": [start, stop],
                             "entity_type": semantic_type, "entity_class": semantic_type, "modifiers": [],
                             "quantity": None, "classifier": None, "sense_id": sense["record_id"],
                             "source_sense_id": payload["native_sense_id"], "evidence_ids": sense["evidence_ids"]}
                    yield self.chart.Edge(start, stop, "NP", self.chart.Value("NP", value),
                        lexeme_id="OA:SC02:LEXEME:HOWNET-OPEN:" + digest(surface)[:32],
                        sense_id=sense["record_id"], priority=-5, features=(("entity_type", semantic_type),))

    def typed_nominal(self, surface):
        rows = self.store.find(surface, kind="LEXICAL_SENSE_CLASS", source="HOWNET-OPEN", limit=25)
        if not rows or len(rows) >= 25:
            return ()
        possible = set()
        for row in rows:
            data = row["semantic_payload"]
            if data.get("pos") != "noun":
                return ()
            for branch in data["definition_tree"]:
                possible.add(ROOT_TYPE.get(branch[0]["name"]))
        if None in possible or len(possible) != 1:
            return ()
        selected_type = next(iter(possible))
        return tuple((row, selected_type) for row in rows)
